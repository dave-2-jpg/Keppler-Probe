"""Paths, models, prices and tunable weights. Everything a run depends on lives here."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(ROOT_DIR / ".env")   # either location works; neither is committed

DATA_DIR = Path(os.environ.get("KEPPLER_DATA_DIR", ROOT_DIR / "data"))
RUNS_DIR = DATA_DIR / "runs"
CACHE_DIR = DATA_DIR / "cache"

# Model roles (Search-Mechanic.md section 6): small model for indexing/scouting/linking,
# strong model for reading. Override with env vars.
SMALL_MODEL = os.environ.get("KEPPLER_SMALL_MODEL", "claude-haiku-5-5")
READER_MODEL = os.environ.get("KEPPLER_READER_MODEL", "claude-opus-5-5")
READER_EFFORT = os.environ.get("KEPPLER_READER_EFFORT", "high")

# USD per million tokens (input, output). Used only for dry-run estimates and run reports.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

# Bump when a prompt changes so cached LLM answers are not reused.
PROMPT_VERSION = "v2"

# Scout weights (alpha, beta, gamma, delta in Search-Mechanic.md section 4, stage 2).
W_SEM = 1.0
W_KW = 1.0
W_EQ = 1.0
W_IDX = 1.0

DEFAULT_BUDGET_TOKENS = 150_000   # B: max section-text tokens the reader may read
MAX_READ_TOKENS = 12_000          # a section bigger than this is opened into its children
PREREQ_BOOST = 1.5                # added to the score of a section that defines a missing prerequisite
MAX_PREREQ_HOPS = 3
READER_CONCURRENCY = 4             # parallel API calls (reader, indexer and scout batches)
API_MAX_RETRIES = 5                # SDK retries with exponential backoff
SCOUT_MIN_SEM = 0.3                # Tier 1: a candidate rated below this (0-1) is not sent to the reader
VISION_EQ_DENSITY = 4.0           # equations per page above which the reader also gets page images
VISION_MAX_PAGES = 20
VERBATIM_MIN_SCORE = 90           # rapidfuzz partial-ratio needed to accept exact wording
CHARS_PER_TOKEN = 4


def est_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)
