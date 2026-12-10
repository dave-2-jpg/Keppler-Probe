"""Command line: `python -m keppler plan|run|demo|list`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import index as index_stage
from . import llm
from .celestial import assign_bodies
from .config import DEFAULT_BUDGET_TOKENS, MAX_PREREQ_HOPS, READER_MODEL, SMALL_MODEL
from .confirm import confirm_all
from .events import EventLog, Probe
from .library import Library
from .runs import list_runs, new_run_id, now_iso, save_manifest, save_run, start_run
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


def _candidates(lib: Library, goal: str, args: argparse.Namespace):
    """Tier 0 (free): Tier-0 scores and the candidate set. Shared by `plan` and `run`, so they agree."""
    index_stage.apply_cached(lib)            # cached summaries, for display only (free)
    scout = Scout(lib, goal, args.coverage)  # Tier-0 scores: no model output involved
    cands, skipped, opened = plan_reads(lib, scout, args.budget)
    missing = sum(1 for s in cands if not s.summary)
    return scout, cands, skipped, opened, estimate_cost(lib, cands, missing, args.coverage)


def cmd_plan(args: argparse.Namespace) -> None:
    trace = Trace()
    lib = _load(args.pdfs, trace)
    goal = _goal(args)
    scout, to_read, skipped, _, est = _candidates(lib, goal, args)

    print(f"\nGoal: {goal}\nMode: {'coverage' if args.coverage else 'goal'}   Budget: {args.budget:,} tokens")
    if scout.expansion:
        print(f"Goal terms expanded from the book's index: {', '.join(scout.expansion)}")
    print(f"\nCandidates: {len(to_read)} sections, {sum(s.pages for s in to_read)} pages "
          f"({sum(s.tokens for s in to_read):,} tokens). Ruled out for free: {len(skipped)}.\n"
          "A run reads at most these pages: the scout can drop candidates, and only prerequisite follow-ups add "
          "pages (free index lookups first).\n")
    print(f"{'score':>6}  {'pages':>9}  {'tokens':>7}  section")
    for s in sorted(to_read, key=lambda s: -scout.score(s))[:args.show]:
        print(f"{scout.score(s):6.2f}  {s.page_start:>4}-{s.page_end:<4}  {s.tokens:7,}  {s.title}")
    if len(to_read) > args.show:
        print(f"   ... and {len(to_read) - args.show} more (use --show)")
    print(f"\nEstimated cost, at most: about ${est['usd']:.2f}  "
          f"(reader {READER_MODEL}: ~{est['reader_in']:,} in / {est['reader_out']:,} out tokens; "
          f"indexer/scout {SMALL_MODEL}: ~{est['small_in']:,} in tokens). Cached work costs nothing.")


def _summary_line(graph, checks: dict) -> str:
    found = sum(not n.stub for n in graph.nodes)
    return f"{found} discoveries · {checks['passed']} confirmations · every object cites its page"


def cmd_run(args: argparse.Namespace) -> None:
    trace = Trace()
    lib = _load(args.pdfs, trace)
    goal = _goal(args)
    scout, cands, skipped, opened, est = _candidates(lib, goal, args)
    if not args.yes:
        answer = input(f"This run will call the Claude API (at most about ${est['usd']:.2f}; cached work is "
                       f"free). Continue? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            sys.exit("Cancelled.")

    title = args.title or " + ".join(d.doc.title for d in lib.docs.values())
    manifest = RunManifest(
        id=new_run_id(title), title=title, goal=goal, mode="coverage" if args.coverage else "goal",
        created=now_iso(), documents=[d.doc for d in lib.docs.values()], budget_tokens=args.budget,
        sections_total=len(lib.sections), live=True)
    out = start_run(manifest, list(lib.sections.values()), {d.doc.id: str(d.path) for d in lib.docs.values()})
    probe = Probe(lib, EventLog(out / "events.jsonl"), scout.query + scout.expansion)
    probe.start(title, goal, cands)
    print(f"Live survey: {out / 'events.jsonl'} (open the website to watch)")

    try:
        index_stage.build_index(lib, trace, only=cands)
        scout.rate_semantics(trace, only=cands)
        res = run_search(lib, goal, args.coverage, args.budget, trace, scout, cands, skipped, opened,
                         max_hops=args.hops, probe=probe)
        trace.emit("merge", "graph", f"Merged graph: {len(res.graph.nodes)} nodes, {len(res.graph.edges)} edges")
        checks = confirm_all(lib, res.graph.nodes)
        trace.emit("audit", "confirm", f"Confirmations: {checks['passed']}/{checks['total']} items backed by "
                   "their cited page", unconfirmed=checks["unconfirmed"])
        report = audit(lib, goal, res, trace, recall_samples=args.recall_samples)
        report["confirmations"] = checks
        report["over_budget"] = res.over_budget
    except llm.LLMError as e:
        probe.close()
        save_manifest(manifest.model_copy(update={"live": False, "usage": llm.usage, "cost_usd": llm.cost_usd(),
                                                  "audit": {"error": str(e)}}))
        sys.exit(f"Stopped: {e}")
    graph = assign_bodies(res.graph)
    probe.confirmations(graph.nodes, checks)
    probe.close()
    trace.emit("done", "done", "Constellation ready")

    manifest = manifest.model_copy(update=dict(
        spent_tokens=res.spent, sections_read=sum(v == "read" for v in res.status.values()),
        node_count=len(graph.nodes), edge_count=len(graph.edges), usage=llm.usage, cost_usd=llm.cost_usd(),
        audit=report, live=False))
    save_run(manifest, list(lib.sections.values()), res.status, res.scores, graph, trace.events)
    print(f"\nSaved run to {out}\n{_summary_line(graph, checks)}\n"
          f"Edges: {len(graph.edges)}  Verified wordings: {report['verbatim_verified']}  "
          f"Cost: ${manifest.cost_usd:.2f}")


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
        sp.add_argument("--budget", type=int, default=DEFAULT_BUDGET_TOKENS,
                        help="hard cap on section text tokens sent to the reader")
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
