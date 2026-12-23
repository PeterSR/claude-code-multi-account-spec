"""A2: the accounts on this machine, the account of a directory and the key to store data about one under."""

from __future__ import annotations

import os
from dataclasses import replace

from . import errors as E
from .authvars import redirect_warnings
from .context import Context, Entry
from .env import dir_delta, kept_delta, name_delta, still_overridden_by
from .errors import MultiAccountError
from .fs import DIR, FsError
from .homes import unnamed_homes
from .inputs import Inputs
from .ioerr import io_errors
from .loginid import config_login
from .mapping import map_config_dir_in
from .models import (
    Detected,
    DetectedAccount,
    LaunchEnv,
    Login,
    SpecWarning,
    UnavailableAccount,
    sort_warnings,
)
from .paths import fold, is_valid_name, nfc


def _login(ctx: Context, global_config: str) -> Login | None:
    return None if ctx.no_logins else config_login(ctx.read_json(global_config))


def label_of(ctx: Context, name: str | None, directory: str) -> str:
    """What a person calls an account: its name, else its directory, with `~` for the home directory."""
    if name:
        return name
    P = ctx.P
    directory, home = P.normalize(directory), P.normalize(ctx.home)
    a, b = (fold(directory), fold(home)) if ctx.case_insensitive else (directory, home)
    if a == b:
        return "~"
    if P.below(a, b):
        return "~" + directory[len(home.rstrip(P.sep)):]
    return directory


def _projects_dir(ctx: Context, config_dir: str) -> str:
    return ctx.key(ctx.P.join(config_dir, "projects"))


def _still_overridden_by(ctx: Context, config_dir: str) -> list[str] | None:
    """What replaces the login of an account that is started with its `launch_env`, None without logins."""
    if ctx.no_logins:
        return None
    return still_overridden_by(ctx, config_dir)


def _describe(ctx: Context, e: Entry, directory: str, global_config: str, delta: LaunchEnv) -> DetectedAccount:
    name = e.name or None
    return DetectedAccount(
        name, e.home, e.kind, e.aliases, directory, global_config, _login(ctx, global_config), delta, ctx.key(directory),
        label=label_of(ctx, name, directory), projects_dir=_projects_dir(ctx, directory),
        overridden_by=_still_overridden_by(ctx, directory),
    )


def _custom(ctx: Context, directory: str) -> DetectedAccount:
    """A directory that no name leads to."""
    global_config = ctx.global_config_in(directory)
    return DetectedAccount(
        None, None, "custom", [], directory, global_config, _login(ctx, global_config),
        dir_delta(ctx, None, directory), ctx.key(directory), label=label_of(ctx, None, directory),
        projects_dir=_projects_dir(ctx, directory), overridden_by=_still_overridden_by(ctx, directory),
    )


def names_dir(ctx: Context, value: str) -> bool:
    """Whether a `CLAUDE_CONFIG_DIR` leads to a directory, also one that cannot be looked at."""
    if not ctx.P.is_abs(value):
        return False
    try:
        return ctx.fs.stat(value).type == DIR
    except FsError as e:
        return e.code not in ("ENOENT", "ENOTDIR", "ELOOP")


def _default_via(ctx: Context) -> str:
    """The value of `CLAUDE_CONFIG_DIR` when it means `~/.claude`, as in a development container, else "". Claude
    Code then has its global config inside that directory, and the account would look signed out by another. In a
    managed slot both are one file."""
    if ctx.via_default is None:
        value = ctx.env.get("CLAUDE_CONFIG_DIR", "")
        if value and (not names_dir(ctx, value) or map_config_dir_in(ctx, value)[0] != "default" or ctx.slot_managed()):
            value = ""
        ctx.via_default = value
    return ctx.via_default


def detected(ctx: Context, e: Entry) -> DetectedAccount:
    """An account by its own directory."""
    is_default = e.name == "default" or ctx.leads_to_default(e)
    via = _default_via(ctx) if is_default else ""
    if via:
        return _describe(ctx, e, e.dir, ctx.global_config_in(via), kept_delta(ctx, "default", via))
    if (e.name == "default" and (e.home is None or not ctx.slot_managed())) or ctx.uses_default_config(e):
        return _as_default(ctx, e)
    directory = ctx.real_dir(e)
    # default gets here only in a managed slot that holds a managed home, whose path says which home it is
    return _describe(ctx, e, directory, ctx.global_config_in(directory), dir_delta(ctx, e.name, directory))


