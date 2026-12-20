"""B5: limit entries from what Claude Code itself reports (status line payload, StopFailure hook)."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from .models import LimitEntry

_LAST_SECOND_OF_9999 = 253402300799


def _is_number(v: object) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return True
    return isinstance(v, float) and math.isfinite(v)


def limit_from_status_line(payload: Any, now: datetime) -> list[LimitEntry]:
    """Entries for `markLimited` from a status line payload (`rate_limits.five_hour`, then `seven_day`).

    A window gives an entry when its `used_percentage` is a number of at least 100 and its `resets_at`
    is a number of Unix epoch seconds later than `now`; `until` is the reset instant with the fraction
    dropped (UTC, whole seconds). Never fails: input it does not understand gives no entries. The
    caller adds `updated_by`.
    """
    limits = payload.get("rate_limits") if isinstance(payload, dict) else None
    if not isinstance(limits, dict):
        return []
    now_s = now.timestamp()
    out: list[LimitEntry] = []
    for window in ("five_hour", "seven_day"):
        w = limits.get(window)
        if not isinstance(w, dict):
            continue
        pct, resets = w.get("used_percentage"), w.get("resets_at")
        if not _is_number(pct) or not pct >= 100 or not _is_number(resets) or not resets > now_s:
            continue
        whole = math.floor(resets)
        if whole > _LAST_SECOND_OF_9999:
            continue
        until = datetime.fromtimestamp(whole, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.append(LimitEntry(window, None, until, "rate_limit"))
    return out


def limit_from_stop_failure(stop_input: Any, last_payload: Any, now: datetime) -> list[LimitEntry]:
    """Entries from a StopFailure hook input: for `error == "rate_limit"` the last status line payload
    decides (the hook carries no reset time), otherwise none. `last_payload` may be None."""
    if isinstance(stop_input, dict) and stop_input.get("error") == "rate_limit":
        return limit_from_status_line(last_payload, now)
    return []
