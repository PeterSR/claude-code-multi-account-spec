"""Account discovery: `list_accounts` (the `discover` case op) and `select_accounts`."""

from __future__ import annotations

from collections.abc import Sequence

from . import errors as E
from .authvars import redirect_warnings
from .context import SPEC_FILE, Context, Entry
from .detect import detected, other_entries
from .errors import MultiAccountError
from .homes import lookup
from .fs import FsError
from .inputs import Inputs
from .ioerr import io_errors
from .models import Account, AccountList, Conflict, DetectedAccount, Login, SpecError, SpecWarning, sort_warnings


@io_errors
def list_accounts(inp: Inputs) -> AccountList:
    """The accounts under home (A2), `default` first when it is used, with alias and claim-conflict facts. A
    directory that Claude Code has not run on is left out.

    When the home directory cannot be listed, the result has what can be found without, and the warning
    `LISTING_FAILED`.
    """
    ctx = Context(inp)
    entries = ctx.all_entries()
    warnings = ctx.listing_warnings(ctx.name_dirs()) + ctx.top_warnings()
    accounts: list[Account] = []
    for e in entries:
        if not ctx.counts(e):
            continue
        spec_error = None
        has_spec = has_global = False
        own: list[SpecWarning] = []
        if e.state == "ok":
            has_spec = ctx.is_regular(ctx.P.join(e.dir, SPEC_FILE))
            # a name that follows ~/.claude has the file of what it stands for
            has_global = ctx.is_regular(ctx.global_config_path(e.rep.name if ctx.is_follower(e.name) else e.name))
            sf = ctx.spec_file(e)
            if sf.kind == "invalid":
                spec_error = SpecError(E.SPEC_FILE_INVALID, sf.path)
            own += redirect_warnings(ctx, e.dir)
        if e.name != "default" and e.name in ctx.reserved:
            own.append(SpecWarning(E.RESERVED_NAME))
        accounts.append(
            Account(e.name, e.home, e.dir, ctx.shown_state(e), has_spec, has_global, e.alias_of, spec_error, sort_warnings(own))
        )
    custom, unusable = other_entries(ctx)
    warnings += [SpecWarning(E.NAME_NOT_USABLE, e.dir) for e in custom if e.state == "ok"] + unusable
    return AccountList(accounts, _conflicts(ctx), sort_warnings(warnings))


def chosen(ctx: Context, refs: Sequence[str]) -> list[Entry]:
    """The accounts that references mean, each directory once. One that cannot be reached is an error."""
    out: list[Entry] = []

    def shown_login(e: Entry) -> Login | None:
        """The login in the account object, which follows the environment where an operation by name does not (B1)."""
        left, ctx.no_logins = ctx.no_logins, False
        try:
            return detected(ctx, e).login
        finally:
            ctx.no_logins = left

    for ref in refs:
        for e in lookup(ctx, ref, login_of=shown_login):
            if e.state != "ok":  # only default gets this far
                raise MultiAccountError(E.ACCOUNT_UNAVAILABLE, f"account {e.name!r} is {ctx.shown_state(e)}: {e.dir}", e.dir)
            if e.rep not in out:
                out.append(e.rep)
    return out


@io_errors
def select_accounts(inp: Inputs, names: Sequence[str] | None = None, logins: bool = True) -> list[DetectedAccount]:
    """The accounts a tool should look in, each directory once, as `detect` describes them (B1).

    Without `names` it is every account that is in use, has a name and can be read, `default` first, then by name,
    and `IO_ERROR` when it cannot be found out which there are. Otherwise it is the references given, in that order;
    an account means every home signed in to it, and one that does not exist is an error, never skipped. An alias is
    given under the name of its group's representative. With `logins=False`, `login` is None everywhere.

    A managed directory without a name is not among them without `names`. It is only in `detect`, which is the one
    to use for "everything on this machine".
    """
    ctx = Context(inp)
    ctx.no_logins = not logins
    if names is None:
        ctx.require_listed(ctx.name_dirs())
        entries = ctx.counted()
    else:
        entries = chosen(ctx, names)
    return [detected(ctx, e) for e in entries]


def _conflicts(ctx: Context) -> list[Conflict]:
    groups: dict[tuple[int, int], list[tuple[str, str]]] = {}
    for e in ctx.primaries():
        for claim in ctx.claims(e):
            try:
                st = ctx.fs.stat(claim)
            except FsError:  # missing or unreadable claims are ignored
                continue
            members = groups.setdefault((st.dev, st.ino), [])
            if all(name != e.name for _, name in members):
                members.append((claim, e.name))
    out = [Conflict(m[0][0], [n for _, n in m]) for m in groups.values() if len(m) >= 2]
    return sorted(out, key=lambda c: c.path)
