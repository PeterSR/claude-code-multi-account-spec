"""B7: the active slot (`~/.claude` and `~/.claude.json` as links to an account)."""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterable

from . import errors as E
from .aliases import check_new_name, new_home_dir, remove_link, taken, write_alias, drop_link
from .atomic import Planned, locked
from .context import Context
from .env import credential_manager_in_use
from .errors import MultiAccountError
from .fs import DIR, FILE, JUNCTION, SYMLINK, FsError
from .homes import names_of_home
from .inputs import Inputs
from .ioerr import io_errors
from .models import SlotState
from .paths import is_valid_name
from .references import valid_reference
from .sessions import not_in_use

_MISSING = ("ENOENT", "ENOTDIR")


def _unsupported(ctx: Context) -> bool:
    inp = ctx.inp
    if inp.platform == "darwin":
        return True
    if inp.platform == "win32":
        j = ctx.P.join(ctx.home, ".claude.json")
        return credential_manager_in_use(ctx, j) or not inp.can_create_symlinks
    return False


def slot_in(ctx: Context) -> SlotState:
    """Compute the slot state (B7) from the filesystem."""
    P, fs = ctx.P, ctx.fs
    if _unsupported(ctx):
        return SlotState("unsupported")
    link = P.join(ctx.home, ".claude")
    json_link = P.join(ctx.home, ".claude.json")
    try:
        st = fs.lstat(link)
    except FsError as e:
        return SlotState("unmanaged" if e.code in _MISSING else "broken")
    if st.type == DIR:
        return SlotState("unmanaged")
    if st.type not in (SYMLINK, JUNCTION):
        return SlotState("broken")
    try:
        target = ctx.link_target(fs.readlink(link))
        prefix = P.join(ctx.home, ".claude-")
        name = target[len(prefix):] if target.startswith(prefix) else ""
        if (home_id := ctx.managed_home(target)) is not None:
            # straight to a managed home, so that a new name for it changes nothing here
            names = names_of_home(ctx, home_id)
            name = names[0] if names else home_id
            if not names and ctx.dir_state(target) == "ok":
                ctx.extra(home_id, target)
        elif not is_valid_name(name) or name == "default" or P.join(ctx.home, ".claude-" + name) != target:
            return SlotState("broken")
        if fs.stat(target).type != DIR:
            return SlotState("broken")
        if fs.lstat(json_link).type != SYMLINK:
            return SlotState("broken")
        json_target = ctx.link_target(fs.readlink(json_link))
        if json_target != P.join(target, ".claude.json"):
            return SlotState("broken")
        try:
            if fs.lstat(json_target).type != FILE:
                return SlotState("broken")
        except FsError as e:
            if e.code not in _MISSING:
                return SlotState("broken")
        try:
            credentials = ctx.lstat_type(P.join(target, ".credentials.json"))
        except FsError:  # one that cannot be looked at is not known to be a link
            credentials = None
        if credentials in (SYMLINK, JUNCTION):
            return SlotState("broken")
    except FsError:
        return SlotState("broken")
    entry = ctx.entry(name)
    return SlotState("managed", name, entry.home if entry is not None else None)


@io_errors
def slot(inp: Inputs) -> SlotState:
    """Report `unmanaged`, `managed` (with name), `broken` or `unsupported`."""
    return slot_in(Context(inp))


def _check_slot_name(name: str) -> None:
    """A reference other than `default` (B7)."""
    if not valid_reference(name) or name == "default":
        raise MultiAccountError(E.INVALID_NAME, f"a named account is required, got {name!r}")


def _refuse_if_unsupported(state: SlotState) -> None:
    if state.state == "unsupported":
        raise MultiAccountError(E.SLOT_UNSUPPORTED, "the login would not follow a link here")


def _temp(path: str) -> str:
    return f"{path}.tmp.{os.getpid()}.{secrets.token_hex(6)}"


def _probe_links(ctx: Context) -> None:
    """Prove that both link kinds can be created in `home` before anything is moved."""
    # Python makes a junction only to a directory that exists
    for kind, target in (("file", ctx.P.join(ctx.home, ".claude-slot-probe-target")), ("dir", ctx.home)):
        probe = _temp(ctx.P.join(ctx.home, ".claude-slot-probe"))
        try:
            ctx.fs.symlink(target, probe, kind)
        except FsError as e:
            code = E.SLOT_UNSUPPORTED if ctx.inp.platform == "win32" else E.IO_ERROR
            path = None if code == E.SLOT_UNSUPPORTED else e.path
            raise MultiAccountError(code, f"cannot create links: {e.code}", path) from e
        remove_link(ctx, probe)


def _drop_link(ctx: Context, path: str) -> None:
    """Best effort: this is clean up after a failure."""
    try:
        remove_link(ctx, path)
    except FsError:
        pass


