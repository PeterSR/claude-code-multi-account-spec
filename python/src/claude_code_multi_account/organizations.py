"""B8: whether to ask before an account goes on with a conversation, and how it is resumed."""

from __future__ import annotations

from dataclasses import replace

from . import errors as E
from .authvars import BLANKS, redirect_warnings
from .context import Context
from .detect import detect_quick
from .env import login_may_be_replaced
from .errors import MultiAccountError
from .identity import identity_at
from .inputs import Inputs
from .ioerr import io_errors
from .locate import Transcript, scan_transcript
from .loginid import is_id, login_of
from .models import Identity, Organization, Organizations, Resume, SessionLocation, SessionOwner
from .place import AccountArg, require_place


def one_dir(ctx: Context, a: str, b: str) -> bool:
    """Whether two paths are one config directory."""
    return ctx.key(a) == ctx.key(b) or ctx.same_dir(a, b)


def leads_to(ctx: Context, config_dir: str, directory: str) -> bool:
    """Whether the settings of an account send its sessions to `directory`."""
    away = redirect_warnings(ctx, config_dir)
    target = away[0].target if away else None
    return target is not None and ctx.P.is_abs(target) and one_dir(ctx, target, directory)


def _may_be_elsewhere(ctx: Context, config_dir: str) -> bool:
    """Whether what an account sends may go to another organization than that of its login: something replaces the
    login, or its settings send the sessions elsewhere, and then the credentials are taken from there."""
    return login_may_be_replaced(ctx, config_dir) or bool(redirect_warnings(ctx, config_dir))


def crossing(ctx: Context, content: Transcript, session_dir: str, global_config: str, config_dir: str) -> Organizations:
    """Compares the organizations that a conversation in `session_dir` has been sent to with that of the account in
    `config_dir` (B8). It leaves `resume` out."""
    owner = content.owner.organization_uuid if content.owner is not None else None
    seen = list(dict.fromkeys(o for o in [owner, *content.orgs_seen] if o is not None and is_id(o)))
    ident = identity_at(ctx, global_config)
    to = ident.organization_uuid if ident is not None and is_id(ident.organization_uuid) else None
    same = one_dir(ctx, session_dir, config_dir) or leads_to(ctx, config_dir, session_dir)
    replaced = _may_be_elsewhere(ctx, config_dir)

    def differs(organization: str) -> bool:
        return to is not None and organization != to

    other = any(differs(o) for o in seen)
    reason: str | None = None
    if to is None:
        reason = "account_unknown"
    elif replaced:
        reason = "account_login_replaced"
    elif other:
        pass
    elif not same and _may_be_elsewhere(ctx, session_dir):
        reason = "session_login_replaced"
    elif not seen or content.org_unknown:
        reason = "session_unknown"
    crosses: bool | str = True if other else "unknown" if reason is not None else False
    ask = crosses is not False
    if same:  # only somebody who has signed in to another organization there since
        ask = to is not None and bool(seen) and to not in seen
    seen.sort(key=lambda o: not differs(o))
    there = [] if replaced or to is None else [to]
    named = _named(ctx, [*seen, *there], global_config)
    return Organizations(ask, crosses, reason, named[: len(seen)], named[-1] if there else None, None)


def _named(ctx: Context, uuids: list[str], global_config: str) -> list[Organization]:
    """Each organization with the name that a login on this machine has for it, that in `global_config` first."""
    if not uuids:
        return []
    found = detect_quick(ctx)
    configs = [global_config]
    configs += [a.global_config for a in (found.current, found.default) if a is not None]  # can differ from `accounts`
    configs += [a.global_config for a in found.accounts]
    names: dict[str, str] = {}
    for path in configs:
        ident = identity_at(ctx, path)
        if ident is not None and ident.organization_uuid is not None and (ident.organization_name or "").strip(BLANKS):
            names.setdefault(ident.organization_uuid, ident.organization_name or "")
    return [Organization(u, names.get(u)) for u in uuids]


@io_errors
def organizations_of(inp: Inputs, session: SessionLocation, account: AccountArg) -> Organizations:
    """Whether to ask the user before `account` (a reference or an account object) goes on with the conversation of
    `session`, from `find_session` or `locate_session`, or reads it, and how it goes on.

    The transcript is read now, whatever the entry says: one that cannot be read is `IO_ERROR`.
    """
    ctx = Context(inp)
    if isinstance(account, str):
        name = ctx.gate(account).name
        global_config, config_dir = ctx.global_config_path(name), ctx.config_home(name)
    else:
        place = require_place(account)
        global_config, config_dir = place.global_config, place.config_dir
    for path in (session.transcript_path, session.config_dir):
        if not ctx.P.is_abs(path):
            raise MultiAccountError(E.INVALID_ENTRY, f"the paths of a session must be absolute, got {path!r}")
    content = scan_transcript(ctx, session.transcript_path, session.slug)
    result = crossing(ctx, content, session.config_dir, global_config, config_dir)
    # on an account whose sessions are elsewhere, `claude --resume` does not find it
    if not one_dir(ctx, session.config_dir, config_dir) or redirect_warnings(ctx, config_dir):
        return result
    differ = logins_differ(content.owner, identity_at(ctx, global_config))
    # where nobody is asked although something is not known, the refusal of Claude Code is the question
    allow = differ is not False and (result.ask or result.reason is None)
    session_id = ctx.P.split(session.transcript_path)[1][-1].removesuffix(".jsonl")
    return replace(result, resume=resume_args(session_id, content.cwd, allow))


def logins_differ(owner: SessionOwner | None, ident: Identity | None) -> bool | str:
    """Compares the owner of a transcript with who is signed in (B8): True, False or "unknown"."""
    if owner is None or ident is None:
        return "unknown"
    from_login = login_of(owner.account_uuid, owner.organization_uuid)
    to_login = login_of(ident.account_uuid, ident.organization_uuid)
    return "unknown" if from_login is None or to_login is None else from_login != to_login


def resume_args(session_id: str, cwd: str | None, allow_switch: bool) -> Resume:
    return Resume(cwd, ["--resume", session_id, *(["--allow-account-switch"] if allow_switch else [])])
