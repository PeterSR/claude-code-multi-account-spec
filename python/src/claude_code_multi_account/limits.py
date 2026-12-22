"""B5: limits, kept per login (`<state>/limits/`), or in the account when it has no login."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import errors as E
from .atomic import Planned, locked, write_file_atomic
from .authvars import settings_replace_login
from .context import Context
from .errors import MultiAccountError
from .fs import FILE, FsError
from .homes import known
from .inputs import Inputs
from .ioerr import io_errors
from .jsonio import MAX_DEPTH, dumps, parse_json
from .loginid import config_login, login_key, login_of
from .models import LimitEntry, Limits, Login
from .osdirs import os_dirs
from .place import AccountArg, AccountPlace, require_place
from .statedir import mkdir_state
from .timeutil import Instant, format_time, instant_of, parse_instant

STATE_FILE = ".claude-code-multi-account-state.json"


@dataclass(frozen=True)
class _File:
    """Where an account's limits are kept. `login` is None for the file in the account's directory."""

    path: str
    login: Login | None
    # the global config that is there but cannot be understood, so who is signed in is not known
    unclear: str | None = None


def _limits_file(ctx: Context, name: str) -> _File:
    return _limits_file_at(ctx, ctx.config_home(name), ctx.global_config_path(name))


def _limits_file_at(ctx: Context, config_dir: str, global_config: str) -> _File:
    own = ctx.P.join(config_dir, STATE_FILE)
    if settings_replace_login(ctx, config_dir):
        return _File(own, None)
    config = ctx.read_json(global_config)
    if not isinstance(config, dict):
        return _File(own, None, None if _is_missing(ctx, global_config) else global_config)
    login = config_login(config)
    if login is None:
        return _File(own, None)
    return _File(ctx.P.join(os_dirs(ctx.inp).state, "limits", login_key(login) + ".json"), login)


def _is_missing(ctx: Context, path: str) -> bool:
    try:
        ctx.fs.stat(path)
    except FsError as e:
        return e.code in ("ENOENT", "ENOTDIR")
    return False


def _check_clear(file: _File) -> None:
    """Refuses when who is signed in is not known: the entry could end up where nobody looks."""
    if file.unclear is not None:
        raise MultiAccountError(E.STATE_FILE_INVALID, "the global config cannot be read, so whose limit this is is not known", file.unclear)


def _file_for(ctx: Context, target: AccountArg) -> _File:
    """The limits file of a reference, the same for every home of an account, or of an account object."""
    if isinstance(target, str):
        return _limits_file(ctx, ctx.lookup(target)[0].name)
    place = require_place(target)
    return _limits_file_at(ctx, place.config_dir, place.global_config)


def other_logins_first(ctx: Context, candidates: list[str], current: str) -> list[str]:
    """Moves the candidates that share `current`'s login behind the others, keeping the order (B6). A limit
    belongs to the login, so they are no way around one."""
    try:
        ctx.gate(current)
    except MultiAccountError:
        return candidates
    mine = _limits_file(ctx, known(ctx, current)).login
    if mine is None:
        return candidates
    return sorted(candidates, key=lambda c: _limits_file(ctx, known(ctx, c)).login == mine)


class _Invalid(Exception):
    """The state file is present but not understood."""


def _load_state(ctx: Context, file: _File) -> dict[str, Any]:
    """The state object (an empty one when the file or link target is missing).

    Raises `_Invalid` for anything present that is not a version 1 JSON object of the login.
    """
    path, login = file.path, file.login
    try:
        if ctx.fs.stat(path).type != FILE:
            raise _Invalid
        raw = ctx.read_capped(path)
        if raw is None:
            raise _Invalid
        data = parse_json(raw, MAX_DEPTH)
    except FsError as e:
        if e.code in ("ENOENT", "ENOTDIR"):
            ids = {"accountUuid": login.account_uuid, "organizationUuid": login.organization_uuid} if login else {}
            return {"version": 1, **ids, "limits": []}
        raise _Invalid from e
    except ValueError as e:
        raise _Invalid from e
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(data, dict) or isinstance(version, bool) or version != 1:
        raise _Invalid
    if login is not None and login_of(data.get("accountUuid"), data.get("organizationUuid")) != login:
        raise _Invalid
    if "limits" in data and not isinstance(data["limits"], list):
        raise _Invalid
    data.setdefault("limits", [])
    return data


def _until(entry: object) -> Instant | None:
    return parse_instant(entry.get("until")) if isinstance(entry, dict) else None


def _key(entry: object) -> tuple[str, Any] | None:
    if not isinstance(entry, dict) or not isinstance(entry.get("window"), str):
        return None
    return entry["window"], entry.get("model")


def _write_state(ctx: Context, file: _File, change: Callable[[list[Any]], list[Any]]) -> Limits:
    """Read, change and write the state file, whose lock is held."""
    path = file.path
    now = instant_of(ctx.now())
    try:
        state = _load_state(ctx, file)
    except _Invalid as e:
        raise MultiAccountError(E.STATE_FILE_INVALID, "state file is not understood", path) from e
    limits = change(list(state["limits"]))
    state["limits"] = [e for e in limits if (u := _until(e)) is None or u > now]
    state["version"] = 1
    write_file_atomic(ctx.fs, ctx.P, path, dumps(state, indent=2).encode("utf-8"))
    return Limits(state["limits"])


def _validate(entry: LimitEntry) -> None:
    ok = (
        isinstance(entry.window, str) and entry.window != ""
        and (entry.model is None or (isinstance(entry.model, str) and entry.model != ""))
        and parse_instant(entry.until) is not None
        and (entry.reason is None or isinstance(entry.reason, str))
        and (entry.updated_by is None or isinstance(entry.updated_by, str))
    )
    if not ok:
        raise MultiAccountError(E.INVALID_ENTRY, "invalid limit entry")


@io_errors
def mark_limited(inp: Inputs, name: AccountArg, entry: LimitEntry) -> Limits:
    """Record a limit for a reference or an account. The later `until` wins per `(window, model)`; past entries are
    dropped.

    Other tools' entries and keys are preserved verbatim. An unreadable or non-version-1 state
    file is never overwritten (`STATE_FILE_INVALID`); a bad `entry` is `INVALID_ENTRY`.
    """
    return _mark(inp, lambda ctx: _file_for(ctx, name), entry)


@io_errors
def mark_limited_for(inp: Inputs, resolution: AccountPlace | None, entry: LimitEntry) -> Limits:
    """Like `mark_limited` for a `resolve()` result or an account, for a program that runs inside a session, such as
    a status line or a hook.

    A limit seen while a variable of the session's environment replaces the login (`ANTHROPIC_API_KEY` and such) is
    not the login's and must not be recorded. When the account's own `settings.json` replaces it, which the
    `overridden_by` of an account object says too, the limit is recorded in the account's directory, and that is right.
    A resolution without a directory (a pool) is `ACCOUNT_NOT_FOUND`.
    """
    place = require_place(resolution)
    return _mark(inp, lambda ctx: _limits_file_at(ctx, place.config_dir, place.global_config), entry)


def _mark(inp: Inputs, find: Callable[[Context], _File], entry: LimitEntry) -> Limits:
    def plan(ctx: Context) -> Planned[Limits]:
        file = find(ctx)
        _validate(entry)
        _check_clear(file)
        new: dict[str, Any] = {"window": entry.window, "model": entry.model, "until": entry.until}
        if entry.reason is not None:
            new["reason"] = entry.reason
        if entry.updated_by is not None:
            new["updatedBy"] = entry.updated_by
        new["updatedAt"] = format_time(ctx.now())
        new_until = parse_instant(entry.until)
        assert new_until is not None

        def change(limits: list[Any]) -> list[Any]:
            for i, old in enumerate(limits):
                if _key(old) == (entry.window, entry.model):
                    old_until = _until(old)
                    if old_until is None or new_until >= old_until:
                        limits[i] = new
                    return limits
            limits.append(new)
            return limits

        if file.login is not None:  # the lock is in there
            directory = ctx.P.dirname(file.path)
            mkdir_state(ctx, directory, ctx.P.dirname(directory), directory)
        return Planned(file.path + ".lock", lambda: _write_state(ctx, file, change))

    return locked(inp, plan)


@io_errors
def clear_limited(inp: Inputs, name: AccountArg, window: str, model: str | None = None) -> Limits:
    """Remove the `(window, model)` entries and drop past ones. No state file means no write."""

    def plan(ctx: Context) -> Planned[Limits]:
        file = _file_for(ctx, name)
        _check_clear(file)
        if ctx.lstat_type(file.path) is None:
            return Planned(None, lambda: Limits([]))
        return Planned(file.path + ".lock", lambda: _write_state(ctx, file, lambda ls: [e for e in ls if _key(e) != (window, model)]))

    return locked(inp, plan)


def is_available(ctx: Context, name: str, model: str | None) -> bool:
    return _free(ctx, _limits_file(ctx, name), model)


def _free(ctx: Context, file: _File, model: str | None) -> bool:
    """True when no entry applying to `model` has `until > now` (no gate). Unreadable state
    counts as empty."""
    try:
        state = _load_state(ctx, file)
    except _Invalid:
        return True
    now = instant_of(ctx.now())
    for e in state["limits"]:
        until = _until(e)
        if until is None or until <= now:
            continue
        m = e.get("model")
        if m is None or (model is not None and m == model):
            return False
    return True


@io_errors
def available(inp: Inputs, name: AccountArg, model: str | None = None) -> bool:
    """Whether `name` is free of limits applying to `model` at the clock's now."""
    ctx = Context(inp)
    return _free(ctx, _file_for(ctx, name), model)