def _as_default(ctx: Context, e: Entry) -> DetectedAccount:
    """An account as plain `claude` uses it."""
    return _describe(ctx, e, e.dir, ctx.own_global_config_path("default"), name_delta(ctx, "default"))


def _default_rep(ctx: Context) -> Entry:
    return ctx.entries()[0].rep


def plain_claude(ctx: Context) -> DetectedAccount:
    """What `claude` runs on when `CLAUDE_CONFIG_DIR` is not set. The account in a managed slot is given by its own
    path, so that a later switch does not change it."""
    e = _default_rep(ctx)
    if ctx.slot_managed():
        return detected(ctx, e)
    directory = ctx.config_home("default")
    return replace(
        _as_default(ctx, e), config_dir=directory, key=ctx.key(directory), projects_dir=_projects_dir(ctx, directory)
    )


def other_entries(ctx: Context) -> tuple[list[Entry], list[SpecWarning]]:
    """The directories `~/.claude-<x>` whose `x` is not a name but that Claude Code has run on. Those that only have
    upper case letters too many can be used as they are (`custom`). For the others, most often copies, there is a
    warning. A link to an account that has a name is neither."""
    known = [*ctx.entries(), *unnamed_homes(ctx)]
    seen = {i for e in known if e.state == "ok" and (i := ctx.ident(e.dir)) is not None}
    usable: list[Entry] = []
    unusable: list[SpecWarning] = []
    for n in ctx.names_in(ctx.home):
        x = n[len(".claude-"):]
        if not n.startswith(".claude-") or (is_valid_name(x) and x != "default"):
            continue
        directory = ctx.P.join(ctx.home, n)
        state, is_dir = ctx.entry_state(directory)
        if state == "ok" and (not is_dir or not ctx.has_evidence(directory) or ctx.ident(directory) in seen):
            continue
        try:
            ctx.fs.lstat(directory)
        except FsError as e:
            if e.code == "ENOENT":
                continue  # it has just been removed
        if not is_valid_name(fold(x)):
            if state == "ok":
                unusable.append(SpecWarning(E.NAME_NOT_USABLE, directory))
            continue
        if state == "ok" and (ident := ctx.ident(directory)) is not None:
            seen.add(ident)
        usable.append(Entry("", directory, state))
    return usable, unusable


def _unavailable_at(
    ctx: Context, unavailable: list[UnavailableAccount], key: str, sure: bool
) -> tuple[UnavailableAccount | None, list[str]]:
    """What is known about a directory that cannot be looked into, with all its names. `default` represents it only
    when there is no other, and a name that follows `~/.claude` never does."""
    found: UnavailableAccount | None = None
    aliases: list[str] = []
    best = 0
    for a in unavailable:
        if a.key != key or ctx.follow(a.config_dir)[1] != sure:  # a key that is not sure can be that of another one
            continue
        if ctx.is_follower(a.name):
            rank = 0
        elif a.state == "conflict":  # it means two directories
            rank = 1
        elif a.name is None:
            rank = 2
        elif a.name == "default":
            rank = 3
        else:
            rank = 4
        if rank > best:
            best, found = rank, a
        if a.name is not None and a.name != a.home:
            aliases.append(a.name)
    return found, sorted(aliases)


def _detect(ctx: Context) -> tuple[Detected, bool]:
    """What there is. The flag is False when nothing was found for certain: an entry at a known path that cannot be
    looked at may as well not be there."""
    accounts: list[DetectedAccount] = []
    unavailable: list[UnavailableAccount] = []
    seen = False

    def add_unavailable(e: Entry, kind: str) -> None:
        nonlocal seen
        name = e.name or None
        state = ctx.shown_state(e)
        unavailable.append(
            UnavailableAccount(name, e.home, kind, e.dir, state, ctx.key(e.dir), label_of(ctx, name, e.dir))
        )
        seen = seen or e.name != "default" or ctx.is_there(e.dir)

    accounts += [detected(ctx, e) for e in ctx.counted()]
    for e in ctx.all_entries():
        if e.state != "ok":
            add_unavailable(e, e.kind)
    for e in unnamed_homes(ctx):
        if e.state == "ok":
            accounts.append(detected(ctx, e))
        else:
            add_unavailable(e, "managed")
    warnings = ctx.listing_warnings(ctx.account_dirs()) + ctx.top_warnings()
    custom, unusable = other_entries(ctx)
    for e in custom:
        if e.state == "ok":
            accounts.append(_custom(ctx, e.dir))
        else:
            add_unavailable(e, "custom")
    warnings += unusable
    current = _current(ctx, accounts, unavailable, warnings)
    default = current if _default_via(ctx) else _plain_default(ctx)
    listed = {i for a in accounts if (i := ctx.ident(a.config_dir)) is not None}
    warnings = [w for w in warnings if not (w.code == E.NAME_NOT_USABLE and w.path and ctx.ident(w.path) in listed)]
    if not ctx.no_logins:
        for a in accounts:
            warnings += redirect_warnings(ctx, a.config_dir)
    complete = (
        not unavailable
        and all(ctx.list_error(d) is None for d in ctx.account_dirs())
        and not any(w.code == E.CONFIG_DIR_MISSING for w in warnings)
    )
    seen = seen or bool(accounts) or (current is not None and ctx.is_there(current.config_dir))
    return Detected(accounts, current, default, unavailable, complete, sort_warnings(warnings)), seen


