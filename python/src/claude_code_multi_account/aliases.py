"""A2: the names of a managed home, and the helpers `create` and `adopt` share to make its first one."""

from __future__ import annotations

import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from . import errors as E
from .atomic import lock_dir
from .context import Context, Entry
from .errors import MultiAccountError
from .fs import JUNCTION, LINK_TYPES, FsError
from .homes import names_of_home
from .inputs import Inputs
from .ioerr import io_errors
from .models import AliasResult
from .paths import is_valid_name
from .statedir import mkdir_state


def check_new_name(ctx: Context, name: str) -> None:
    """`INVALID_NAME`, then `RESERVED_NAME`."""
    if not is_valid_name(name):
        raise MultiAccountError(E.INVALID_NAME, f"invalid account name {name!r}")
    if name == "default" or name in ctx.reserved:
        raise MultiAccountError(E.RESERVED_NAME, f"account name {name!r} is reserved")


def taken(ctx: Context, name: str) -> str | None:
    """The entry that already has a name, None when it is free. Any entry counts, a dangling link too."""
    paths = [ctx.entry_path(name)] + ([ctx.alias_file(name)] if ctx.uses_alias_files else [])
    for path in paths:
        if ctx.lstat_type(path) is not None:
            return path
    return None


def new_home_dir(ctx: Context) -> tuple[str, str]:
    """Create the homes directory with its missing parents. The id and path of a new home in it."""
    homes = ctx.homes_dir
    mkdir_state(ctx, homes, ctx.P.dirname(homes), homes)
    home_id = ctx.inp.home_id() if ctx.inp.home_id is not None else "h." + secrets.token_hex(6)
    return home_id, ctx.P.join(homes, home_id)


def _write_alias_file(ctx: Context, home_id: str, name: str) -> None:
    path = ctx.alias_file(name)
    directory = ctx.P.dirname(path)
    mkdir_state(ctx, directory, ctx.P.dirname(directory), directory)
    there = ctx.lstat_type(path) is not None
    try:
        ctx.fs.write_new(path, (home_id + "\n").encode("ascii"), 0o600)
    except FsError as e:
        if not there and e.code != "EEXIST":  # a file that was there is not ours to remove
            _quietly(ctx.fs.unlink, path)
        raise


def write_alias(ctx: Context, home_id: str, directory: str, name: str) -> None:
    """Make a new name for a managed home: a link, or a file on macOS."""
    if ctx.uses_alias_files:
        _write_alias_file(ctx, home_id, name)
    else:
        ctx.fs.symlink(directory, ctx.entry_path(name), "dir")


def remove_link(ctx: Context, path: str) -> None:
    """Remove a symlink or junction, never its target."""
    try:
        junction = ctx.fs.lstat(path).type == JUNCTION
    except FsError:
        junction = False
    (ctx.fs.rmdir if junction else ctx.fs.unlink)(path)


def _quietly(fn: Callable[[str], object], path: str) -> None:
    try:
        fn(path)
    except FsError:
        pass


def drop_link(ctx: Context, name: str) -> None:
    """Remove the link `~/.claude-<name>` and nothing else: a real directory is never touched."""
    path = ctx.entry_path(name)
    try:
        if ctx.fs.lstat(path).is_link:
            remove_link(ctx, path)
    except FsError as e:
        if e.code not in ("ENOENT", "ENOTDIR"):
            raise


def _drop_alias(ctx: Context, entry: Entry) -> None:
    if entry.file:
        try:
            ctx.fs.unlink(ctx.alias_file(entry.name))
        except FsError as e:
            if e.code != "ENOENT":
                raise
    drop_link(ctx, entry.name)


@contextmanager
def _alias_lock(ctx: Context, home_dir: str) -> Iterator[None]:
    """Every change to the aliases of a homes directory takes the lock `aliases.lock` beside it."""
    lock = ctx.P.join(ctx.P.dirname(ctx.P.dirname(home_dir)), "aliases.lock")
    try:
        ctx.fs.stat(ctx.P.dirname(lock))
    except FsError as e:
        if e.code not in ("ENOENT", "ENOTDIR"):
            raise
        # the data directory is gone, so there is nothing to protect
        yield
        return
    with lock_dir(ctx.fs, lock, ctx.clock, ctx.inp.lock_wait):
        yield


def _not_managed(name: str) -> MultiAccountError:
    return MultiAccountError(E.HOME_NOT_MANAGED, f"{name!r} is not a managed home: its name is its directory")


def _goes_through(ctx: Context, path: str, name: str) -> bool:
    """Whether `path` is a link to the entry of a name. Not knowing is an `FsError`, since that link would lead
    nowhere after the name is gone."""
    if ctx.lstat_type(path) not in LINK_TYPES:
        return False
    try:
        target = ctx.fs.readlink(path)
    except FsError as e:
        if e.code == "ENOENT":
            return False
        raise
    return ctx.link_target(target) == ctx.entry_path(name)


