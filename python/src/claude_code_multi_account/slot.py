"""B7: the active slot (`~/.claude` and `~/.claude.json` as links to an account)."""

from __future__ import annotations

import os
import secrets
from collections.abc import Callable, Iterable

from . import errors as E
from .aliases import check_new_name, new_home_dir, remove_link, taken, write_alias, drop_link
from .atomic import lock_dir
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
from .sessions import blocks, live_sessions_in

_MISSING = ("ENOENT", "ENOTDIR")


def _unsupported(ctx: Context) -> bool:
    inp = ctx.inp
    if inp.platform == "darwin":
        return True
    if inp.platform == "win32":
        j = ctx.P.join(ctx.home, ".claude.json")
        return credential_manager_in_use(ctx, j) or not inp.can_create_symlinks
    return False


def _lstat_type(ctx: Context, path: str) -> str | None:
    try:
        return ctx.fs.lstat(path).type
    except FsError:
        return None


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
        if _lstat_type(ctx, P.join(target, ".credentials.json")) in (SYMLINK, JUNCTION):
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
    for kind in ("file", "dir"):
        probe = _temp(ctx.P.join(ctx.home, ".claude-slot-probe"))
        try:
            ctx.fs.symlink(ctx.P.join(ctx.home, ".claude-slot-probe-target"), probe, kind)
        except FsError as e:
            code = E.SLOT_UNSUPPORTED if ctx.inp.platform == "win32" else E.IO_ERROR
            path = None if code == E.SLOT_UNSUPPORTED else e.path
            raise MultiAccountError(code, f"cannot create links: {e.code}", path) from e
        _drop_link(ctx, probe)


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
    ctx = Context(inp)
    exempt = frozenset(exempt_pids)
    P, fs = ctx.P, ctx.fs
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
    outer_type, inner_type = _lstat_type(ctx, json_link), _lstat_type(ctx, inner)
    if outer_type is not None and inner_type is not None:
        raise MultiAccountError(E.SLOT_CONFLICT, "both ~/.claude.json and ~/.claude/.claude.json exist", inner)
    if outer_type not in (None, FILE):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{json_link} is not a regular file", json_link)
    if outer_type is None and inner_type not in (None, FILE):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{inner} is not a regular file", inner)
    creds = P.join(link, ".credentials.json")
    if _lstat_type(ctx, creds) in (SYMLINK, JUNCTION):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{creds} is a link", creds)
    assert inp.clock is not None
    with lock_dir(fs, P.join(ctx.home, ".claude-slot.lock"), inp.clock, inp.lock_wait):
        if any(blocks(s.status, force) for s in live_sessions_in(ctx, ctx.config_home("default")) if s.pid not in exempt):
            raise MultiAccountError(E.SESSION_LIVE, "default has a live or unknown session")
        _probe_links(ctx)
        home_id, account = new_home_dir(ctx)
        undo: list[Callable[[], None]] = []
        try:
            if _lstat_type(ctx, link) is not None:
                fs.rename(link, account)
                undo.append(lambda: fs.rename(account, link))
            else:
                fs.mkdir(account, 0o700)
                undo.append(lambda: fs.rmdir(account))
            new_inner = P.join(account, ".claude.json")
            if outer_type is not None:
                fs.rename(json_link, new_inner)
                undo.append(lambda: fs.rename(new_inner, json_link))
            write_alias(ctx, home_id, account, name)
            undo.append(lambda: drop_link(ctx, name))
            fs.symlink(account, link, "dir")
            undo.append(lambda: _drop_link(ctx, link))
            fs.symlink(new_inner, json_link, "file")
        except FsError:
            for step in reversed(undo):
                try:
                    step()
                except FsError:
                    pass
            raise
    return slot_in(Context(inp))


@io_errors
def activate(inp: Inputs, name: str, force: bool = False, exempt_pids: Iterable[int] = ()) -> SlotState:
    """Re-point a managed slot at an account, straight at the directory of a managed home. Refuses with `SESSION_LIVE` while the
    current slot account has a live (or, without `force`, unknown) session, except records whose pid
    is in `exempt_pids`. The two links are replaced one after the other; on Windows `~/.claude` is
    removed and created again."""
    ctx = Context(inp)
    exempt = frozenset(exempt_pids)
    P, fs = ctx.P, ctx.fs
    state = slot_in(ctx)
    _refuse_if_unsupported(state)
    _check_slot_name(name)
    target = ctx.gate(name)
    if state.state != "managed" or state.name is None:
        raise MultiAccountError(E.SLOT_STATE, f"slot is {state.state}, expected managed")
    account = ctx.real_dir(target)
    creds = P.join(account, ".credentials.json")
    target_json = P.join(account, ".claude.json")
    if _lstat_type(ctx, creds) in (SYMLINK, JUNCTION):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{creds} is a link", creds)
    if _lstat_type(ctx, target_json) not in (None, FILE):
        raise MultiAccountError(E.SLOT_TARGET_INVALID, f"{target_json} is not a regular file", target_json)
    link = P.join(ctx.home, ".claude")
    json_link = P.join(ctx.home, ".claude.json")
    assert inp.clock is not None
    with lock_dir(fs, P.join(ctx.home, ".claude-slot.lock"), inp.clock, inp.lock_wait):
        if any(blocks(s.status, force) for s in live_sessions_in(ctx, ctx.config_home(state.name)) if s.pid not in exempt):
            raise MultiAccountError(E.SESSION_LIVE, f"{state.name!r} has a live or unknown session")
        tmp = _temp(json_link)
        fs.symlink(target_json, tmp, "file")
        _rename_or_clean(ctx, tmp, json_link)
        if inp.platform == "win32":
            old = fs.readlink(link)
            fs.rmdir(link)
            try:
                fs.symlink(account, link, "dir")
            except FsError:
                fs.symlink(old, link, "dir")  # put the previous link back
                raise
        else:
            tmp = _temp(link)
            fs.symlink(account, tmp, "dir")
            _rename_or_clean(ctx, tmp, link)
    return slot_in(Context(inp))


def _rename_or_clean(ctx: Context, tmp: str, final: str) -> None:
    try:
        ctx.fs.rename(tmp, final)
    except FsError:
        _drop_link(ctx, tmp)
        raise
