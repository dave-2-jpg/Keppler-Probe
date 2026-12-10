"""Records every step of a run so the website can replay the crawl."""
from __future__ import annotations

import threading
from typing import Any, Optional

from .schema import TraceEvent


class Trace:
    def __init__(self, verbose: bool = True):
        self.events: list[TraceEvent] = []
        self.verbose = verbose
        self._lock = threading.Lock()

    def emit(self, stage: str, type: str, message: str, section_id: Optional[str] = None, **data: Any) -> None:
        with self._lock:
            ev = TraceEvent(seq=len(self.events), stage=stage, type=type, message=message,
                            section_id=section_id, data=data)
            self.events.append(ev)
        if self.verbose:
            print(f"[{stage:6}] {message}", flush=True)
