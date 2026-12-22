"""File safety rules (A3): lock directory, one-hop symlink write, temp file plus rename."""

from __future__ import annotations

import os
import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Generic, TypeVar

from . import errors as E
from .context import Context
from .errors import MultiAccountError
from .fs import LINK_TYPES, Fs, FsError
from .inputs import Inputs
from .paths import PathOps
from .timeutil import Clock

STALE_LOCK_SECONDS = 10
RETRY_STEP = 0.05
# how often an operation starts again because it belongs under another lock by now
MAX_PLANS = 10

T = TypeVar("T")


@dataclass(frozen=True)
class Planned(Generic[T]):
    """What an operation is going to do: the lock it needs, None for none, and the changes, made with it held. `failed`
    is for a plan that fails and names its lock all the same (`adopt` and `activate`)."""

    lock: str | None
    do: Callable[[], T]
    failed: Exception | None = None


@dataclass
class Waited:
    """How long an operation has waited for held locks, all of them together, in milliseconds."""

    ms: int = 0


def _busy(lock: str) -> MultiAccountError:
    return MultiAccountError(E.LOCK_BUSY, f"locked: {lock}", lock)


def _make_lock(fs: Fs, lock: str) -> bool:
    """False when the directory of the lock is there already."""
    try:
        fs.mkdir(lock, 0o700)
    except FsError as e:
        if e.code != "EEXIST":
            raise
        return False
    return True


def _is_stale(fs: Fs, lock: str, clock: Clock) -> bool:
    try:
        return clock.now().timestamp() - fs.lstat(lock).mtime > STALE_LOCK_SECONDS
    except FsError:
        return False


def _unlock(fs: Fs, lock: str) -> None:
    try:
        fs.rmdir(lock)
    except FsError:  # it is stale after 10 s
        pass


def _try_take(fs: Fs, lock: str, clock: Clock) -> bool:
    """One acquisition attempt, with stale takeover. False when held by someone else."""
    if _make_lock(fs, lock):
        return True
    if not _is_stale(fs, lock, clock):
        return False
    # under a lock of its own, else the fresh lock of somebody who took it over since the look is removed
    takeover = lock + ".takeover"
    if not _make_lock(fs, takeover):
        if _is_stale(fs, takeover, clock):
            _unlock(fs, takeover)
        return False
    try:
        if not _is_stale(fs, lock, clock):
            return False
        try:
            fs.rmdir(lock)
        except FsError as e:
            if e.code != "ENOENT":
                raise
        return _make_lock(fs, lock)
    finally:
        _unlock(fs, takeover)


@contextmanager
def lock_dir(fs: Fs, lock: str, clock: Clock, wait: float = 0.0, waited: Waited | None = None) -> Iterator[None]:
    """Hold `mkdir <lock>` (proper-lockfile layout). A lock older than 10 s is stale.

    While the lock is held by someone else, retry, then fail with `LOCK_BUSY`. `wait` seconds is the bound (counted
    in `RETRY_STEP` sleeps through the clock seam), and `waited` what the operation has used of it on other locks.
    """
    waited = Waited() if waited is None else waited
    while not _try_take(fs, lock, clock):
        if waited.ms >= wait * 1000:
            raise _busy(lock)
        clock.sleep(RETRY_STEP)
        waited.ms += round(RETRY_STEP * 1000)
    try:
        yield
    finally:
        _unlock(fs, lock)


@contextmanager
def in_account_dir(ctx: Context, directory: str) -> Iterator[None]:
    """For a write in an account's directory. `~/.claude` is made first when it is missing and only `~/.claude.json`
    exists, and removed again when nothing was written."""
    default = ctx.entries()[0]
    made = False
    if directory == default.dir and ctx.counts(default):
        try:
            ctx.fs.lstat(directory)
        except FsError as e:
            if e.code == "ENOENT":
                try:
                    ctx.fs.mkdir(directory, 0o700)
                    made = True
                except FsError as again:
                    if again.code != "EEXIST":
                        raise
    try:
        yield
    finally:
        if made:
            try:
                ctx.fs.rmdir(directory)  # fails when it is not empty
            except FsError:
                pass