@io_errors
def adopt(inp: Inputs, name: str, force: bool = False, exempt_pids: Iterable[int] = ()) -> SlotState:
    """Turn an unmanaged slot into a managed one by moving `~/.claude` to a new managed home that gets `name` as its
    first alias, and linking both slot links to it.

    Refuses on an existing account, on two competing `.claude.json` files and on a live (or,
    without `force`, unknown) session of `default`; rolls back every step if a later one fails.
    Session records whose pid is in `exempt_pids` are skipped by that check: the caller asserts that
    those processes run with `CLAUDE_CONFIG_DIR` set to an account directory, or otherwise do not follow the slot,
    such as a helper that only receives messages and keeps a session record for that.
    """
    exempt = frozenset(exempt_pids)

    def plan(ctx: Context) -> Planned[SlotState]:
        try:
            had_dir, had_config = _adoptable(ctx, name)
        except (MultiAccountError, FsError) as e:
            return _unsure(ctx, e)

        def do() -> SlotState:
            not_in_use(ctx, ctx.config_home("default"), force, exempt=exempt)
            _probe_links(ctx)
            _adopt(ctx, name, had_dir, had_config)
            return slot_in(Context(inp))  # with the lock held, so that nobody else is in the middle of a change

        return Planned(_slot_lock(ctx), do)

    return locked(inp, plan)


def _slot_lock(ctx: Context) -> str:
    return ctx.P.join(ctx.home, ".claude-slot.lock")


def _unsure(ctx: Context, error: Exception) -> Planned[SlotState]:
    """A check of `adopt` or `activate` that failed: it is made again under the lock of the slot, unless its error
    would be the same at any other moment."""
    if isinstance(error, MultiAccountError) and error.code in (E.SLOT_UNSUPPORTED, E.INVALID_NAME, E.RESERVED_NAME):
        raise error
    return Planned(_slot_lock(ctx), lambda: slot_in(ctx), error)


def _changed() -> MultiAccountError:
    return MultiAccountError(E.SLOT_STATE, "the slot was changed by somebody else")


def _link_of_the_slot(ctx: Context, target: str, path: str, kind: str) -> None:
    try:
        ctx.fs.symlink(target, path, kind)
    except FsError as e:
        if e.code == "EEXIST":
            raise _changed() from e
        raise


def _adoptable(ctx: Context, name: str) -> tuple[bool, bool]:
    """The checks of `adopt`. Says whether `~/.claude` and `~/.claude.json` are there."""
    P = ctx.P
    state = slot_in(ctx)
    _refuse_if_unsupported(state)
    _check_slot_name(name)
    check_new_name(ctx, name)
    if state.state != "unmanaged":
        raise MultiAccountError(E.SLOT_STATE, f"slot is {state.state}, expected unmanaged")
    if (existing := taken(ctx, name)) is not None:
        raise MultiAccountError(E.ACCOUNT_EXISTS, f"{existing} exists", existing)
    link = P.join(ctx.home, ".claude")
    json_link = P.join(ctx.home, ".claude.json")
    inner = P.join(link, ".claude.json")
    had_dir, outer_type = ctx.lstat_type(link) is not None, ctx.lstat_type(json_link)
    inner_type = ctx.lstat_type(inner) if had_dir else None
    if outer_type is not None and inner_type is not None:
        raise MultiAccountError(E.SLOT_CONFLICT, "both ~/.claude.json and ~/.claude/.claude.json exist", inner)
    if outer_type not in (None, FILE):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{json_link} is not a regular file", json_link)
    if outer_type is None and inner_type not in (None, FILE):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{inner} is not a regular file", inner)
    creds = P.join(link, ".credentials.json")
    if had_dir and ctx.lstat_type(creds) in (SYMLINK, JUNCTION):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{creds} is a link", creds)
    return had_dir, outer_type is not None


def _rename_back(ctx: Context, source: str, target: str) -> None:
    """Undoes a rename, never over what somebody has made there in the meantime."""
    if ctx.lstat_type(target) is not None:
        raise FsError("EEXIST", target)
    ctx.fs.rename(source, target)


def _links_to(ctx: Context, path: str, target: str) -> bool:
    try:
        return ctx.link_target(ctx.fs.readlink(path)) == target
    except FsError:
        return False


