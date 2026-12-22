"""A2: the account that a file belongs to."""

from __future__ import annotations

import os

from . import errors as E
from .context import Context
from .detect import account_in, detect_quick, stated
from .errors import MultiAccountError
from .inputs import Inputs
from .ioerr import io_errors
from .models import Detected, DetectedAccount
from .paths import PathOps
from .sessionref import SESSION_ID_RE


@io_errors
def account_of_file(
    inp: Inputs, path: str | os.PathLike[str], logins: bool = True, detected: Detected | None = None
) -> DetectedAccount | None:
    """The account that a transcript belongs to, or any other file in a config directory (A2), as `account_at` describes
    it, None when there is none. The file need not exist. A transcript in a directory that is not listed gives a custom
    account. A path that is not absolute is `INVALID_ENTRY`.

    The file of a session that two accounts share belongs to the one that the path leads through, else to the one this
    process runs on, else to the first of them.

    `detected` is an earlier result of `detect` in the same environment. The answer is then about that moment, and the
    accounts are not looked for again: give it when there are many paths. `login` and `overridden_by` are read now.

    Store paths below `projects_dir`, not below `~/.claude`: after a switch, an old path below `~/.claude` gives the
    account that is there now.
    """
    ctx = Context(inp)
    text = os.fspath(path)
    if not ctx.P.is_abs(text):
        raise MultiAccountError(E.INVALID_ENTRY, f"the path must be absolute, got {text!r}")
    ctx.no_logins = not logins
    found = detected if detected is not None else detect_quick(ctx)
    directory = _home_of_file(ctx, text, found)
    return None if directory is None else stated(ctx, account_in(ctx, directory, found))


def _home_of_file(ctx: Context, path: str, found: Detected) -> str | None:
    """The config directory that a file belongs to."""
    P = ctx.P
    path = P.normalize(path)
    real = ctx.key(path)
    form = _transcript_home(P, path)
    for p in (path, real):
        inside = _account_above(ctx, p, found)
        if inside is None:
            continue
        below = _transcript_home(P, p)
        if below is None or not P.below(below, inside):
            return inside
        break
    # the path as written too: a program that walks `projects_dir` can pass a link further down
    for p in (real, path):
        shared = _account_sharing(P, p, found)
        if shared is None:
            continue
        below = _transcript_home(P, p)
        if below is None or not P.below(below, P.dirname(shared.projects_dir)):
            return shared.config_dir
        break
    return form


def _account_above(ctx: Context, path: str, found: Detected) -> str | None:
    """The nearest directory at or above a path that is that of an account."""
    keys = {a.key for a in found.accounts} | {a.key for a in found.unavailable}
    at: str | None = path
    while at is not None:
        if ctx.key(at) in keys:
            return at
        at = ctx.P.parent(at)
    return None


def _account_sharing(P: PathOps, path: str, found: Detected) -> DetectedAccount | None:
    """The account whose transcripts a path is among: with the deepest projects directory, then the
    current one, then the first."""
    best: DetectedAccount | None = None
    current = found.current.key if found.current is not None else None
    for a in found.accounts:
        if not P.below(path, a.projects_dir):
            continue
        if best is None or P.below(a.projects_dir, best.projects_dir) or (a.projects_dir == best.projects_dir and a.key == current):
            best = a
    return best


def _is_slug(name: str) -> bool:
    """Whether a folder has the name that Claude Code gives to that of an absolute path."""
    return name.startswith("-") or (len(name) > 2 and name[0].isascii() and name[0].isalpha() and name[1:3] == "--")


def _transcript_home(P: PathOps, path: str) -> str | None:
    """The config directory of a path that has the form of a transcript, also of a subagent."""
    root, parts = P.split(path)
    n = len(parts)
    if root is None or n == 0 or not parts[-1].endswith(".jsonl"):
        return None
    for i in range(n - 3, -1, -1):
        if parts[i] != "projects" or not _is_slug(parts[i + 1]):
            continue
        session_id = parts[i + 2]
        if i + 3 == n:
            session_id = session_id.removesuffix(".jsonl")
        elif parts[i + 3] != "subagents":
            continue
        if SESSION_ID_RE.fullmatch(session_id):
            return root + P.sep.join(parts[:i])
    return None