def _through_slot(ctx: Context, name: str) -> None:
    """Refuses to take a name away that `~/.claude` goes through."""
    link = ctx.P.join(ctx.home, ".claude")
    if _goes_through(ctx, link, name):
        raise MultiAccountError(E.SLOT_STATE, f"~/.claude goes through {name!r}: activate it again first", link)


def _through_alias(ctx: Context, name: str) -> None:
    """Refuses to take a name away that the link of another one goes through."""
    for entry in ctx.entries():
        if entry.name in (name, "default"):
            continue
        path = ctx.entry_path(entry.name)
        if _goes_through(ctx, path, name):
            raise MultiAccountError(E.ALIAS_IN_USE, f"{entry.name!r} links to {name!r}: remove or rename it first", path)


def _has_link(ctx: Context, name: str) -> bool:
    return ctx.lstat_type(ctx.entry_path(name)) in LINK_TYPES


def _result(inp: Inputs, home_id: str) -> AliasResult:
    return AliasResult(home_id, names_of_home(Context(inp), home_id))


@io_errors
def add_alias(inp: Inputs, ref: str, alias: str, link: bool = False) -> AliasResult:
    """Give a managed home another name (A2). A home that is not managed is `HOME_NOT_MANAGED`, and a name that
    is in use `ACCOUNT_EXISTS`. On macOS, `link` also makes the link `~/.claude-<alias>`, for an alias that the
    home already has too."""
    ctx = Context(inp)
    entry = ctx.gate(ref)
    if entry.home is None:
        raise _not_managed(entry.name)
    check_new_name(ctx, alias)
    ctx.require_listed(ctx.name_dirs())  # the result names them all
    link = link and ctx.uses_alias_files
    directory = ctx.real_dir(entry)
    with _alias_lock(ctx, directory):
        have = ctx.entry(alias)
        if link and have is not None and have.home == entry.home and have.file and not _has_link(ctx, alias):
            ctx.fs.symlink(directory, ctx.entry_path(alias), "dir")
        else:
            if (path := taken(ctx, alias)) is not None:
                raise MultiAccountError(E.ACCOUNT_EXISTS, f"{alias!r} is in use", path)
            write_alias(ctx, entry.home, directory, alias)
            if link:
                ctx.fs.symlink(directory, ctx.entry_path(alias), "dir")
    return _result(inp, entry.home)


@io_errors
def rename_alias(inp: Inputs, alias: str, to: str) -> AliasResult:
    """Give an alias another name (A2). The new one is made first, so an interrupted rename leaves both and
    never none. On macOS a link of the alias is renamed with it, which is a new login for whoever uses it. The
    caller makes sure that nothing runs with the old link as `CLAUDE_CONFIG_DIR`."""
    ctx = Context(inp)
    if not is_valid_name(alias):
        raise MultiAccountError(E.INVALID_NAME, f"invalid alias {alias!r}")
    if ctx.is_follower(alias):
        raise _not_managed(alias)
    entry = ctx.gate(alias)
    if entry.home is None or entry.name == "default":
        raise _not_managed(alias)
    check_new_name(ctx, to)
    ctx.require_listed(ctx.name_dirs())  # another name may go through this one
    with _alias_lock(ctx, entry.dir):
        if (path := taken(ctx, to)) is not None:
            raise MultiAccountError(E.ACCOUNT_EXISTS, f"{to!r} is in use", path)
        _through_slot(ctx, alias)
        _through_alias(ctx, alias)
        link = ctx.uses_alias_files and _has_link(ctx, alias)
        write_alias(ctx, entry.home, entry.dir, to)
        if link:
            ctx.fs.symlink(entry.dir, ctx.entry_path(to), "dir")
        _drop_alias(ctx, entry)
    return _result(inp, entry.home)


@io_errors
def remove_alias(inp: Inputs, alias: str, link: bool = False) -> AliasResult:
    """Take a name away from a managed home (A2), never the home. The last name of a home that exists is
    `LAST_ALIAS`; a name whose home is gone can be removed. On macOS, `link` removes only the link."""
    ctx = Context(inp)
    if not is_valid_name(alias):
        raise MultiAccountError(E.INVALID_NAME, f"invalid alias {alias!r}")
    if ctx.is_follower(alias):
        raise _not_managed(alias)
    entry = ctx.entry(alias)
    if entry is None or entry.home is None or entry.state == "unreadable":
        ctx.gate(alias)  # says why
        raise _not_managed(alias)
    if entry.name == "default":
        raise _not_managed(alias)
    ctx.require_listed(ctx.name_dirs())  # another name may go through this one
    with _alias_lock(ctx, entry.dir):
        _through_slot(ctx, alias)
        _through_alias(ctx, alias)
        if link and entry.file:
            drop_link(ctx, alias)
        elif entry.state == "ok" and len(names_of_home(ctx, entry.home)) < 2:
            raise MultiAccountError(E.LAST_ALIAS, f"{alias!r} is the only name of its home")
        else:
            _drop_alias(ctx, entry)
    return _result(inp, entry.home)
