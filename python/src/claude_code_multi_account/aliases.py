"""A2: the names of a managed home, and the helpers `create` and `adopt` share to make its first one."""

from __future__ import annotations

import secrets
from collections.abc import Callable

from . import errors as E
from .atomic import Planned, locked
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
        if e.code == "EEXIST":
            raise _in_use(path, name) from e
        if not there:  # a file that was there is not ours to remove
            _quietly(ctx.fs.unlink, path)
        raise


def _in_use(path: str, name: str) -> MultiAccountError:
    return MultiAccountError(E.ACCOUNT_EXISTS, f"{name!r} is in use", path)


def _link_entry(ctx: Context, directory: str, name: str) -> None:
    """Make the link `~/.claude-<name>`. When somebody took the name since it was looked for, it is in use."""
    path = ctx.entry_path(name)
    try:
        ctx.fs.symlink(directory, path, "dir")
    except FsError as e:
        if e.code == "EEXIST":
            raise _in_use(path, name) from e
        raise


def _name_home(ctx: Context, home_id: str, directory: str, name: str, link: bool) -> None:
    """`write_alias` with, on macOS, the link beside the alias file. It makes both or none."""
    write_alias(ctx, home_id, directory, name)
    if link:
        try:
            _link_entry(ctx, directory, name)
        except (FsError, MultiAccountError):
            _quietly(ctx.fs.unlink, ctx.alias_file(name))
            raise


def write_alias(ctx: Context, home_id: str, directory: str, name: str) -> None:
    """Make a new name for a managed home: a link, or a file on macOS."""
    if ctx.uses_alias_files:
        _write_alias_file(ctx, home_id, name)
    else:
        _link_entry(ctx, directory, name)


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


def _alias_lock(ctx: Context, home_dir: str) -> str | None:
    """Every change to the aliases of a homes directory takes the lock `aliases.lock` beside it. None when the data
    directory is gone, so that there is nothing to protect."""
    lock = ctx.P.join(ctx.P.dirname(ctx.P.dirname(home_dir)), "aliases.lock")
    try:
        ctx.fs.stat(ctx.P.dirname(lock))
    except FsError as e:
        if e.code in ("ENOENT", "ENOTDIR"):
            return None
        raise
    return lock


def _change_aliases(inp: Inputs, plan: Callable[[Context], tuple[Entry, str, Callable[[], None]]]) -> AliasResult:
    """Runs an operation on the aliases of a managed home. `plan` makes its checks and gives the account, the path of
    the home and the change."""

    def whole(ctx: Context) -> Planned[AliasResult]:
        entry, home_dir, change = plan(ctx)
        ctx.require_listed(ctx.name_dirs())  # another name may go through this one, and the result names them all
        home_id = entry.home
        assert home_id is not None

        def do() -> AliasResult:
            change()
            return AliasResult(home_id, names_of_home(Context(inp), home_id))

        return Planned(_alias_lock(ctx, home_dir), do)

    return locked(inp, whole)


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


@io_errors
def add_alias(inp: Inputs, ref: str, alias: str, link: bool = False) -> AliasResult:
    """Give a managed home another name (A2). A home that is not managed is `HOME_NOT_MANAGED`, and a name that
    is in use `ACCOUNT_EXISTS`. On macOS, `link` also makes the link `~/.claude-<alias>`, for an alias that the
    home already has too."""

    def plan(ctx: Context) -> tuple[Entry, str, Callable[[], None]]:
        entry = ctx.gate(ref)
        home_id = entry.home
        if home_id is None:
            raise _not_managed(entry.name)
        check_new_name(ctx, alias)
        directory = ctx.real_dir(entry)
        with_link = link and ctx.uses_alias_files

        def change() -> None:
            have = ctx.entry(alias)
            if with_link and have is not None and have.home == home_id and have.file and not _has_link(ctx, alias):
                _link_entry(ctx, directory, alias)
                return
            if (path := taken(ctx, alias)) is not None:
                raise _in_use(path, alias)
            _name_home(ctx, home_id, directory, alias, with_link)

        return entry, directory, change

    return _change_aliases(inp, plan)


@io_errors
def rename_alias(inp: Inputs, alias: str, to: str) -> AliasResult:
    """Give an alias another name (A2). The new one is made first, so an interrupted rename leaves both and
    never none. On macOS a link of the alias is renamed with it, which is a new login for whoever uses it. The
    caller makes sure that nothing runs with the old link as `CLAUDE_CONFIG_DIR`."""

    def plan(ctx: Context) -> tuple[Entry, str, Callable[[], None]]:
        if not is_valid_name(alias):
            raise MultiAccountError(E.INVALID_NAME, f"invalid alias {alias!r}")
        if ctx.is_follower(alias):
            raise _not_managed(alias)
        entry = ctx.gate(alias)
        home_id = entry.home
        if home_id is None or entry.name == "default":
            raise _not_managed(alias)
        check_new_name(ctx, to)

        def change() -> None:
            if (path := taken(ctx, to)) is not None:
                raise _in_use(path, to)
            _through_slot(ctx, alias)
            _through_alias(ctx, alias)
            linked = ctx.uses_alias_files and _has_link(ctx, alias)
            _name_home(ctx, home_id, entry.dir, to, linked)
            _drop_alias(ctx, entry)

        return entry, entry.dir, change

    return _change_aliases(inp, plan)


@io_errors
def remove_alias(inp: Inputs, alias: str, link: bool = False) -> AliasResult:
    """Take a name away from a managed home (A2), never the home. The last name of a home that exists is
    `LAST_ALIAS`; a name whose home is gone can be removed. On macOS, `link` removes only the link."""

    def plan(ctx: Context) -> tuple[Entry, str, Callable[[], None]]:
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
        home_id = entry.home

        def change() -> None:
            _through_slot(ctx, alias)
            _through_alias(ctx, alias)
            if link and entry.file:
                drop_link(ctx, alias)
            elif entry.state == "ok" and len(names_of_home(ctx, home_id)) < 2:
                raise MultiAccountError(E.LAST_ALIAS, f"{alias!r} is the only name of its home")
            else:
                _drop_alias(ctx, entry)

        return entry, entry.dir, change

    return _change_aliases(inp, plan)
