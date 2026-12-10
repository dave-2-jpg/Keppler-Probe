# Keppler-Probe

Agents search textbook PDFs (see `Search-Mechanic.md` design) and turn what matters into a study constellation.

## Setup
```
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Put `ANTHROPIC_API_KEY=...` in `backend/.env` before a real run.

## Process PDFs (offline pipeline, from `backend/`)
```
python -m keppler plan book.pdf --goal "Midterm: inverse kinematics"   # free (Tier 0 only): what run will read + cost ceiling
python -m keppler run  book.pdf more.pdf --goal "..." [--budget 150000] [--coverage]
python -m keppler demo   # sample PDF + full event stream, no API calls
python -m keppler list
```
Runs are saved to `data/runs/<id>/` (manifest, sections, graph, trace, `events.jsonl`, `sources.json`).
The website's **Probe survey** tab replays `events.jsonl` over the real PDF pages (live while a run is going),
and **Report** shows the discovery cards with page cites and the confirmation count. See `CLAUDE.md` for the tiers.

## Website
Built site, served by the API on one port:
```
cd frontend && npm install && npm run build
cd ../backend && uvicorn app.main:app --port 8000    # open http://127.0.0.1:8000
```
For frontend development, run the API as above and `npm run dev` in `frontend/` (http://localhost:5173, proxies /api).
