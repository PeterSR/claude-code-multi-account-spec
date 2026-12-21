"""B2: usage from the best source there is, and publishing it for other tools."""

from __future__ import annotations

import json
import math
import re
from typing import Any

from . import errors as E
from .atomic import write_file_atomic
from .context import Context
from .errors import MultiAccountError
from .inputs import Inputs
from .ioerr import io_errors
from .models import Usage, UsageLogin, UsageReport
from .osdirs import os_dirs
from .statedir import mkdir_state
from .timeutil import format_millis, parse_instant

_MISSING = object()
_HOUR_MS = 3_600_000
_ACCOUNT_UUID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")


def _is_num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _report_path(ctx: Context, inp: Inputs, uuid: str) -> str:
    return ctx.P.join(os_dirs(inp).state, "usage", f"{uuid}.json")


def _stale_at(ctx: Context, ms: float) -> bool:
    age = ctx.now().timestamp() * 1000 - ms
    return age < 0 or age > _HOUR_MS


def _windows(value: Any, reset_key: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for key, w in value.items() if isinstance(value, dict) else ():
        if isinstance(w, dict):
            u, r = w.get("utilization"), w.get(reset_key)
            out[key] = {"utilization": u if _is_num(u) else None, "resetsAt": r if isinstance(r, str) else None}
    return out


def _millis(fetched_at: object) -> int | None:
    at = parse_instant(fetched_at)
    return None if at is None else at[0] * 1000 + at[1] // 1_000_000


def _from_report(ctx: Context, source: object, fetched_at: object, windows: object) -> Usage | None:
    """A provider's report as a `usage` result, None when it has no source or no valid time."""
    ms = _millis(fetched_at)
    if not isinstance(source, str) or not source or ms is None:
        return None
    return Usage(source, format_millis(ms), None, _windows(windows, "resetsAt"), _stale_at(ctx, ms))


def _published(ctx: Context, inp: Inputs, uuid: str | None) -> Usage | None:
    if uuid is None or not _ACCOUNT_UUID.fullmatch(uuid):
        return None
    d = ctx.read_json(_report_path(ctx, inp, uuid))
    if not isinstance(d, dict) or not _is_num(d.get("version")) or d["version"] != 1 or d.get("accountUuid") != uuid:
        return None
    return _from_report(ctx, d.get("source"), d.get("fetchedAt"), d.get("windows"))


def _cached(ctx: Context, config: dict[str, Any]) -> Usage | None:
    """`cachedUsageUtilization` of a parsed global config."""
    cached = config.get("cachedUsageUtilization")
    if not isinstance(cached, dict):
        return None
    ms = cached.get("fetchedAtMs")
    oauth = config.get("oauthAccount")
    mine = oauth.get("accountUuid", _MISSING) if isinstance(oauth, dict) else _MISSING
    stale = not _is_num(ms) or _stale_at(ctx, ms) or cached.get("accountUuid", _MISSING) != mine
    fetched = format_millis(ms) if _is_num(ms) else None
    return Usage("claude-code", fetched, cached, _windows(cached.get("utilization"), "resets_at"), stale)


def usage_from(ctx: Context, inp: Inputs, config: Any, account: str | None) -> Usage | None:
    """The best usage there is: the program's source, a published report or Claude Code's cache."""
    config = config if isinstance(config, dict) else {}
    oauth = config.get("oauthAccount")
    uuid = oauth.get("accountUuid") if isinstance(oauth, dict) else None
    uuid = uuid if isinstance(uuid, str) else None
    if inp.usage_source is not None:
        r = inp.usage_source(UsageLogin(account, uuid))
        own = None if r is None else _from_report(ctx, r.source, r.fetched_at, r.windows)
        if own is not None:
            return own
    cache, pub = _cached(ctx, config), _published(ctx, inp, uuid)
    if pub is None:
        return cache
    if cache is not None and not cache.stale and (pub.stale or (cache.fetched_at or "") > (pub.fetched_at or "")):
        return cache
    return pub


@io_errors
def publish_usage(inp: Inputs, account_uuid: str, report: UsageReport) -> str:
    """Publish a report for every tool on the machine (B2); returns its path.

    Replaces `<state>/usage/<account_uuid>.json`. `usage` prefers it over Claude Code's cache while it
    is the newer of the two. A report or `account_uuid` that is not valid is `INVALID_ENTRY`.
    """
    ms = _millis(report.fetched_at)
    ok = (
        isinstance(account_uuid, str)
        and _ACCOUNT_UUID.fullmatch(account_uuid) is not None
        and isinstance(report.source, str)
        and report.source != ""
        and ms is not None
        and isinstance(report.windows, dict)
        and all(_valid_window(w) for w in report.windows.values())
    )
    if not ok or ms is None:
        raise MultiAccountError(E.INVALID_ENTRY, "invalid usage report")
    ctx = Context(inp)
    path = _report_path(ctx, inp, account_uuid)
    directory = ctx.P.dirname(path)
    mkdir_state(ctx, directory, ctx.P.dirname(directory), directory)
    windows = {k: {"utilization": w.get("utilization"), "resetsAt": w.get("resetsAt")} for k, w in report.windows.items()}
    doc = {"version": 1, "accountUuid": account_uuid, "source": report.source, "fetchedAt": format_millis(ms), "windows": windows}
    # no lock: the whole file is replaced, and the last writer wins
    data = (json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
    write_file_atomic(ctx.fs, ctx.P, path, data)
    return path


def _valid_window(w: object) -> bool:
    if not isinstance(w, dict):
        return False
    u, r = w.get("utilization"), w.get("resetsAt")
    return (u is None or (_is_num(u) and u >= 0)) and (r is None or parse_instant(r) is not None)
