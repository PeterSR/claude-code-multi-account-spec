"""B3: live sessions of an account."""

from __future__ import annotations

import re

from .context import Context
from .fs import FsError
from .inputs import Inputs
from .ioerr import io_errors
from .models import Session
from .place import AccountArg, require_place

_SESSION_FILE = re.compile(r"([1-9][0-9]{0,9})\.json", re.ASCII)


def blocks(status: str, force: bool) -> bool:
    """A session blocks when it is `live`, or `unknown` and `force` is not set."""
    return status == "live" or (status == "unknown" and not force)


def live_sessions_in(ctx: Context, config_dir: str, gate: bool = False, records: bool = False) -> list[Session]:
    """Sessions registered under `<config dir>/sessions`, sorted by pid (no account gate). With `gate`, for a check
    before something is changed, records that cannot be looked at are an `FsError` and not no session."""
    inp = ctx.inp
    sessions_dir = ctx.P.join(config_dir, "sessions")
    try:
        names = ctx.fs.readdir(sessions_dir)
    except FsError as e:
        if gate and e.code not in ("ENOENT", "ENOTDIR"):
            raise
        return []
    out: list[Session] = []
    for fname in names:
        m = _SESSION_FILE.fullmatch(fname)
        if not m:
            continue
        path = ctx.P.join(sessions_dir, fname)
        if gate:
            ctx.lstat_type(path)
        data = ctx.read_json(path)
        if not isinstance(data, dict):
            continue
        pid = int(m.group(1))
        sid = data.get("sessionId")
        out.append(Session(pid, sid if isinstance(sid, str) else None, _status(ctx, inp, pid, data), data if records else None))
    return sorted(out, key=lambda s: s.pid)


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