def _plain_default(ctx: Context) -> DetectedAccount | None:
    """`plain_claude`, None when `default` is not used."""
    default = ctx.entries()[0]
    if ctx.counts(default) and (default.state != "dangling" or ctx.has_home_config()):
        return plain_claude(ctx)
    return None


def _current(
    ctx: Context, accounts: list[DetectedAccount], unavailable: list[UnavailableAccount], warnings: list[SpecWarning]
) -> DetectedAccount | None:
    """The account this process runs on, by `CLAUDE_CONFIG_DIR` alone. Its directory is added to `accounts` or
    `unavailable` when it is in neither."""
    value = ctx.env.get("CLAUDE_CONFIG_DIR", "")
    if not value:
        return _plain_default(ctx)
    if not names_dir(ctx, value):
        warnings.append(SpecWarning(E.CONFIG_DIR_MISSING, value))
        return None
    current = _custom(ctx, value)
    mapped = map_config_dir_in(ctx, value)[0]
    if mapped is not None:
        e = ctx.entry(mapped)
        assert e is not None
        if mapped == "default":
            e = e.rep
        current = replace(
            current, name=e.name, home=e.home, kind=e.kind, aliases=e.aliases, launch_env=kept_delta(ctx, mapped, value),
            label=label_of(ctx, e.name, value),
        )
    # the key of the account that the value means, which can be another spelling of its directory
    key = current.key
    if mapped is not None:
        e = ctx.entry(mapped)
        assert e is not None
        key = ctx.key(e.rep.dir)
    for a in accounts:
        if a.key not in (current.key, key) and not ctx.same_dir(a.config_dir, value):
            continue
        current = replace(current, key=a.key, label=a.label)
        if mapped is None:
            current = replace(current, name=a.name, home=a.home, kind=a.kind, aliases=a.aliases)
        return current
    found, aliases = _unavailable_at(ctx, unavailable, current.key, True)
    if found is None:
        found, aliases = _unavailable_at(ctx, unavailable, key, True)
    # one that is not ok is not mapped to, so it is looked for under the NFC form, which Claude Code reads
    if found is None and mapped is None:
        other, other_aliases = _unavailable_at(ctx, unavailable, ctx.key(nfc(ctx.P.normalize(value))), True)
        if other is not None and other.name is not None:
            found, aliases = other, other_aliases
    if found is not None:
        current = replace(current, key=found.key, label=found.label)
        if mapped is None:
            current = replace(current, name=found.name, home=found.home, kind=found.kind, aliases=aliases)
        return current
    try:
        ctx.fs.stat(value)
        closed = ctx.closed(value)
    except FsError:
        closed = True
    if closed:
        unavailable.append(
            UnavailableAccount(current.name, current.home, current.kind, value, "unreadable", current.key, current.label)
        )
    elif mapped is not None:
        e = ctx.entry(mapped)
        assert e is not None
        entry = detected(ctx, e.rep)
        current = replace(current, label=entry.label)
        accounts.append(entry)
    else:
        accounts.append(current)
    return current


