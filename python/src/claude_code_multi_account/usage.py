"""B2: usage from the best source there is, and publishing it for other tools."""

from __future__ import annotations

import json
import math
from typing import Any, TypeGuard

from . import errors as E
from .atomic import write_file_atomic
from .context import Context, Entry
from .errors import MultiAccountError
from .inputs import Inputs
from .ioerr import io_errors
from .loginid import config_login, login_key, login_of
from .models import Login, Usage, UsageLogin, UsageReport
from .osdirs import os_dirs
from .statedir import mkdir_state
from .timeutil import format_millis, parse_instant

_MISSING = object()
_HOUR_MS = 3_600_000


def _is_num(v: object) -> TypeGuard[float]:
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:  # an int that no float holds
        return False


def _report_path(ctx: Context, inp: Inputs, login: Login) -> str:
    return ctx.P.join(os_dirs(inp).state, "usage", f"{login_key(login)}.json")


def _stale_at(ctx: Context, ms: float) -> bool:
    age = ctx.now().timestamp() * 1000 - ms
    return age < 0 or age > _HOUR_MS


def _windows(value: Any, reset_key: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for key, w in value.items() if isinstance(value, dict) else ():
        if isinstance(w, dict):
            precise = w.get("utilization_precise") if reset_key == "resets_at" else None
            r = w.get(reset_key)
            out[key] = {"utilization": _first_num(precise, w.get("utilization")), "resetsAt": r if isinstance(r, str) else None}
    return out


def _first_num(*values: object) -> Any:
    """The first number. Claude Code rounds percentages up, so its precise ones come first."""
    return next((v for v in values if _is_num(v)), None)


def _limits(value: Any) -> list[dict[str, Any]]:
    """The meters of a list, leaving out what is not an object with a kind."""
    out: list[dict[str, Any]] = []
    for m in value if isinstance(value, list) else ():
        if not isinstance(m, dict) or not isinstance(m.get("kind"), str) or not m["kind"]:
            continue
        s, r = m.get("scopeKey"), m.get("resetsAt")
        out.append({
            "kind": m["kind"], "scopeKey": s if isinstance(s, str) and s else None,
            "percent": _first_num(m.get("percent")), "resetsAt": r if isinstance(r, str) else None,
        })
    return out


def _cached_limits(value: Any) -> list[dict[str, Any]]:
    """Claude Code's list, leaving out the meters of one surface: they do not limit an account."""
    rows = []
    for m in value if isinstance(value, list) else ():
        if not isinstance(m, dict):
            continue
        scope = m.get("scope")
        if isinstance(scope, dict) and scope.get("surface") is not None:
            continue
        rows.append({
            "kind": m.get("kind"), "scopeKey": m.get("scope_key"),
            "percent": _first_num(m.get("percent_precise"), m.get("percent")), "resetsAt": m.get("resets_at"),
        })
    return _limits(rows)


def _millis(fetched_at: object) -> int | None:
    at = parse_instant(fetched_at)
    return None if at is None else at[0] * 1000 + at[1] // 1_000_000


def _from_report(ctx: Context, source: object, fetched_at: object, windows: object, limits: object) -> Usage | None:
    """A provider's report as a `usage` result, None when it has no source or no valid time."""
    ms = _millis(fetched_at)
    if not isinstance(source, str) or not source or ms is None:
        return None
    return Usage(source, format_millis(ms), None, _windows(windows, "resetsAt"), _stale_at(ctx, ms), _limits(limits))


def _published(ctx: Context, inp: Inputs, login: Login | None) -> Usage | None:
    if login is None:
        return None
    d = ctx.read_json(_report_path(ctx, inp, login))
    if not isinstance(d, dict) or not _is_num(d.get("version")) or d["version"] != 2:
        return None
    if login_of(d.get("accountUuid"), d.get("organizationUuid")) != login:
        return None
    return _from_report(ctx, d.get("source"), d.get("fetchedAt"), d.get("windows"), d.get("limits"))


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
    u = cached.get("utilization")
    limits = _cached_limits(u.get("limits")) if isinstance(u, dict) else []
    return Usage("claude-code", fetched, cached, _windows(u, "resets_at"), stale, limits)


def _from_source(ctx: Context, inp: Inputs, who: UsageLogin) -> Usage | None:
    """What the program's own usage source says, if it says anything usable."""
    if inp.usage_source is None:
        return None
    r = inp.usage_source(who)
    return None if r is None else _from_report(ctx, r.source, r.fetched_at, r.windows, r.limits)


def _recorded(ctx: Context, inp: Inputs, config: dict[str, Any], login: Login | None) -> Usage | None:
    """The better one of the published report and Claude Code's cache."""
    cache, pub = _cached(ctx, config), _published(ctx, inp, login)
    if pub is None:
        return cache
    if cache is not None and not cache.stale and (pub.stale or (cache.fetched_at or "") > (pub.fetched_at or "")):
        return cache
    return pub


def usage_from(ctx: Context, inp: Inputs, config: Any, account: str | None) -> Usage | None:
    """The best usage there is: the program's source, a published report or Claude Code's cache."""
    config = config if isinstance(config, dict) else {}
    login = config_login(config)
    return _from_source(ctx, inp, UsageLogin(account, login)) or _recorded(ctx, inp, config, login)


def usage_of(ctx: Context, inp: Inputs, homes: list[Entry]) -> Usage | None:
    """The usage of one account that is signed in at several homes: each has its own cache, and the freshest is used."""
    configs = [ctx.read_json(ctx.global_config_path(e.name)) for e in homes]
    login = config_login(configs[0])
    if (own := _from_source(ctx, inp, UsageLogin(None, login))) is not None:
        return own
    best: Usage | None = None
    for config in configs:
        found = _recorded(ctx, inp, config if isinstance(config, dict) else {}, login)
        if found is not None and (
            best is None or (best.stale and not found.stale) or (best.stale == found.stale and (found.fetched_at or "") > (best.fetched_at or ""))
        ):
            best = found
    return best


@io_errors
def publish_usage(inp: Inputs, login: Login, report: UsageReport) -> str:
    """Publish a report for every tool on the machine (B2); returns its path.

    Replaces the file of that login in `<state>/usage/`. `usage` prefers it over Claude Code's cache while it
    is the newer of the two. A report or `login` that is not valid is `INVALID_ENTRY`.
    """
    ms = _millis(report.fetched_at)
    ok = (
        isinstance(login, Login)
        and login_of(login.account_uuid, login.organization_uuid) is not None
        and isinstance(report.source, str)
        and report.source != ""
        and ms is not None
        and isinstance(report.windows, dict)
        and all(_valid_window(w) for w in report.windows.values())
        and isinstance(report.limits, list)
        and all(_valid_limit(m) for m in report.limits)
    )
    if not ok or ms is None:
        raise MultiAccountError(E.INVALID_ENTRY, "invalid usage report")
    ctx = Context(inp)
    path = _report_path(ctx, inp, login)
    directory = ctx.P.dirname(path)
    mkdir_state(ctx, directory, ctx.P.dirname(directory), directory)
    windows = {k: {"utilization": w.get("utilization"), "resetsAt": w.get("resetsAt")} for k, w in report.windows.items()}
    doc = {
        "version": 2, "accountUuid": login.account_uuid, "organizationUuid": login.organization_uuid,
        "source": report.source, "fetchedAt": format_millis(ms), "windows": windows, "limits": _limits(report.limits),
    }
    # no lock: the whole file is replaced, and the last writer wins
    data = (json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8", "backslashreplace")
    write_file_atomic(ctx.fs, ctx.P, path, data)
    return path


def _valid_window(w: object) -> bool:
    if not isinstance(w, dict):
        return False
    return _valid_amount(w.get("utilization"), w.get("resetsAt"))


def _valid_limit(m: object) -> bool:
    if not isinstance(m, dict) or not isinstance(m.get("kind"), str) or not m["kind"]:
        return False
    s = m.get("scopeKey")
    return (s is None or (isinstance(s, str) and s != "")) and _valid_amount(m.get("percent"), m.get("resetsAt"))


def _valid_amount(u: Any, r: object) -> bool:
    return (u is None or (_is_num(u) and u >= 0)) and (r is None or parse_instant(r) is not None)
