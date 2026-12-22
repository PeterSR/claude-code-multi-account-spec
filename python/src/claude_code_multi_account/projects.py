"""B4 helpers: Claude Code's project folder name for a directory, and the sessions stored in it."""

from __future__ import annotations

import re

from .context import Context
from .detect import everywhere
from .fs import DIR, FILE, FsError
from .inputs import Inputs
from .ioerr import io_errors
from .models import AccountSession, ProjectSession
from .place import AccountArg, require_place
from .timeutil import format_millis

_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", re.ASCII)
_ALNUM = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def _units(text: str) -> list[int]:
    """UTF-16 code units of `text` (astral characters are two units, lone surrogates one)."""
    raw = text.encode("utf-16-le", "surrogatepass")
    return [raw[i] | (raw[i + 1] << 8) for i in range(0, len(raw), 2)]


def project_slug(cwd: str) -> str:
    """Claude Code's folder name under `projects/` for `cwd`.

    Every UTF-16 code unit outside `[A-Za-z0-9]` becomes `-`. Beyond 200 characters the name is
    the first 200, `-`, and base 36 of abs(h) where h is a 32-bit `h * 31 + unit` hash of the
    original text. Pure: no filesystem.
    """
    units = _units(cwd)
    slug = "".join(chr(u) if u < 128 and u in _ALNUM else "-" for u in units)
    if len(slug) <= 200:
        return slug
    h = 0
    for u in units:
        h = (h * 31 + u) & 0xFFFFFFFF
    if h >= 0x80000000:
        h -= 0x100000000
    n = abs(h)
    digits = ""
    while n:
        n, r = divmod(n, 36)
        digits = _DIGITS[r] + digits
    return slug[:200] + "-" + (digits or "0")


def sessions_in(ctx: Context, config_dir: str, cwd: str) -> list[tuple[int, str]]:
    """`(mtime in ms, id)` of the transcripts of `cwd` in a config dir, newest first, then id ascending.

    No account gate. `projects` and the project folder must be plain directories, else the list is empty.
    """
    projects = ctx.P.join(config_dir, "projects")
    folder = ctx.P.join(projects, project_slug(cwd))
    found: list[tuple[int, str]] = []
    try:
        for p in (projects, folder):
            if ctx.fs.lstat(p).type != DIR:
                return []
        for entry in ctx.fs.readdir(folder):
            sid = entry[: -len(".jsonl")]
            if not entry.endswith(".jsonl") or not _ID_RE.fullmatch(sid):
                continue
            st = ctx.fs.lstat(ctx.P.join(folder, entry))
            if st.type == FILE:
                found.append((round(st.mtime * 1000), sid))
    except FsError:
        if not found:
            return []
        raise
    found.sort(key=lambda t: (-t[0], t[1]))
    return found


@io_errors
def sessions_for(inp: Inputs, name: AccountArg, cwd: str) -> list[ProjectSession]:
    """Sessions of an account (a reference or an account object) stored for the project of `cwd`, newest first (then
    id ascending)."""
    ctx = Context(inp)
    config_dir = ctx.config_home(ctx.gate(name).name) if isinstance(name, str) else require_place(name).config_dir
    return [ProjectSession(sid, format_millis(ms) or "") for ms, sid in sessions_in(ctx, config_dir, cwd)]


@io_errors
def sessions_for_all(inp: Inputs, cwd: str) -> list[AccountSession]:
    """`sessions_for` of every account in `accounts` of `detect`.

    Sorted by mtime newest first, then account (one without a name last), then `config_dir`, then id (bytewise). The
    same id in two accounts is listed twice. A directory that has to be listed to know the accounts and cannot be is
    `IO_ERROR`.
    """
    ctx = Context(inp)
    rows: list[tuple[tuple[int, bool, str, str, str], AccountSession]] = []
    for name, home, directory in everywhere(ctx):
        for ms, sid in sessions_in(ctx, directory, cwd):
            entry = AccountSession(name, home, directory, sid, format_millis(ms) or "")
            rows.append(((-ms, name is None, name or "", directory, sid), entry))
    rows.sort(key=lambda t: t[0])
    return [r[1] for r in rows]
