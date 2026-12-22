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
from .fs import Fs, FsError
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
    """What an operation is going to do: the lock it needs, None for none, and the changes, made with it held."""

    lock: str | None
    do: Callable[[], T]


def _busy(lock: str) -> MultiAccountError:
    return MultiAccountError(E.LOCK_BUSY, f"locked: {lock}", lock)


def _try_take(fs: Fs, lock: str, clock: Clock) -> bool:
    """One acquisition attempt, with stale takeover. False when held by someone else."""
    try:
        fs.mkdir(lock, 0o700)
        return True
    except FsError as e:
        if e.code != "EEXIST":
            raise
    try:
        age = clock.now().timestamp() - fs.lstat(lock).mtime
    except FsError as e:
        if e.code == "ENOENT":  # released between our two calls
            return False
        raise
    if age <= STALE_LOCK_SECONDS:
        return False
    try:
        fs.rmdir(lock)
        fs.mkdir(lock, 0o700)
    except FsError as e:
        if e.code in ("EEXIST", "ENOENT", "ENOTEMPTY"):  # lost the takeover race
            raise _busy(lock) from e
        raise
    return True


@contextmanager
def lock_dir(fs: Fs, lock: str, clock: Clock, wait: float = 0.0) -> Iterator[None]:
    """Hold `mkdir <lock>` (proper-lockfile layout). A lock older than 10 s is stale.

    While the lock is held by someone else, retry for at most `wait` seconds (counted in
    `RETRY_STEP` sleeps through the clock seam), then fail with `LOCK_BUSY`.
    """
    waited = 0.0
    while not _try_take(fs, lock, clock):
        if waited >= wait:
            raise MultiAccountError(E.LOCK_BUSY, f"locked: {lock}", lock)
        clock.sleep(RETRY_STEP)
        waited += RETRY_STEP
    try:
        yield
    finally:
        try:
            fs.rmdir(lock)
        except FsError:
            pass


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


def locked(inp: Inputs, plan: Callable[[Context], Planned[T]]) -> T:
    """Runs an operation that takes a lock (A3, "look again under the lock"). `plan` makes every check and says what
    to do. It runs before the lock is taken, and again with a new context once it is held, since whatever was seen
    before can be different by then. Only the second plan is carried out, so `plan` must not keep anything outside."""
    last: str | None = None
    for _ in range(MAX_PLANS):
        ctx = Context(inp)
        first = plan(ctx)
        last = first.lock
        if first.lock is None:
            again = plan(Context(inp))
            if again.lock is None:
                return again.do()
            continue
        with in_account_dir(ctx, ctx.P.dirname(first.lock)), lock_dir(ctx.fs, first.lock, ctx.clock, inp.lock_wait):
            again = plan(Context(inp))
            if again.lock == first.lock:
                return again.do()
    raise MultiAccountError(E.LOCK_BUSY, "what this lock is for changes all the time", last)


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
