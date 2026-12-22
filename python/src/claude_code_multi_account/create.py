"""A2: create a managed home with its first alias."""

from __future__ import annotations

import json

from . import errors as E
from .aliases import check_new_name, new_home_dir, taken, write_alias
from .atomic import lock_dir, write_file_atomic
from .context import SPEC_FILE, Context
from .errors import MultiAccountError
from .fs import FsError
from .handover import remove_all
from .inputs import Inputs
from .ioerr import io_errors
from .models import Created
from .timeutil import format_time


@io_errors
def create(inp: Inputs, name: str) -> Created:
    """Make a managed home (mode 0700) with a minimal `.claude-code-multi-account.json`, and `name` as its first
    alias: a file on macOS, a link elsewhere.

    Fails with `INVALID_NAME`, `RESERVED_NAME` or `ACCOUNT_EXISTS`. Needs `inp.clock`.
    """
    ctx = Context(inp)
    now = ctx.now()
    check_new_name(ctx, name)
    if (path := taken(ctx, name)) is not None:
        raise MultiAccountError(E.ACCOUNT_EXISTS, f"{path} exists", path)
    home_id, home = new_home_dir(ctx)
    ctx.fs.mkdir(home, 0o700)
    target = ctx.P.join(home, SPEC_FILE)
    try:
        with lock_dir(ctx.fs, target + ".lock", ctx.clock, inp.lock_wait):
            write_file_atomic(ctx.fs, ctx.P, target, json.dumps({"version": 1, "createdAt": format_time(now)}, indent=2).encode("utf-8"))
        write_alias(ctx, home_id, home, name)
    except (FsError, MultiAccountError):
        try:
            remove_all(ctx, home)  # made above, and nothing leads to it
        except FsError:  # the failure that is being reported comes first
            pass
        raise
    return Created(name, home_id, home)
