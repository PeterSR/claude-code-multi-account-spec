"""B3: the account that a running Claude Code works on."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from .authvars import redirect_warnings
from .context import Context
from .detect import _detect, stated
from .env import process_overridden_by, settings_closed
from .inputs import EmptyProcessTable, Inputs
from .ioerr import io_errors
from .models import Detected, DetectedAccount, ProcessAccount
from .sessionref import SESSION_ID_RE
from .sessions import _status

# a live record of a process, with the account that it is in
Recorded = tuple[DetectedAccount, dict[str, Any]]


def records_of(ctx: Context, pid: int, accounts: Sequence[DetectedAccount]) -> tuple[list[Recorded], bool]:
    """The live records of a process in `accounts`, each directory once, and whether there are some of another pid
    domain."""
    live: list[Recorded] = []
    foreign = False
    for a in accounts:
        data = ctx.read_json(ctx.P.join(a.config_dir, "sessions", f"{pid}.json"))
        if not isinstance(data, dict):
            continue
        if _status(ctx, ctx.inp, pid, data) == "live":
            live.append((a, data))
        elif data.get("pidDomain") is not None and data["pidDomain"] != ctx.inp.caller_pid_domain:
            foreign = True
    return live, foreign


def _decide(ctx: Context, pid: int, found: Detected, env_known: bool) -> ProcessAccount:
    """Decides between the records of the process and its environment, whose account is the current one of `found` when
    it is known."""
    live, foreign = records_of(ctx, pid, found.accounts)
    default = ctx.config_home("default")
    # an account that ~/.claude leads to can be another one tomorrow, so it takes the only record to know that it was
    # not switched
    moves = ctx.can_move(ctx.env.get("CLAUDE_CONFIG_DIR") or default)
    current = found.current if env_known else None
    state = "" if current is None else stated(ctx, current).state
    own = next((r for r in live if current is not None and r[0].key == current.key), None)
    only = live[0] if len(live) == 1 else None
    record = None if only is None else only[1]
    recorded_in = None if only is None else only[0]
    looked = [a.config_dir for a in (current, recorded_in) if a is not None]  # whose settings matter

    account: DetectedAccount | None = None
    reason: str | None = None
    if state == "unreadable" or any(settings_closed(ctx, d) for d in looked):
        reason = "unreadable"
    elif not env_known and not live and foreign:
        reason = "other_environment"
    elif env_known and state != "ok":
        reason = "no_account"
    elif any(redirect_warnings(ctx, d) for d in looked):
        reason = "redirected"
    elif len(live) > 1 and (own is None or moves):
        reason = "several_records"
    elif env_known and only is not None and own is None:
        reason = "switched"
    elif not env_known and only is not None and ctx.can_move(default) and not ctx.one_dir(default, only[0].config_dir):
        reason = "not_certain"
    elif not live and (not env_known or moves):
        reason = "no_record"
    else:
        account, recorded_in = current if env_known else recorded_in, None
        if own is not None:
            record = own[1]
    sid = None if record is None else record.get("sessionId")
    if not isinstance(sid, str) or SESSION_ID_RE.fullmatch(sid) is None:
        sid = None
    return ProcessAccount(account, sid, record, recorded_in, reason)


def _none(reason: str) -> ProcessAccount:
    return ProcessAccount(None, None, None, None, reason)


@io_errors
def account_of_process(inp: Inputs, pid: int, logins: bool = True) -> ProcessAccount:
    """Which account a running Claude Code uses (B3), from the record that it keeps and, on Linux, from its
    environment. `account` is None when that cannot be told, and `reason` says why.

    Without the environment, so on macOS and Windows, it is the account in which the process was recorded, unless
    `~/.claude` is a link that leads elsewhere now. That can be wrong when a link was changed since the process started:
    B3 has the list.

    With the environment, `overridden_by` of the account is what replaces the login for this process as it runs. For a
    process that is no Claude Code, the answer is the account that one started with the same environment would use.

    Test it with a child process: a record needs the start time of a process that runs.
    """
    if isinstance(pid, bool) or not isinstance(pid, int) or pid < 1:
        return _none("no_process")
    if isinstance(inp.processes, EmptyProcessTable):  # there is nothing to look in
        return _none("unreadable")
    before = inp.processes.lookup(pid)
    if before is None or before.lookup_error:
        return _none("no_process" if before is None else "unreadable")
    read = getattr(inp.processes, "environ", None)
    env = None if read is None else read(pid)
    if env is not None and "HOME" not in env:
        env = None
    if env is not None:
        asking = Context(inp)
        if not asking.P.is_abs(env["HOME"]) or not asking.same_dir(env["HOME"], inp.home):
            return _none("other_environment")  # it has another ~/.claude
        inp = replace(inp, env=dict(env))
    ctx = Context(inp)
    ctx.no_logins = not logins
    result = _decide(ctx, pid, _detect(ctx)[0], env is not None)
    if result.account is not None and env is not None and logins:
        overridden = process_overridden_by(ctx, result.account.config_dir)
        result = replace(result, account=replace(result.account, overridden_by=overridden))
    after = inp.processes.lookup(pid)
    if after != before:  # another process can have got the number meanwhile
        return _none("unreadable" if after is not None and after.lookup_error else "no_process")
    return result
