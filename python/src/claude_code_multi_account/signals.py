"""B5: limit entries from what Claude Code itself reports (cached usage, status line payload)."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, TypeGuard

from .models import LimitEntry, Usage
from .timeutil import instant_of, parse_instant

_LAST_SECOND_OF_9999 = 253402300799


def _is_number(v: object) -> TypeGuard[float]:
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


# The keys of the cached usage that limit Claude Code, as window and model.
_USAGE_WINDOWS: tuple[tuple[str, str, str | None], ...] = (
    ("five_hour", "five_hour", None),
    ("seven_day", "seven_day", None),
    ("seven_day_opus", "seven_day", "opus"),
    ("seven_day_sonnet", "seven_day", "sonnet"),
)


# Claude Code's meter kinds that limit all models, as windows.
_METERS = {"session": "five_hour", "weekly_all": "seven_day"}


def limit_from_usage(usage: Usage | None, now: datetime) -> list[LimitEntry]:
    """Entries for `mark_limited` from the result of `usage` (B5).

    One for each window or meter at 100 percent or more that resets after `now`, and the later reset when both
    report the same limit. A stale cache, or None, gives none. `model` is Claude Code's scope key, such as
    `opus`, not a model id. The caller adds `updated_by`.
    """
    if usage is None or usage.stale:
        return []
    found: list[tuple[str, str | None, Any, Any]] = []
    for key, window, model in _USAGE_WINDOWS:
        w = usage.windows.get(key) or {}
        found.append((window, model, w.get("utilization"), w.get("resetsAt")))
    for m in usage.limits:
        kind, scope = m.get("kind"), m.get("scopeKey")
        if kind in _METERS or (kind == "weekly_scoped" and scope is not None):
            found.append((_METERS.get(kind, "seven_day"), None if kind in _METERS else scope, m.get("percent"), m.get("resetsAt")))
    out: dict[tuple[str, str | None], LimitEntry] = {}
    for window, model, pct, resets in found:
        until = parse_instant(resets)
        if not _is_number(pct) or not pct >= 100 or until is None or not until > instant_of(now):
            continue
        text = datetime.fromtimestamp(until[0], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        old = out.get((window, model))
        # both are UTC with whole seconds, so they compare as text
        if old is None or text > old.until:
            out[window, model] = LimitEntry(window, model, text, "rate_limit")
    return list(out.values())