@io_errors
def detect(inp: Inputs, logins: bool = True) -> Detected:
    """The Claude Code accounts on this machine (A2), one or several.

    A machine where Claude Code has not been used gives `CLAUDE_NOT_FOUND`. Where not everything can be listed it
    gives what it finds, with `complete` False and the warning `LISTING_FAILED`, and only when that is nothing it is
    `IO_ERROR`. With `logins=False` no login or settings of an account are read, for programs that run on every
    repaint.
    """
    ctx = Context(inp)
    ctx.no_logins = not logins
    result, seen = _detect(ctx)
    if not seen:
        ctx.require_listed(ctx.account_dirs())
        if not result.unavailable:
            message = "Claude Code has not been used here: there is no ~/.claude and no other account"
            if value := ctx.env.get("CLAUDE_CONFIG_DIR", ""):
                message += f", and CLAUDE_CONFIG_DIR, {value!r}, is no directory"
            raise MultiAccountError(E.CLAUDE_NOT_FOUND, message, ctx.config_home("default"))
    return result


def detect_quick(ctx: Context) -> Detected:
    """What `detect` finds, without logins and without an error."""
    left, ctx.no_logins = ctx.no_logins, True
    try:
        return _detect(ctx)[0]
    finally:
        ctx.no_logins = left


def everywhere(ctx: Context) -> Detected:
    """What `detect` finds, without logins, for the operations that look in every account: it is an error when the
    accounts cannot all be known."""
    ctx.require_listed(ctx.account_dirs())
    return detect_quick(ctx)


def _checked_dir(ctx: Context, directory: str | os.PathLike[str]) -> str:
    path = os.fspath(directory)
    if not ctx.P.is_abs(path):
        raise MultiAccountError(E.INVALID_ENTRY, f"the directory must be an absolute path, got {path!r}")
    return path


@io_errors
def config_dir_key(inp: Inputs, directory: str | os.PathLike[str]) -> str:
    """The key to store data about a config directory under (A2): its real path, with links and junctions followed.
    It is the `key` of an account from `detect`, for a directory from somewhere else, such as a setting of your own.
    The directory can be missing. A path that is not absolute is `INVALID_ENTRY`."""
    ctx = Context(inp)
    return ctx.key(_checked_dir(ctx, directory))


@io_errors
def account_at(inp: Inputs, directory: str | os.PathLike[str], logins: bool = True) -> DetectedAccount:
    """The account of a directory, for a program that has stored a path (A2): the one `detect` gives for it, under
    whichever path, and else a custom one, whose `launch_env` starts Claude Code on the path as given. The directory
    can be missing. A path that is not absolute is `INVALID_ENTRY`.

    Its `state` says whether the directory is there.

    To keep a choice of an account, store the `config_dir` of an entry of `accounts` of `detect`, and start with the
    `launch_env` that this gives for it then. For "whatever plain `claude` uses" store that choice and not a path, and
    take `default` of `detect`.

    It looks for all accounts each time. For many paths, compare `config_dir_key` with the keys from `detect` first.

    It takes any path for a config directory. For a transcript or another file in one, use `account_of_file`.
    """
    ctx = Context(inp)
    path = _checked_dir(ctx, directory)
    ctx.no_logins = not logins
    return stated(ctx, account_in(ctx, path, detect_quick(ctx)))


def stated(ctx: Context, found: DetectedAccount) -> DetectedAccount:
    """With the state of its directory."""
    return replace(found, state=ctx.presence(found.config_dir))


def account_in(ctx: Context, path: str, found: Detected) -> DetectedAccount:
    """The account of a directory, given what `detect` found. Logins are read unless `ctx.no_logins`."""
    key, sure = ctx.follow(path)  # when it is not sure, another account can have the same key
    for a in found.accounts:
        if sure and a.key == key or ctx.same_dir(a.config_dir, path):  # what was found can have been made without logins
            return replace(a, login=_login(ctx, a.global_config), overridden_by=_still_overridden_by(ctx, a.config_dir))
    # an account that is not listed: it has not been used yet, or cannot be looked into
    mapped = map_config_dir_in(ctx, path)[0]
    if mapped is not None:
        e = ctx.entry(mapped)
        assert e is not None
        return detected(ctx, e.rep)
    there, aliases = _unavailable_at(ctx, found.unavailable, key, sure)
    default, sure_default = ctx.follow(ctx.config_home("default"))
    if there is not None and there.name != "default":
        return replace(
            _custom(ctx, there.config_dir), name=there.name, home=there.home, kind=there.kind, aliases=aliases, label=there.label
        )
    if there is not None or sure == sure_default and ctx.fold_eq(key, default):
        e = ctx.entry("default")
        assert e is not None
        return detected(ctx, e)
    return _custom(ctx, path)
