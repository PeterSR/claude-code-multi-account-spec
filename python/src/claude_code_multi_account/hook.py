"""B3: the account of the session that called a program as a hook or a status line."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

from .authvars import redirect_warnings
from .context import Context
from .detect import _login, account_in, detect_quick, stated
from .env import process_overridden_by
from .fileof import _account_above, _home_of_file
from .inputs import Inputs
from .ioerr import io_errors
from .models import Detected, DetectedAccount, HookAccount
from .organizations import leads_to
from .processaccount import records_of
from .sessions import _SESSION_FILE, live_sessions_in, status_of


def _recorded_elsewhere(ctx: Context, payload: Mapping[str, object], account: DetectedAccount, found: Detected) -> bool:
    """Whether the session of a payload has its live records in other accounts than `account` only, as after a link was
    changed. It goes by the pid of Claude Code, else by the session id."""
    accounts = list(found.accounts)
    if all(a.key != account.key for a in accounts):  # a directory without a name
        accounts.append(account)
    where: list[str] = []
    pid = _SESSION_FILE.fullmatch(ctx.env.get("CLAUDE_PID", "") + ".json")
    session_id = payload.get("session_id")
    if pid is not None:
        where = [a.key for a, _ in records_of(ctx, int(pid.group(1)), accounts)[0]]
    elif isinstance(session_id, str):
        where = [a.key for a in accounts if status_of(live_sessions_in(ctx, a.config_dir), session_id) == "live"]
    return bool(where) and account.key not in where


def _decide(ctx: Context, payload: object, found: Detected) -> tuple[DetectedAccount | None, str | None, bool]:
    """The account of a payload, or a reason. The flag says whether the environment is that of the session."""
    if not isinstance(payload, Mapping):
        return None, "unknown_path", False
    variable = ctx.env.get("CLAUDE_CONFIG_DIR", "")
    default = ctx.config_home("default")
    path = payload.get("transcript_path")
    known = True
    if path is None or isinstance(path, str) and not path:
        if found.current is None:
            return None, "no_account", False
        account = stated(ctx, found.current)
    elif not isinstance(path, str) or not ctx.P.is_abs(path):
        return None, "unknown_path", False
    else:
        directory = _home_of_file(ctx, path, found)
        if directory is None:
            return None, "unknown_path", False
        account = stated(ctx, account_in(ctx, directory, found))
        if account.state != "ok":
            return None, "unknown_path", False
        current = found.current
        is_current = current is not None and (
            current.key == account.key or ctx.same_dir(current.config_dir, account.config_dir)
        )
        if variable:
            if current is None or not is_current and current.projects_dir != account.projects_dir:
                return None, "disagree", False
            account = stated(ctx, current)
            if account.state != "ok":
                return None, "disagree", False
        else:
            # Claude Code writes the path as its config directory is given, so one inside an account is certain
            shared = any(a.projects_dir == account.projects_dir and a.key != account.key for a in found.accounts)
            if shared and _account_above(ctx, ctx.P.normalize(path), found) is None:
                return None, "several_accounts", False
            # one that does not go over the link ~/.claude was started with the variable, which was taken out since
            known = is_current and (not ctx.is_link(default) or ctx.can_move(path))
            if known and current is not None:
                account = stated(ctx, current)
    if _recorded_elsewhere(ctx, payload, account, found):
        return None, "switched", False
    here = account.config_dir
    if redirect_warnings(ctx, here) or not ctx.has_own_config(here) and any(
        leads_to(ctx, a.config_dir, here) for a in found.accounts
    ):
        return None, "redirected", False
    return account, None, known and not ctx.env.get("CLAUDE_CODE_SUBPROCESS_ENV_SCRUB")


@io_errors
def account_of_hook(inp: Inputs, payload: object, logins: bool = True) -> HookAccount:
    """On which account the session runs that called this program as a hook or a status line (B3). `payload` is the
    parsed JSON that Claude Code gives on standard input. `account` is None when it cannot be told, and `reason` says
    why: record nothing about an account then.

    It goes by `transcript_path`, and by the environment only where that has none: Claude Code can take
    `CLAUDE_CONFIG_DIR` and API keys out of the environment of its children, so `current` of `detect` is not enough
    there. `overridden_by` of the account is None when that has happened, or with `logins=False`, which means that
    nobody knows whether a key replaces the login.
    """
    ctx = Context(inp)
    ctx.no_logins = True
    account, reason, known = _decide(ctx, payload, detect_quick(ctx))
    if account is None:
        return HookAccount(None, reason)
    ctx.no_logins = not logins
    overridden = process_overridden_by(ctx, account.config_dir) if known and logins else None
    return HookAccount(replace(account, login=_login(ctx, account.global_config), overridden_by=overridden), None)
