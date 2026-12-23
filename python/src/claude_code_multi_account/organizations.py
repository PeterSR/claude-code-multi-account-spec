"""B8: whether a conversation would reach another organization."""

from __future__ import annotations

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
from .loginid import is_id
from .models import Organization, Organizations, SessionLocation
from .place import AccountArg, require_place


def crossing(ctx: Context, content: Transcript, target: str | None, config_dir: str) -> tuple[bool | str, str | None, str | None]:
    """Compares the organizations that a conversation has been sent to with that of the account in `config_dir`:
    (`crosses`, `from`, `to`)."""
    owner = content.owner.organization_uuid if content.owner is not None else None
    known = [o for o in [owner, *content.orgs_seen] if o is not None and is_id(o)]
    to = target if is_id(target) else None
    source = known[0] if known else None
    crosses: bool | str = "unknown"
    if to is not None and known:
        other = next((o for o in known if o != to), None)
        if other is not None:
            crosses, source = True, other
        elif not content.org_unknown:
            crosses = False
    # the content goes to the organization of whatever replaces the login, which nobody knows;
    # settings that send the sessions elsewhere take the credentials from there
    if login_may_be_replaced(ctx, config_dir) or redirect_warnings(ctx, config_dir):
        to = None
        if crosses is False:
            crosses = "unknown"
    return crosses, source, to


def _named(ctx: Context, uuids: list[str | None], global_config: str) -> list[Organization | None]:
    """Each organization with the name that a login on this machine has for it, that in `global_config` first."""
    found = detect_quick(ctx)
    configs = [global_config]
    configs += [a.global_config for a in (found.current, found.default) if a is not None]  # can differ from `accounts`
    configs += [a.global_config for a in found.accounts]
    names: dict[str, str] = {}
    for path in configs:
        ident = identity_at(ctx, path)
        if ident is not None and ident.organization_uuid is not None and (ident.organization_name or "").strip(BLANKS):
            names.setdefault(ident.organization_uuid, ident.organization_name or "")
    return [None if u is None else Organization(u, names.get(u)) for u in uuids]


@io_errors
def organizations_of(inp: Inputs, session: SessionLocation, account: AccountArg) -> Organizations:
    """Whether the conversation of `session`, from `find_session` or `locate_session`, would reach another
    organization when `account` (a reference or an account object) goes on with it, or reads it. It is `crosses_org`
    of `plan_move`, with the names to ask with.

    The transcript is read now, whatever the entry says: one that cannot be read is `IO_ERROR`.
    """
    ctx = Context(inp)
    if isinstance(account, str):
        name = ctx.gate(account).name
        global_config, config_dir = ctx.global_config_path(name), ctx.config_home(name)
    else:
        place = require_place(account)
        global_config, config_dir = place.global_config, place.config_dir
    if not ctx.P.is_abs(session.transcript_path):
        raise MultiAccountError(E.INVALID_ENTRY, f"the transcript must be an absolute path, got {session.transcript_path!r}")
    content = scan_transcript(ctx, session.transcript_path, session.slug)
    ident = identity_at(ctx, global_config)
    target = ident.organization_uuid if ident is not None else None
    crosses, source, to = crossing(ctx, content, target, config_dir)
    named = _named(ctx, [source, to], global_config)
    return Organizations(crosses, named[0], named[1])
