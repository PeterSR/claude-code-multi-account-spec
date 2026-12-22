"""B4 helpers: Claude Code's project folder name for a directory, and the sessions stored in the folders."""

from __future__ import annotations

import re

from . import errors as E
from .context import Context
from .detect import detect_quick, everywhere
from .errors import MultiAccountError
from .fs import DIR, FILE, FsError
from .inputs import Inputs
from .ioerr import io_errors
from .models import AccountSession, AllSessions, Detected, DetectedAccount, ProjectSession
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


_MISSING = ("ENOENT", "ENOTDIR")


def leads_to_dir(ctx: Context, path: str) -> bool:
    """Whether a path is a directory or a link to one. Claude Code follows links to its project folders."""
    try:
        return ctx.fs.stat(path).type == DIR
    except FsError:
        return False


def is_plain_dir(ctx: Context, path: str) -> bool:
    """Whether a path itself is a directory and no link to one, for what moves sessions."""
    try:
        return ctx.fs.lstat(path).type == DIR
    except FsError:
        return False


def transcripts_in(ctx: Context, folder: str) -> tuple[list[tuple[int, str]], list[str]]:
    """`(mtime in ms, id)` of the transcripts in a project folder, newest first, then id ascending; links are not
    listed. And what may hold more: the folder when it cannot be listed, and files that cannot be looked at."""
    found: list[tuple[int, str]] = []
    unread: list[str] = []
    try:
        names = ctx.fs.readdir(folder)
    except FsError as e:
        return found, [] if e.code in _MISSING else [folder]
    prefix = folder + ctx.P.sep  # joining each with `P.join` costs too much for a great many
    for entry in names:
        sid = entry[: -len(".jsonl")]
        if not entry.endswith(".jsonl") or not _ID_RE.fullmatch(sid):
            continue
        try:
            st = ctx.fs.lstat(prefix + entry)
        except FsError as e:
            if e.code != "ENOENT":
                unread.append(prefix + entry)
            continue
        if st.type == FILE:
            found.append((round(st.mtime * 1000), sid))
    found.sort(key=lambda t: (-t[0], t[1]))
    return found, unread


def _slug_of(ctx: Context, cwd: str) -> str:
    """The name of the project folder for a working directory, which is that of its real path."""
    if not ctx.P.is_abs(cwd):
        raise MultiAccountError(E.INVALID_ENTRY, f"the working directory must be an absolute path, got {cwd!r}", cwd or None)
    return project_slug(ctx.key(cwd))


@io_errors
def sessions_for(inp: Inputs, name: AccountArg, cwd: str) -> list[ProjectSession]:
    """Sessions of an account (a reference or an account object) stored for the project of `cwd`, newest first (then
    id ascending). Links to the folder are followed, as Claude Code does, and so are those on the way to `cwd`.
    A `cwd` that is not absolute is `INVALID_ENTRY`."""
    ctx = Context(inp)
    slug = _slug_of(ctx, cwd)
    config_dir = ctx.config_home(ctx.gate(name).name) if isinstance(name, str) else require_place(name).config_dir
    found, _ = transcripts_in(ctx, ctx.P.join(config_dir, "projects", slug))
    return [ProjectSession(sid, format_millis(ms) or "") for ms, sid in found]


def folders_first(ctx: Context, projects: str, slugs: list[str]) -> list[str]:
    """The entries of a `projects` directory sorted: a folder goes by its own name before that of a link to it."""
    return sorted(sorted(slugs), key=lambda s: not is_plain_dir(ctx, ctx.P.join(projects, s)))


class _Lister:
    """Collects the sessions of project folders, each folder once."""

    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx
        self.seen: set[tuple[int, int]] = set()
        self.rows: list[tuple[tuple[int, bool, str, str, str, str], AccountSession]] = []
        self.unread: list[str] = []

    def first(self, directory: str) -> bool:
        """True for a directory that has not been seen under any path. What cannot be looked at is unread."""
        try:
            st = self.ctx.fs.stat(directory)
        except FsError:
            try:
                self.ctx.fs.lstat(directory)
            except FsError as e:
                if e.code in _MISSING:
                    return False
            self.unread.append(directory)  # it is there, or that cannot be told
            return False
        if st.type != DIR or (st.dev, st.ino) in self.seen:
            return False
        self.seen.add((st.dev, st.ino))
        return True

    def add(self, account: DetectedAccount, slug: str) -> None:
        P = self.ctx.P
        folder = P.join(account.config_dir, "projects", slug)
        if not self.first(folder):
            return
        found, unread = transcripts_in(self.ctx, folder)
        self.unread += unread
        name, directory = account.name, account.config_dir
        for ms, sid in found:
            entry = AccountSession(name, account.home, directory, sid, format_millis(ms) or "", slug, folder + P.sep + sid + ".jsonl")
            self.rows.append(((-ms, name is None, name or "", directory, slug, sid), entry))

    def sorted(self) -> list[AccountSession]:
        self.rows.sort(key=lambda t: t[0])
        return [r[1] for r in self.rows]


def _current_first(found: Detected) -> list[DetectedAccount]:
    """The accounts to list sessions of. A folder that several share is listed for the current one."""
    current = found.current.key if found.current is not None else None
    return sorted(found.accounts, key=lambda a: a.key != current)


@io_errors
def sessions_for_all(inp: Inputs, cwd: str) -> list[AccountSession]:
    """`sessions_for` of every account in `accounts` of `detect`.

    Sorted by mtime newest first, then account (one without a name last), then `config_dir`, then id (bytewise). The
    same id in two accounts is listed twice, and a folder that accounts share by a link once, for the account this
    process runs on or else the first. A directory that has to be listed to know the accounts and cannot be is
    `IO_ERROR`.
    """
    ctx = Context(inp)
    slug = _slug_of(ctx, cwd)
    lister = _Lister(ctx)
    for account in _current_first(everywhere(ctx)):
        lister.add(account, slug)
    return lister.sorted()


@io_errors
def all_sessions(inp: Inputs) -> AllSessions:
    """The sessions of every project in every account in `accounts` of `detect`, in the order of `sessions_for_all`
    and then by project folder (B4).

    No transcript is opened, and those of subagents are not listed. A session that was copied to another account is
    listed for both. What cannot be read is in `unread` and is no error, and a machine where Claude Code has not been
    used gives two empty lists.
    """
    ctx = Context(inp)
    found = detect_quick(ctx)
    lister = _Lister(ctx)
    # counted apart: a `projects` that some account reaches as a folder of its own is still to be gone through
    roots = _Lister(ctx)
    lister.unread += [w.path for w in found.warnings if w.code in (E.LISTING_FAILED, E.CONFIG_DIR_MISSING) and w.path]
    lister.unread += [a.config_dir for a in found.unavailable]
    for account in _current_first(found):
        projects = ctx.P.join(account.config_dir, "projects")
        if not roots.first(projects):
            continue
        try:
            slugs = ctx.fs.readdir(projects)
        except FsError as e:
            if e.code not in _MISSING:
                lister.unread.append(projects)
            continue
        for slug in folders_first(ctx, projects, slugs):
            lister.add(account, slug)
    return AllSessions(lister.sorted(), sorted(set(lister.unread + roots.unread)))
