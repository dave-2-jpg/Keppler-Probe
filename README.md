# Keppler-Probe

Keppler-Probe reads a textbook PDF against a study goal (for example *"Final exam: eigenvalues and the spectral
theorem"*) and builds a study guide in which every item cites the page it came from.

It works like a space telescope surveying the sky: the book is the sky, each page a star field, and each
definition, theorem, key equation, worked example or common pitfall is an object the probe detects. Instead of
sending the whole book to a model, it ranks the book for free on your machine and only pays to read the few
sections that matter.

![Probe survey: the probe scanning a page of lecture notes on general relativity](docs/images/probe-survey.png)

## What you get

The website has three views of a run:

- **Probe survey**: a replay (or live view, while a run is going) of the probe working through the real PDF
  pages. Items it examines glow cyan and items it extracts glow amber, with a light-curve bar that dips at each
  detection and a side panel cataloguing what was found, with page numbers.
- **Constellation**: a zoomable sky map of what was found. Each chapter is a constellation; labels appear as you
  zoom in on a group. Click any object to study it: its exact wording, a plain-English explanation, its
  prerequisites and a study path. Mark items *learned* or *review* (saved in your browser).
- **Report**: discovery cards grouped into definitions, key equations, theorems, worked examples and common
  pitfalls, each with its page cite, ending with a line like `12 discoveries · 11 confirmations · every object
  cites its page`.

| Constellation | Report |
|---|---|
| ![Constellation map of a run on general relativity lecture notes](docs/images/constellation.png) | ![Mission report with definition cards and page cites](docs/images/mission-report.png) |

| Sky object | What it stands for |
|---|---|
| Constellation | a chapter |
| Star | a key theorem or core concept |
| Planet | a supporting concept |
| Moon | a formula or worked example |
| Comet | a person (with a portrait from Wikipedia when one exists) |
| Dim star | a prerequisite the book does not define |

## How it keeps costs down

The pipeline works in tiers, from free to expensive, and narrows the pages at every step:

1. **Tier 0: local and free.** PyMuPDF reads the text, bookmarks, font sizes and back-of-book index (headings come
   from font sizes if there are no bookmarks), and spots definition/theorem/example blocks and equations. Sections
   are ranked against the goal with BM25, with goal terms expanded from the book's own index.
2. **Tier 1: small model** (`claude-haiku-5-5`). Only the shortlisted sections are summarised and scored, as
   compact cards sent in batches.
3. **Tier 2: reader** (`claude-opus-5-5`). Only the selected page ranges are read. Each item comes back with its
   page and a short exact quote. Missing prerequisites are looked up in the book's index first; the reader is
   only called when that fails.

After extraction, **confirmations** run locally for free: the quote must appear on the cited page, numbers must
match the page, and the page must lie inside its section. Items that fail are shown as *unconfirmed signals*.

Everything is cached by PDF and section, so re-running the same book costs nothing, and a new goal reuses the
parse and the index. `--budget` is a hard cap on what the reader may read. API calls run 4 at a time with
retries. The reader prompt shares a cached prefix (system prompt plus book outline) across calls.

## Setup

Requires Python 3.11+ and Node.js 20+. On Windows (PowerShell):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

cd ..\frontend
npm install
```

For real runs, set `ANTHROPIC_API_KEY`, either as an environment variable or as `ANTHROPIC_API_KEY=...` in
`backend/.env` (or a `.env` at the repo root). `.env` files are git-ignored. The demo and `plan` need no key.

## Usage

Run the CLI from `backend/` with the venv active:

```powershell
python -m keppler demo                                   # sample run: generated PDF, no API calls
python -m keppler plan "C:\path\to\book.pdf" --goal "Midterm: inverse kinematics"
python -m keppler run  "C:\path\to\book.pdf" --goal "Midterm: inverse kinematics"
python -m keppler list                                   # saved runs
```

- **`plan`** is free (Tier 0 only). It lists the sections a run would read and gives an upper bound on the cost.
- **`run`** asks for confirmation before spending. Useful options:

| Option | Meaning |
|---|---|
| `--goal "..."` | what to study |
| `--coverage` | map the whole book instead of a goal |
| `--budget N` | hard cap on section-text tokens the reader may read (default 150,000) |
| `--title "..."` | name for the run |
| `--hops N` | how far to follow prerequisites (default 3) |
| `--recall-samples N` | skipped sections to spot-check for missed material (default 3) |
| `--yes` | skip the cost confirmation |

Several PDFs can be given at once. Quote paths that contain spaces.

### Website

Build the frontend once, then serve everything from the API on one port:

```powershell
cd frontend
npm run build
cd ..\backend
python -m uvicorn app.main:app --port 8000      # open http://127.0.0.1:8000
```

While a `run` is in progress, open it in the website to watch the survey live. For frontend development, keep
the API running and start `npm run dev` in `frontend/` (http://localhost:5173, proxies `/api` to port 8000).

## Configuration

Environment variables (optional):

| Variable | Default |
|---|---|
| `KEPPLER_SMALL_MODEL` | `claude-haiku-5-5` |
| `KEPPLER_READER_MODEL` | `claude-opus-5-5` |
| `KEPPLER_READER_EFFORT` | `high` |
| `KEPPLER_DATA_DIR` | `data/` at the repo root |

Other tuning constants live in `backend/keppler/config.py`.

## Project layout

```
backend/
  keppler/          the pipeline and CLI
    parse.py          Tier 0: text, headings, index, layout marks
    scout.py          Tier 0 ranking (BM25) and Tier 1 scoring
    index.py          Tier 1 section summaries
    reader.py         Tier 2 extraction
    search.py         planning, budget, prerequisite follow-ups, audit
    confirm.py        local confirmations
    events.py         the probe-survey event stream (events.jsonl)
    celestial.py      maps items to stars, planets, moons and comets
    demo.py           the offline sample run
  app/main.py       read-only API over saved runs, and serves the built site
frontend/src/
  survey/           Probe survey view (pdf.js page, probe, light curve, mission panel)
  sky/              Constellation map and study panel
  report/           Mission report
  celestial/        decorative starfield background
docs/images/        screenshots used in this README
data/
  runs/<id>/        each run: manifest, sections, graph, trace, events.jsonl, sources
  cache/            cached parse and model output (git-ignored)
```

Only the sample run is committed. Runs on your own books stay local (they are git-ignored, since they contain
text from the books).

`CLAUDE.md` holds the working rules for the project: the tiers, the event format and the conventions to follow
when changing the pipeline.
