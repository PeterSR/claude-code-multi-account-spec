"""Directories below the per-user state directory (B1)."""

from __future__ import annotations

from .context import Context
from .fs import FsError


def mkdir_state(ctx: Context, path: str, state: str, directory: str) -> None:
    """Create `path` with mode 0700, and missing parents that are inside home (or the state
    directory and `directory` themselves). Any other missing parent makes `mkdir` fail."""
    try:
        ctx.fs.lstat(path)
        return
    except FsError:
        pass
    parent = ctx.P.parent(path)
    if parent is not None and (parent in (state, directory) or _inside_home(ctx, parent)):
        mkdir_state(ctx, parent, state, directory)
    try:
        ctx.fs.mkdir(path, 0o700)
    except FsError as e:
        if e.code != "EEXIST":
            raise


def _inside_home(ctx: Context, path: str) -> bool:
    home = ctx.P.join(ctx.home)
    return path.startswith(home.rstrip(ctx.P.sep) + ctx.P.sep)
