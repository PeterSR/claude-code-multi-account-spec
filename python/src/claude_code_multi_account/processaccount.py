"""B3: the account that a running Claude Code works on."""

from __future__ import annotations

from dataclasses import replace

from .authvars import redirect_warnings
from .context import Context
from .detect import _detect, stated
from .env import process_overridden_by, settings_closed
from .inputs import Inputs
from .ioerr import io_errors
from .models import Detected, DetectedAccount, ProcessAccount
from .sessionref import SESSION_ID_RE
from .sessions import _status


def _decide(ctx: Context, pid: int, found: Detected, env_known: bool) -> tuple[DetectedAccount, str | None] | None:
    """Decides between the records of the process and its environment, whose account is the current one of `found` when
    it is known."""
    records: dict[str, str | None] = {}  # by the key of the account
    recorded: DetectedAccount | None = None
    for a in found.accounts:
        data = ctx.read_json(ctx.P.join(a.config_dir, "sessions", f"{pid}.json"))
        if not isinstance(data, dict) or _status(ctx, ctx.inp, pid, data) != "live":
            continue
        sid = data.get("sessionId")
        records[a.key] = sid if isinstance(sid, str) and SESSION_ID_RE.fullmatch(sid) else None
        recorded = a
    default = ctx.config_home("default")
    if not env_known:
        # it may have been started as plain claude, which goes where ~/.claude leads now
        if recorded is None or len(records) != 1 or ctx.is_link(default) and ctx.key(default) != recorded.key:
            return None
        return recorded, records[recorded.key]
    current = found.current
    if current is None or stated(ctx, current).state != "ok":
        return None
    path = ctx.env.get("CLAUDE_CONFIG_DIR") or default
    if records and current.key not in records or len(records) != 1 and ctx.can_move(path):
        return None
    return current, records.get(current.key)


@io_errors
def account_of_process(inp: Inputs, pid: int, logins: bool = True) -> ProcessAccount | None:
    """Which account a running Claude Code uses (B3), from the record that it keeps and, on Linux, from its
    environment. None when that cannot be told: the process is gone, the two do not agree, the settings of the account
    send its sessions elsewhere or cannot be read, or `~/.claude` is a link that leads to another account than the one
    with the record.

    Without the environment, so on macOS and Windows, it is the account in which the process was recorded, unless
    `~/.claude` is a link that leads elsewhere now. That can be wrong when a link was changed since the process started:
    B3 has the list.

    With the environment, `overridden_by` of the account is what replaces the login for this process as it runs. For a
    process that is no Claude Code, the answer is the account that one started with the same environment would use.
    """
    if isinstance(pid, bool) or not isinstance(pid, int) or pid < 1:
        return None
    before = inp.processes.lookup(pid)
    if before is None or before.lookup_error:
        return None
    read = getattr(inp.processes, "environ", None)
    env = None if read is None else read(pid)
    if env is not None and "HOME" not in env:
        env = None
    if env is not None:
        asking = Context(inp)
        if not asking.P.is_abs(env["HOME"]) or not asking.same_dir(env["HOME"], inp.home):
            return None  # it has another ~/.claude
        inp = replace(inp, env=dict(env))
    ctx = Context(inp)
    ctx.no_logins = not logins
    answer = _decide(ctx, pid, _detect(ctx)[0], env is not None)
    if answer is None:
        return None
    account, session_id = answer
    if redirect_warnings(ctx, account.config_dir) or settings_closed(ctx, account.config_dir):
        return None
    if env is not None and logins:
        account = replace(account, overridden_by=process_overridden_by(ctx, account.config_dir))
    if inp.processes.lookup(pid) != before:  # another process can have got the number meanwhile
        return None
    return ProcessAccount(account, session_id)
