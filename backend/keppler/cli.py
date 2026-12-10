"""Command line: `python -m keppler plan|run|demo|list`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import index as index_stage
from . import llm
from .celestial import assign_bodies
from .config import DEFAULT_BUDGET_TOKENS, MAX_PREREQ_HOPS, READER_MODEL, SMALL_MODEL
from .library import Library
from .runs import list_runs, new_run_id, now_iso, save_run
from .schema import RunManifest
from .scout import Scout
from .search import audit, estimate_cost, plan_reads, run_search
from .trace import Trace


def _load(paths: list[str], trace: Trace) -> Library:
    files = [Path(p) for p in paths]
    for f in files:
        if not f.exists() or f.suffix.lower() != ".pdf":
            sys.exit(f"Not a PDF file: {f}")
    lib = Library.load(files)
    for d in lib.docs.values():
        trace.emit("parse", "doc", f"Parsed “{d.doc.title}”: {d.doc.page_count} pages, "
                   f"{sum(s.doc_id == d.doc.id for s in lib.sections.values())} sections "
                   f"({'PDF bookmarks' if d.doc.has_toc else 'detected headings'}), "
                   f"back-of-book index: {'yes' if d.doc.has_back_index else 'no'}", doc=d.doc.id)
    return lib


def _goal(args: argparse.Namespace) -> str:
    if args.coverage:
        return args.goal or "Everything in these documents that a student should study."
    if not args.goal:
        sys.exit("Give --goal \"...\" (what you want to study), or use --coverage to map everything.")
    return args.goal


def cmd_plan(args: argparse.Namespace) -> None:
    trace = Trace()
    lib = _load(args.pdfs, trace)
    goal = _goal(args)
    missing = index_stage.apply_cached(lib)
    scout = Scout(lib, goal, args.coverage)
    scout.rate_semantics(trace, use_llm=False)
    to_read, skipped = plan_reads(lib, scout, args.budget)
    est = estimate_cost(lib, to_read, missing, args.coverage)

    print(f"\nGoal: {goal}\nMode: {'coverage' if args.coverage else 'goal'}   Budget: {args.budget:,} tokens")
    if missing:
        print(f"Note: {missing} sections have no summary yet; this plan uses keywords, formula density and the "
              "back-of-book index only. A real run adds summaries and meaning-based scoring first.")
    print(f"\nWould read {len(to_read)} sections ({sum(s.tokens for s in to_read):,} tokens), "
          f"skip {len(skipped)}:\n")
    print(f"{'score':>6}  {'pages':>9}  {'tokens':>7}  section")
    for s in sorted(to_read, key=lambda s: -scout.score(s))[:args.show]:
        print(f"{scout.score(s):6.2f}  {s.page_start:>4}-{s.page_end:<4}  {s.tokens:7,}  {s.title}")
    if len(to_read) > args.show:
        print(f"   ... and {len(to_read) - args.show} more (use --show)")
    print(f"\nEstimated cost: about ${est['usd']:.2f}  "
          f"(reader {READER_MODEL}: ~{est['reader_in']:,} in / {est['reader_out']:,} out tokens; "
          f"indexer/scout {SMALL_MODEL}: ~{est['small_in']:,} in tokens). Prerequisite follow-ups can add more.")


def cmd_run(args: argparse.Namespace) -> None:
    trace = Trace()
    lib = _load(args.pdfs, trace)
    goal = _goal(args)
    if not args.yes:
        missing = index_stage.apply_cached(lib)
        scout = Scout(lib, goal, args.coverage)
        scout.rate_semantics(trace, use_llm=False)
        est = estimate_cost(lib, plan_reads(lib, scout, args.budget)[0], missing, args.coverage)
        answer = input(f"This run will call the Claude API (about ${est['usd']:.2f} estimated). Continue? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            sys.exit("Cancelled.")

    try:
        index_stage.build_index(lib, trace)
        res = run_search(lib, goal, args.coverage, args.budget, trace, max_hops=args.hops)
        trace.emit("merge", "graph", f"Merged graph: {len(res.graph.nodes)} nodes, {len(res.graph.edges)} edges")
        report = audit(lib, goal, res, trace, recall_samples=args.recall_samples)
    except llm.LLMError as e:
        sys.exit(f"Stopped: {e}")
    graph = assign_bodies(res.graph)
    trace.emit("done", "done", "Constellation ready")

    title = args.title or " + ".join(d.doc.title for d in lib.docs.values())
    manifest = RunManifest(
        id=new_run_id(title), title=title, goal=goal, mode="coverage" if args.coverage else "goal",
        created=now_iso(), documents=[d.doc for d in lib.docs.values()], budget_tokens=args.budget,
        spent_tokens=res.spent, sections_read=sum(v == "read" for v in res.status.values()),
        sections_total=len(lib.sections), node_count=len(graph.nodes), edge_count=len(graph.edges),
        usage=llm.usage, cost_usd=llm.cost_usd(), audit=report)
    out = save_run(manifest, list(lib.sections.values()), res.status, res.scores, graph, trace.events)
    print(f"\nSaved run to {out}\nNodes: {len(graph.nodes)}  Edges: {len(graph.edges)}  "
          f"Verified wordings: {report['verbatim_verified']}  Cost: ${manifest.cost_usd:.2f}")


def cmd_demo(_: argparse.Namespace) -> None:
    from .demo import build_demo
    print(f"Saved sample run to {build_demo()}")


def cmd_list(_: argparse.Namespace) -> None:
    for m in list_runs():
        print(f"{m['id']}\n   {m['title']} | goal: {m['goal'][:60]} | {m['node_count']} nodes | ${m['cost_usd']:.2f}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="keppler", description="Turn textbook PDFs into a study constellation.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, help_ in [("plan", cmd_plan, "dry run: show what would be read and the estimated cost (free)"),
                            ("run", cmd_run, "process PDFs with the Claude API and save a run")]:
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("pdfs", nargs="+", help="one or more PDF files")
        sp.add_argument("--goal", help='what to study, e.g. "Midterm: inverse kinematics for a 4-DOF arm"')
        sp.add_argument("--coverage", action="store_true", help="map everything instead of a goal")
        sp.add_argument("--budget", type=int, default=DEFAULT_BUDGET_TOKENS, help="max section tokens to read")
        sp.set_defaults(fn=fn)
        if name == "plan":
            sp.add_argument("--show", type=int, default=25, help="how many planned sections to list")
        else:
            sp.add_argument("--title", help="name for this constellation")
            sp.add_argument("--hops", type=int, default=MAX_PREREQ_HOPS, help="prerequisite depth limit")
            sp.add_argument("--recall-samples", type=int, default=3, help="rejected sections to spot-check")
            sp.add_argument("--yes", action="store_true", help="skip the cost confirmation")
    sub.add_parser("demo", help="write a small sample run (no API calls) for trying the website").set_defaults(fn=cmd_demo)
    sub.add_parser("list", help="list saved runs").set_defaults(fn=cmd_list)
    args = p.parse_args(argv)
    args.fn(args)
