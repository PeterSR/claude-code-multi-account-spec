"""A2 and A3: what a reference means, the list of homes, and the login a home is meant for."""

from __future__ import annotations

from collections.abc import Callable

from . import errors as E
from .authvars import settings_replace_login
from .atomic import Planned, locked
from .context import SPEC_FILE, Context, Entry, require_text
from .errors import MultiAccountError
from .inputs import Inputs
from .ioerr import io_errors
from .fs import FsError
from .loginid import config_login, object_login
from .models import ConfirmedLogin, Home, Login, ResolvedReference, SpecWarning
from .paths import is_valid_name
from .references import account_ref, valid_home_id
from .specfile import merge_spec, spec_lock

# What a home's recorded login says about the current one.
FINE, UNCLEAR, OTHER, SPEC_INVALID = range(4)


def _failure(code: str, path: str | None, message: str) -> MultiAccountError:
    return MultiAccountError(code, message, path or None)


def lookup(
    ctx: Context, ref: str, bind_path: str | None = None, login_of: Callable[[Entry], Login | None] | None = None
) -> list[Entry]:
    """The homes a reference means: one for a name or a home id, and every home signed in to it for an
    account. A home whose settings replace the login is not found by account. `login_of` gives the login a home is
    found by, when it is not the one an operation by name reads.

    A reference that cannot be followed because a directory cannot be listed is an `FsError`, which becomes
    `IO_ERROR` (A2). It is not a `MultiAccountError`, so that what skips unusable references does not skip it."""
    require_text(ref)
    if is_valid_name(ref):
        return [by_name(ctx, ref, bind_path)]
    if valid_home_id(ref):
        return [by_home(ctx, ref, bind_path)]
    parsed = account_ref(ref)
    if parsed is None:
        raise MultiAccountError(E.INVALID_NAME, f"invalid account reference {ref!r}")
    account, org = parsed
    ctx.require_listed(ctx.account_dirs())  # also when one is found: there may be another
    out: list[Entry] = []
    login: Login | None = None
    for e in all_homes(ctx):
        found = login_of(e) if login_of else config_login(ctx.read_json(ctx.global_config_path(e.name)))
        if found is None or found.account_uuid != account or (org is not None and found.organization_uuid != org):
            continue
        if settings_replace_login(ctx, e.dir):
            continue
        if out and found != login:
            raise _failure(
                E.REFERENCE_AMBIGUOUS, bind_path, f"account {account} is signed in to several organizations here: add the organization"
            )
        login = found
        out.append(e)
    if not out:
        raise _failure(E.ACCOUNT_NOT_FOUND, bind_path, f"nothing is signed in to account {ref} here")
    return out


def by_name(ctx: Context, name: str, bind_path: str | None = None) -> Entry:
    e = ctx.entry(name)
    path = ctx.entry_path(name)
    if name == "default":
        assert e is not None
        return e
    if e is None:
        ctx.require_listed(ctx.name_dirs())
        raise _failure(E.ACCOUNT_NOT_FOUND, bind_path or path, f"account {name!r} not found")
    if e.state == "conflict":
        raise _failure(E.ALIAS_CONFLICT, path, f"{name!r} is both an alias and another entry in the home directory")
    if e.state != "ok":
        raise _failure(E.ACCOUNT_UNAVAILABLE, path, f"account {name!r} is {ctx.shown_state(e)}: {path}")
    return e


def by_home(ctx: Context, home: str, bind_path: str | None = None) -> Entry:
    """A managed home by id: through its names, else in the homes directory."""
    for e in ctx.extras:
        if e.name == home and e.state == "ok":
            return e
    for e in ctx.entries()[1:]:
        if e.home != home:
            continue
        if e.state != "ok":
            raise _failure(E.ACCOUNT_UNAVAILABLE, e.dir, f"home {home} is {ctx.shown_state(e)}: {e.dir}")
        return e.representative or e
    directory = ctx.P.join(ctx.homes_dir, home)
    state, is_dir = ctx.entry_state(directory)
    if state == "ok" and is_dir:
        return ctx.extra(home, directory)
    if state == "unreadable" or (state == "dangling" and ctx.is_link(directory)):
        raise _failure(E.ACCOUNT_UNAVAILABLE, directory, f"home {home} is {ctx.presence(directory)}: {directory}")
    ctx.require_listed(ctx.account_dirs())
    raise _failure(E.ACCOUNT_NOT_FOUND, bind_path or directory, f"home {home} not found")