# the slot lock cannot be made, as in a container that mounts only `~/.claude`
_NOT_WRITABLE = ("EACCES", "EPERM", "EROFS")


@contextmanager
def _slot_held(ctx: Context, lock: str | None, inp: Inputs, waited: Waited) -> Iterator[None]:
    """The lock of the slot, held by a writer whose lock `lock` is in `~/.claude`. That directory can become another one
    while its path stays the same, and the lock of the slot prevents it. It is always taken first.

    Where it cannot be made because the home directory is not writable the writer goes on without it. But not for a
    path through a `~/.claude` that is a link: somebody else can be able to switch it, such as a process outside a
    sandbox."""
    link = ctx.P.join(ctx.home, ".claude")
    slot_lock = ctx.P.join(ctx.home, ".claude-slot.lock")
    directory = None if lock is None else ctx.P.dirname(lock)
    # the path is compared first, since a switch between the two looks of `same_dir` makes one path two directories
    by_path = directory is not None and ctx.fold_eq(ctx.P.normalize(directory), ctx.P.normalize(link))
    if directory is None or lock == slot_lock or not (by_path or ctx.same_dir(directory, link)):
        yield
        return
    held = _held(ctx, slot_lock, inp, waited)
    try:
        held.__enter__()
    except FsError as e:
        if e.code not in _NOT_WRITABLE:
            raise
        if by_path:
            try:
                linked = ctx.lstat_type(link) in LINK_TYPES
            except FsError:
                linked = True
            if linked:
                raise e
        yield
        return
    try:
        yield
    finally:
        held.__exit__(None, None, None)


def locked(inp: Inputs, plan: Callable[[Context], Planned[T]]) -> T:
    """Runs an operation that takes a lock (A3, "look again under the lock"). `plan` makes every check and says what
    to do. It runs before the lock is taken, and again with a new context once it is held, since whatever was seen
    before can be different by then. Only the second plan is carried out, so `plan` must not keep anything outside.

    A first plan that fails and names its lock all the same is not believed, since it can have seen the middle of
    somebody else's change. Its error counts only when the lock cannot be made at all, as in a directory that is not
    writable."""
    last: str | None = None
    waited = Waited()
    for _ in range(MAX_PLANS):
        ctx = Context(inp)
        first = plan(ctx)
        lock = last = first.lock
        if lock is None:
            again = plan(Context(inp))
            if again.lock is None:
                return again.do()
            continue
        looked = False
        try:
            with _slot_held(ctx, lock, inp, waited), in_account_dir(ctx, ctx.P.dirname(lock)):
                with _held(ctx, lock, inp, waited):
                    looked = True
                    again = plan(Context(inp))
                    if again.failed is not None:
                        raise again.failed
                    if again.lock == lock:
                        return again.do()
        except (MultiAccountError, FsError) as e:
            busy = isinstance(e, MultiAccountError) and e.code == E.LOCK_BUSY
            if first.failed is not None and not looked and not busy:
                raise first.failed from None
            raise
    raise MultiAccountError(E.LOCK_BUSY, "what this lock is for changes all the time", last)


@contextmanager
def _held(ctx: Context, lock: str | None, inp: Inputs, waited: Waited) -> Iterator[None]:
    """`lock_dir` with what an operation has left to wait, and nothing for no lock."""
    if lock is None:
        yield
        return
    with lock_dir(ctx.fs, lock, ctx.clock, inp.lock_wait, waited):
        yield


def write_file_atomic(fs: Fs, ops: PathOps, path: str, data: bytes) -> None:
    """Write `data` to `path` (following one link hop) via a 0600 temp file and rename."""
    target = path
    try:
        if fs.lstat(path).is_link:
            link = fs.readlink(path)
            target = link if ops.is_abs(link) else ops.join(ops.dirname(path), link)
    except FsError as e:
        if e.code not in ("ENOENT", "ENOTDIR"):
            raise
    tmp = f"{target}.tmp.{os.getpid()}.{secrets.token_hex(6)}"
    try:
        fs.write_new(tmp, data, 0o600)
        fs.rename(tmp, target)
    except BaseException as e:
        if not (isinstance(e, FsError) and e.code == "EEXIST"):  # then the file is not ours
            try:
                fs.unlink(tmp)
            except FsError:
                pass
        raise