def _adopt(ctx: Context, name: str, had_dir: bool, had_config: bool) -> None:
    """The changes of `adopt`, or none. When something cannot go back, the error says where it is."""
    P, fs = ctx.P, ctx.fs
    link = P.join(ctx.home, ".claude")
    json_link = P.join(ctx.home, ".claude.json")
    home_id, account = new_home_dir(ctx)
    config = P.join(account, ".claude.json")
    if had_dir:
        fs.rename(link, account)
    else:
        fs.mkdir(account, 0o700)
    config_moved = named = linked = False
    try:
        # What was moved must be what was looked at. When this process stood still for longer than its lock lasts, both
        # can be links into the home that somebody else has made meanwhile, and moving the second would replace the
        # real file there.
        try:
            moved = fs.lstat(account).type
        except FsError as e:
            raise _changed() from e
        if moved != DIR:
            raise _changed()
        if had_config:
            if ctx.lstat_type(config) is not None:
                inner = P.join(link, ".claude.json")
                raise MultiAccountError(E.SLOT_CONFLICT, f"both {json_link} and {inner} exist", inner)
            try:
                found = fs.lstat(json_link).type
            except FsError as e:
                raise _changed() from e
            if found != FILE:
                raise _changed()
            fs.rename(json_link, config)
            config_moved = True
        write_alias(ctx, home_id, account, name)
        named = True
        _link_of_the_slot(ctx, account, link, "dir")
        linked = True
        _link_of_the_slot(ctx, config, json_link, "file")
    except BaseException as cause:
        if linked and _links_to(ctx, link, account):  # unless something else has taken its place
            _drop_link(ctx, link)
        if named:
            try:
                drop_link(ctx, name)
            except FsError:
                pass
        config_back = not config_moved
        if config_moved:
            try:
                _rename_back(ctx, config, json_link)
                config_back = True
            except FsError:
                pass
        paths: list[str] = []
        left: list[str] = []
        if not had_dir:
            try:
                fs.rmdir(account)  # fails when it is not empty
            except FsError:
                pass
        else:
            try:
                _rename_back(ctx, account, link)
                config = P.join(link, ".claude.json")
            except FsError:
                paths.append(account)
                left.append(f"{link} is now {account}")
        if not config_back:
            paths.append(config)
            left.append(f"{json_link} is now {config}")
        if not left:
            raise
        message = f"{' and '.join(left)}, and could not be put back: {cause}"
        raise MultiAccountError(E.IO_ERROR, message, paths[0]) from cause


@io_errors
def activate(inp: Inputs, name: str, force: bool = False, exempt_pids: Iterable[int] = ()) -> SlotState:
    """Re-point a managed slot at an account, straight at the directory of a managed home. Refuses with `SESSION_LIVE` while the
    current slot account has a live (or, without `force`, unknown) session, except records whose pid
    is in `exempt_pids`. The two links are replaced one after the other; on Windows `~/.claude` is
    removed and created again."""
    exempt = frozenset(exempt_pids)

    def plan(ctx: Context) -> Planned[SlotState]:
        try:
            current, account = _activatable(ctx, name)
        except (MultiAccountError, FsError) as e:
            return _unsure(ctx, e)

        def do() -> SlotState:
            not_in_use(ctx, ctx.config_home(current), force, exempt=exempt)
            _switch(ctx, account)
            return slot_in(Context(inp))

        return Planned(_slot_lock(ctx), do)

    return locked(inp, plan)


def _activatable(ctx: Context, name: str) -> tuple[str, str]:
    """The checks of `activate`. Gives the name of the account in the slot and the directory it is to lead to."""
    P = ctx.P
    state = slot_in(ctx)
    _refuse_if_unsupported(state)
    _check_slot_name(name)
    target = ctx.gate(name)
    if state.state != "managed" or state.name is None:
        raise MultiAccountError(E.SLOT_STATE, f"slot is {state.state}, expected managed")
    account = ctx.real_dir(target)
    creds = P.join(account, ".credentials.json")
    config = P.join(account, ".claude.json")
    if ctx.lstat_type(creds) in (SYMLINK, JUNCTION):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{creds} is a link", creds)
    if ctx.lstat_type(config) not in (None, FILE):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{config} is not a regular file", config)
    return state.name, account


def _switch(ctx: Context, account: str) -> None:
    """Points both links of a managed slot at a directory, or leaves both as they are."""
    P = ctx.P
    link = P.join(ctx.home, ".claude")
    json_link = P.join(ctx.home, ".claude.json")
    config = P.join(account, ".claude.json")
    was = ctx.fs.readlink(json_link)
    _replace_link(ctx, config, json_link, "file", False)
    try:
        _replace_link(ctx, account, link, "dir", P.win)
    except BaseException as cause:
        if _links_to(ctx, json_link, config):
            try:
                _replace_link(ctx, was, json_link, "file", False)
            except (FsError, MultiAccountError):
                pass
            else:
                raise
        message = f"{json_link} could not be put back and has to be made a link to {was} again: {cause}"
        raise MultiAccountError(E.IO_ERROR, message, json_link) from cause


def _replace_link(ctx: Context, target: str, path: str, kind: str, remove_first: bool) -> None:
    """Points `path` at `target`: a link under a temporary name is renamed over the old one, or, where that cannot
    be done, the old one is removed first and made again when the new one cannot be."""
    fs = ctx.fs
    if not remove_first:
        tmp = _temp(path)
        fs.symlink(target, tmp, kind)
        try:
            fs.rename(tmp, path)
        except FsError:
            _drop_link(ctx, tmp)
            raise
        return
    old = fs.readlink(path)
    remove_link(ctx, path)
    try:
        fs.symlink(target, path, kind)
    except FsError as cause:
        try:
            fs.symlink(old, path, kind)
        except FsError:
            message = f"{path} was removed and has to be made a link to {old} again: {cause}"
            raise MultiAccountError(E.IO_ERROR, message, path) from cause
        raise