def all_homes(ctx: Context) -> list[Entry]:
    """Every home once that can be read: those with a name first, default before the others, then the managed homes
    that no name leads to."""
    return ctx.primaries() + [e for e in unnamed_homes(ctx) if e.state == "ok"]


def unnamed_homes(ctx: Context) -> list[Entry]:
    """The managed homes that no name leads to, by id, also those that cannot be read. A directory is given once:
    one that is listed by a name, or under an earlier id, is left out."""
    named = ctx.entries()
    known = {e.home for e in named if e.home}
    seen = {i for e in named if e.state in ("ok", "unreadable") and ctx.counts(e) and (i := ctx.ident(e.dir)) is not None}
    out: list[Entry] = []
    for hid in ctx.names_in(ctx.homes_dir):
        directory = ctx.P.join(ctx.homes_dir, hid)
        if not valid_home_id(hid) or hid in known or not _is_home_entry(ctx, directory):
            continue
        ident = ctx.ident(directory)
        if ident is not None:
            if ident in seen:
                continue
            seen.add(ident)
        out.append(ctx.extra(hid, directory))
    return out


def _is_home_entry(ctx: Context, directory: str) -> bool:
    """Whether an entry of the homes directory is a home: a directory, one that cannot be looked at, or a link that
    leads nowhere. A file there is not."""
    state, is_dir = ctx.entry_state(directory)
    if state == "ok":
        return is_dir
    return state != "dangling" or ctx.is_link(directory)


def names_of_home(ctx: Context, home: str) -> list[str]:
    """The names of a managed home, in the order of discovery."""
    return [e.name for e in ctx.entries() if e.home == home and e.name != "default"]


def name_for(ctx: Context, ref: str) -> str:
    """A reference as a name, for an operation that does not need a named account to exist."""
    if is_valid_name(ref):
        if ctx.is_follower(ref):
            return ctx.entries()[0].rep.name
        e = ctx.entry(ref)
        if e is None:  # it may be there
            ctx.require_listed(ctx.name_dirs())
        elif e.state == "conflict":
            by_name(ctx, ref)  # says why
        return ref
    try:
        return ctx.gate(ref).name
    except MultiAccountError as e:
        if e.code == E.ACCOUNT_NOT_FOUND and valid_home_id(ref):
            return ref
        raise


def known(ctx: Context, ref: str) -> str:
    """The name a reference stands for, or the reference itself when it leads to no single home."""
    try:
        return ctx.gate(ref).name
    except MultiAccountError:
        return ref


def means(ctx: Context, ref: str, name: str | None) -> bool:
    """Whether a reference leads to the account of that name. An `FsError` when the reference cannot be followed."""
    if ref == name:
        return True
    try:
        found = ctx.lookup(ref)
        return name is not None and any(ctx.same_account(e.name, name) for e in found)
    except MultiAccountError:
        return False


# ----- the login a home is meant for

def expected_login(ctx: Context, entry: Entry) -> Login | None:
    sf = ctx.spec_file(entry)
    return object_login(sf.data.get("login")) if sf.kind == "ok" and sf.data is not None else None