def _applying(ctx: Context, file: _File, model: str | None) -> list[tuple[Instant, Any]]:
    """Readable entries that apply to `model` (null model, or equal), with their instants."""
    try:
        state = _load_state(ctx, file)
    except _Invalid:
        return []
    out: list[tuple[Instant, Any]] = []
    for e in state["limits"]:
        until = _until(e)
        if until is None:
            continue
        m = e.get("model")
        if m is None or (model is not None and m == model):
            out.append((until, e))
    return out


@io_errors
def limits(inp: Inputs, name: AccountArg) -> Limits:
    """The state file's limit entries in file order (past ones included); unreadable state is empty."""
    ctx = Context(inp)
    try:
        state = _load_state(ctx, _file_for(ctx, name))
    except _Invalid:
        return Limits([])
    out: list[Any] = []
    for e in state["limits"]:
        if not isinstance(e, dict) or not isinstance(e.get("window"), str) or _until(e) is None:
            continue

        def text(k: str) -> str | None:
            v = e.get(k)
            return v if isinstance(v, str) else None

        out.append({
            "window": e["window"], "model": text("model"), "until": e["until"],
            "reason": text("reason"), "updatedBy": text("updatedBy"), "updatedAt": text("updatedAt"),
        })
    return Limits(out)


_YEAR_10000 = 253402300800  # in seconds since the epoch
_FOUR_CENTURIES = 146097 * 86400


@io_errors
def available_at(inp: Inputs, name: AccountArg, model: str | None = None) -> str | None:
    """When `name` is next available for `model`: None if now, else the latest applying `until` in UTC."""
    ctx = Context(inp)
    file = _file_for(ctx, name)
    now = instant_of(ctx.now())
    later = [u for u, _ in _applying(ctx, file, model) if u > now]
    if not later:
        return None
    secs, nanos = max(later)
    # An offset can put the last day of 9999 into the year 10000 in UTC, which datetime does not hold. The calendar
    # repeats every 400 years.
    later_years = 400 if secs >= _YEAR_10000 else 0
    at = datetime.fromtimestamp(secs - later_years // 400 * _FOUR_CENTURIES, timezone.utc)
    text = f"{at.year + later_years:04d}-" + at.strftime("%m-%dT%H:%M:%S")
    ms = nanos // 1_000_000
    return f"{text}.{ms:03d}Z" if ms else text + "Z"
