"""B3: live sessions of an account."""

from __future__ import annotations

import re

from . import errors as E
from .context import Context
from .errors import MultiAccountError
from .fs import FILE, FsError
from .inputs import Inputs
from .ioerr import io_errors
from .models import Session
from .place import AccountArg, require_place

_SESSION_FILE = re.compile(r"([1-9][0-9]{0,9})\.json", re.ASCII)


def blocks(status: str, force: bool) -> bool:
    """A session blocks when it is `live`, or `unknown` and `force` is not set."""
    return status == "live" or (status == "unknown" and not force)


def _read_sessions(ctx: Context, config_dir: str, records: bool = False) -> tuple[list[Session], list[int]]:
    """The session records under `<config dir>/sessions`, sorted by pid, and the pids of the records that are there
    and cannot be read. A directory that is there and cannot be listed is an `FsError`."""
    inp = ctx.inp
    sessions_dir = ctx.P.join(config_dir, "sessions")
    try:
        names = ctx.fs.readdir(sessions_dir)
    except FsError as e:
        if e.code in ("ENOENT", "ENOTDIR"):
            return [], []
        raise
    out: list[Session] = []
    unread: list[int] = []
    for fname in names:
        m = _SESSION_FILE.fullmatch(fname)
        if not m:
            continue
        pid = int(m.group(1))
        path = ctx.P.join(sessions_dir, fname)
        data = ctx.read_json(path)
        if not isinstance(data, dict):
            if data is None and _unreadable(ctx, path):
                unread.append(pid)
            continue
        sid = data.get("sessionId")
        sid = sid if isinstance(sid, str) else None
        out.append(Session(pid, sid, _status(ctx, inp, pid, data), data if records else None))
    return sorted(out, key=lambda s: s.pid), unread


def _unreadable(ctx: Context, path: str) -> bool:
    """Whether a file is there and cannot be opened or read."""
    try:
        if ctx.fs.stat(path).type == FILE:
            ctx.read_capped(path)
    except FsError as e:
        return e.code not in ("ENOENT", "ENOTDIR")
    return False


def live_sessions_in(ctx: Context, config_dir: str, records: bool = False) -> list[Session]:
    """Sessions registered under `<config dir>/sessions`, sorted by pid (no account gate). What cannot be read is no
    session."""
    try:
        return _read_sessions(ctx, config_dir, records)[0]
    except FsError:
        return []


def not_in_use(
    ctx: Context, config_dir: str, force: bool, session_id: str | None = None, exempt: frozenset[int] = frozenset()
) -> None:
    """Refuses to change the files of a config home that a session uses (B3): the one with that id, or any without
    one. A record that cannot be read counts as `unknown` and as that session. A directory with the records that
    cannot be listed is an `FsError`."""
    found, unread = _read_sessions(ctx, config_dir)
    found += [Session(pid, session_id, "unknown") for pid in unread]
    for s in found:
        if s.pid in exempt or (session_id is not None and s.session_id != session_id):
            continue
        if blocks(s.status, force):
            raise MultiAccountError(E.SESSION_LIVE, f"the session with pid {s.pid} is {s.status}")


def _status(ctx: Context, inp: Inputs, pid: int, data: dict[str, object]) -> str:
    domain = data.get("pidDomain")
    if domain is not None and domain != inp.caller_pid_domain:
        return "unknown"
    proc = inp.processes.lookup(pid)
    if proc is None:
        return "dead"
    if proc.lookup_error:
        return "unknown"
    file_ft = data.get("procStartFt")
    if isinstance(file_ft, str) and file_ft:
        return "live" if file_ft == proc.proc_start_ft else "dead"
    file_start = data.get("procStart")
    if isinstance(file_start, str):
        return "live" if file_start == proc.proc_start else "dead"
    return "unknown"


@io_errors
def live_sessions(inp: Inputs, name: AccountArg, records: bool = False) -> list[Session]:
    """Sessions of `name`, a reference or an account. `live`: the pid exists and its start marker matches the record;
    `dead`: no such pid or a different start marker; `unknown`: another pid domain, or a record
    without a start marker. Best effort: Claude Code does not register every process.

    With `records=True` each session has `record`, the file as Claude Code wrote it. It says what somebody works on
    and where, so do not pass it on unread."""
    ctx = Context(inp)
    if isinstance(name, str):
        return live_sessions_in(ctx, ctx.config_home(ctx.gate(name).name), records=records)
    return live_sessions_in(ctx, require_place(name).config_dir, records=records)


@io_errors
def session_of_pid(inp: Inputs, name: AccountArg, pid: int) -> str | None:
    """The `sessionId` in `<config home>/sessions/<pid>.json` of a reference or an account, or None. No liveness
    check."""
    ctx = Context(inp)
    if isinstance(name, str):
        directory = ctx.config_home(ctx.gate(name).name)
    else:
        directory = require_place(name).config_dir
    if isinstance(pid, bool) or not isinstance(pid, int) or pid < 1:
        return None
    data = ctx.read_json(ctx.P.join(directory, "sessions", f"{pid}.json"))
    sid = data.get("sessionId") if isinstance(data, dict) else None
    return sid if isinstance(sid, str) and sid else None