def check_login(ctx: Context, entry: Entry, global_config: str) -> int:
    """Compares the login a home is meant for with the one in `global_config`. Nothing recorded, signed out
    and replaced by settings are all `FINE`: no other account is billed. An invalid spec file is not: which login
    it recorded is not known."""
    if ctx.spec_file(entry).kind == "invalid":
        return SPEC_INVALID
    want = expected_login(ctx, entry)
    if want is None or settings_replace_login(ctx, entry.dir):
        return FINE
    data = ctx.read_json(global_config)
    if not isinstance(data, dict):
        try:
            ctx.fs.stat(global_config)
        except FsError as e:
            if e.code in ("ENOENT", "ENOTDIR"):
                return FINE
        return UNCLEAR
    have = config_login(data)
    return OTHER if have is not None and have != want else FINE


def refused(ctx: Context, entry: Entry) -> bool:
    """Whether a marker or a claim would not start the home: another login than it is meant for, or an invalid
    spec file."""
    return check_login(ctx, entry, ctx.global_config_path(entry.name)) in (OTHER, SPEC_INVALID)


def login_warnings(ctx: Context, entry: Entry, global_config: str) -> list[SpecWarning]:
    """What is wrong with the login of a home, which is read from `global_config`."""
    result = check_login(ctx, entry, global_config)
    if result == OTHER:
        return [SpecWarning(E.LOGIN_MISMATCH, ctx.P.join(entry.dir, SPEC_FILE))]
    if result == UNCLEAR:
        return [SpecWarning(E.LOGIN_UNKNOWN, global_config)]
    if result == SPEC_INVALID:
        message = "whether the right account is signed in cannot be checked: the spec file of this home is invalid"
        return [SpecWarning(E.LOGIN_UNKNOWN, ctx.spec_file(entry).path, message)]
    return []


# ----- operations

@io_errors
def resolve_reference(inp: Inputs, ref: str) -> ResolvedReference:
    """Find what a reference means (A2). An account can be signed in at several homes, and an account id alone is
    `REFERENCE_AMBIGUOUS` when it is signed in to several organizations here."""
    ctx = Context(inp)
    found = ctx.lookup(ref)
    return ResolvedReference([e.name for e in found], config_login(ctx.read_json(ctx.global_config_path(found[0].name))))


@io_errors
def homes(inp: Inputs) -> list[Home]:
    """Every home once with all its names, also managed homes without one (A2). Default is first when it is used,
    then by name, then by id. A directory that Claude Code has not run on is left out. When a directory that has to
    be listed for this cannot be, that is `IO_ERROR`."""
    ctx = Context(inp)
    ctx.require_listed(ctx.account_dirs())

    def describe(e: Entry) -> Home:
        login = expected = None
        if e.state == "ok":
            login = config_login(ctx.read_json(ctx.global_config_path(e.name)))
            expected = expected_login(ctx, e)
        return Home(e.home, e.kind, e.name, e.dir, e.aliases, login, expected, ctx.shown_state(e))

    named = [describe(e) for e in ctx.all_entries() if e.is_primary and ctx.counts(e)]
    return named + [describe(e) for e in unnamed_homes(ctx)]


@io_errors
def confirm_login(inp: Inputs, ref: str) -> ConfirmedLogin:
    """Record who is signed in at a home as the login it is meant for (A3), in its spec file. A claim or marker
    then refuses the home when someone else is signed in (`LOGIN_MISMATCH`). `LOGIN_UNKNOWN` when nobody is
    signed in or the global config cannot be read."""

    def plan(ctx: Context) -> Planned[ConfirmedLogin]:
        entry = ctx.gate(ref)
        global_config = ctx.global_config_path(entry.name)
        found = config_login(ctx.read_json(global_config))
        if found is None:
            raise MultiAccountError(E.LOGIN_UNKNOWN, f"nobody is signed in to {entry.name!r}", global_config)
        login = {"accountUuid": found.account_uuid, "organizationUuid": found.organization_uuid}

        def do() -> ConfirmedLogin:
            merge_spec(ctx, entry, lambda data, existed: {**data, "login": login})
            return ConfirmedLogin(found)

        return Planned(spec_lock(ctx, entry), do)

    return locked(inp, plan)
