# CLAUDE.md — Keppler-Probe

## What this project is

Keppler reads a textbook PDF against a study goal (for example "Midterm: inverse kinematics") and produces a study report. Every item in the report cites the page it came from.

Layout: `backend/keppler/` (Python CLI: `plan`, `run`, `demo`, `list`), `frontend/` (viewer), `backend/.venv` (the Python venv).
Pipeline: `parse` (Tier 0: bookmarks or font-size headings, back-of-book index, layout marks) → Tier-0 BM25 ranking (`scout.py`) → `index` + scout (Tier 1, candidates only) → reader (Tier 2) → prerequisite follow-ups (index lookup first, `search.resolve_from_index`) → confirmations (`confirm.py`) → events (`events.py`).

## Target experience: "the probe survey"

The parse should feel like the Kepler space telescope surveying a field of stars: fast, selective and visible. The book is the sky, each page is a star field, and each important item is a planet the probe detects.

1. **Live page view: the star field.** The current PDF page is shown on a dark, slightly dimmed background. A small probe marker (a simple telescope or satellite glyph, original design) drifts over the page. Thin scan beams run from the probe to the words, equations and headings it is examining.
2. **Two highlight states.**
   - *Observed:* a soft cyan glow, as if a star has been looked at.
   - *Detected:* a bright amber glow with a short pulse ring, meaning the item was extracted.
3. **Constellations.** When the probe enters a section, a label appears on the page (for example "Forward Kinematics"). Detected items in the same section are joined by faint constellation lines.
4. **Light-curve progress bar.** The bottom bar shows a running light curve, a flat line that dips each time an item is detected (the Kepler transit-dip signature), with the counter `the-prince.pdf · 11 of 34 objects catalogued`.
5. **Mission panel.** The side panel is the catalogue. Detected items stream in, each with a type, a value and a page citation (`p.52`). Fields surveyed (sections visited) are listed underneath, and "Faint signals" holds lesser items the probe noted along the way.
6. **Targeted pointing.** The probe slews straight to the relevant pages, shown as a quick pan between pages. It never scans page 1 → page N in order.
7. **Mission report.** Discovery cards (definitions, key equations, theorems, worked examples, common pitfalls), each with page cites. The footer is a summary line like `15 discoveries · 6 confirmations · every object cites its page`.

Visual language: deep navy or black background, cyan for "observed", amber for "detected", white for text, and a subtle starfield in empty margins. Motion should be calm and smooth, like a telescope slewing, not jittery.

For a textbook, the extracted items are definitions, key equations, theorems and results, worked examples, and prerequisite concepts, not financial figures.

## Efficiency rules (most important)

Never send the whole book to a model. Work in tiers, from free to expensive, and narrow the page set at every step.

**Tier 0: local and free (no API calls)**
- Parse with PyMuPDF (`fitz`): text, font sizes, bounding boxes, bookmarks/TOC, back-of-book index.
- If there are no bookmarks, detect headings from font size and weight.
- Detect equations, tables, "Definition"/"Theorem"/"Example" blocks and figure captions with regex and layout heuristics.
- Rank sections against the goal locally with BM25 or keyword scoring over titles, headings, index entries and first paragraphs. Expand goal terms with synonyms from the book's own index.
- Get highlight coordinates from `page.search_for()`. Never ask a model for bounding boxes.

**Tier 1: small model (scout/indexer, `SMALL_MODEL`)**
- Input is compact section cards, not full section text: title, page range, headings, the first ~300 words, and the local keyword hits.
- Batch many cards into one call. Output a relevance score and the reason for it.
- Only the top-ranked sections go on to Tier 2. Stop adding sections once the expected coverage of the goal is reached.

**Tier 2: large model (reader)**
- Read only the selected page ranges, never the whole book.
- Use structured output: each item has `type`, `text`, `page`, and `quote` (a short exact span from the page).
- Find prerequisite follow-ups from the book's index and TOC first. Only send pages to the reader when that lookup can't resolve the prerequisite.

**Always**
- Cache by PDF hash and section hash: parse output, section cards, scout scores and reader output. A re-run with the same goal costs nothing. A new goal reuses the parse and the index.
- Use prompt caching for the shared prefix (system prompt and book outline) across reader calls.
- Run API calls concurrently with a limit (for example 4) and retry with backoff.
- Respect `--budget` as a hard token cap. Check it before each call, stop cleanly, and report what was skipped.
- Keep `plan` free: it runs Tier 0 only and estimates the cost from the selected pages. The estimate must match what `run` will actually read.
- Only `--coverage` widens the reader's page set beyond the top-ranked sections.

## Confirmations (local, free)

After extraction, confirm each detection before it can appear in the report:
- Its `quote` exists on the cited page (normalised text match).
- Equations and numbers match the page text.
- Its page lies inside the section it claims.

Items that fail are dropped or flagged as "unconfirmed signals". The report footer gives the number of confirmations that passed.

## Event stream for the frontend

The backend writes events to `runs/<run_id>/events.jsonl`, and the frontend replays them live or after the run. Event types:

```
{"t":"page","doc":"<doc_id>","page":52,"w":612,"h":792}
{"t":"look","page":52,"bbox":[x0,y0,x1,y1]}                 // observed: cyan glow, scan beam from probe
{"t":"extract","page":52,"bbox":[...],"item_id":"i7"}       // detected: amber pulse + light-curve dip
{"t":"section","page":50,"title":"Forward Kinematics"}
{"t":"item","id":"i7","type":"equation","text":"...","page":52}
{"t":"progress","done":11,"total":34}
{"t":"report","findings":[...],"checks":{"passed":6,"total":6}}
```

Every event also carries `doc` (multi-PDF runs); bbox is in PDF points, origin top-left. Also emitted: `run` (title, goal, docs) first and `confirm` (id, ok, checks) per item before `report`.

- Bounding boxes come from Tier 0, so the animation costs no tokens.
- The frontend renders pages with pdf.js and draws the probe, scan beams, glows and constellation lines on a canvas overlay. Pace the replay so it's readable (~150–300 ms per `look`, plus a short slew animation on each `page`).
- `demo` must produce a complete sample `events.jsonl` with no API calls.

## Conventions

- Windows dev machine, PowerShell. Activate the venv first (`backend\.venv\Scripts\Activate.ps1`). Start the backend from `backend/` with `python -m uvicorn app.main:app --port 8000`, and run the CLI from `backend/` with `python -m keppler ...`.
- Read the API key from `ANTHROPIC_API_KEY` (env, `backend/.env` or `.env` at the repo root). Never log or commit it.
- Paths with spaces must be quoted in example commands.
- Before changing the pipeline, read `cli.py`, `index.py` and `llm.py` and fit into the existing structure. Don't rewrite them from scratch.
- Every new stage must answer three questions: which tier is it, what does it cost, and is it cached?
- Commits go straight to `main` on the user's GitHub repo, authored by the user's git identity, with no Claude co-author or "Generated with" lines.
