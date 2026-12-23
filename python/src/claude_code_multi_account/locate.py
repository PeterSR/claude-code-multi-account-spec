"""B4: find a session in every account, with what its transcript says about owner and project."""

from __future__ import annotations

from collections.abc import Generator, Sequence
from contextlib import closing
from dataclasses import dataclass, field

from . import errors as E
from .context import Context
from .detect import detected, everywhere
from .discover import chosen
from .errors import MultiAccountError
from .fs import FILE, FsError, open_read
from .inputs import Inputs
from .ioerr import io_errors
from .jsonio import parse_json
from .loginid import is_id
from .models import SessionLocation, SessionOwner
from .place import AccountPlace, require_place
from .projects import folders_first, is_plain_dir, leads_to_dir, project_slug
from .sessionref import SESSION_ID_RE
from .sessions import read_sessions, status_of
from .timeutil import format_millis

MAX_LINE_BYTES = 65536


@dataclass
class Transcript:
    """What one scan of a transcript gives."""

    cwd: str | None = None  # the first of this project
    owner: SessionOwner | None = None  # the last one
    orgs_seen: list[str] = field(default_factory=list)
    # a line about an organization does not say which, or may not be finished. Only what compares organizations asks (B8)
    org_unknown: bool = False
    # the `sessions` of the first `derived-from` line (B8): None without such a line, `[]` when it is not a list
    derived: list[object] | None = None


def _lines(ctx: Context, path: str) -> Generator[tuple[bytes, bool], None, None]:
    """The lines of a transcript that are not too long, read in pieces, each with whether it ends in a newline: the last
    one may be half written. No more of a line that is too long is kept than one piece."""
    with closing(open_read(ctx.fs, path, nofollow=True)) as handle:
        line = bytearray()
        long = False
        while chunk := handle.read(MAX_LINE_BYTES):
            start = 0
            while (end := chunk.find(b"\n", start)) >= 0:
                if not long and len(line) + end - start <= MAX_LINE_BYTES:
                    line += chunk[start:end]
                    yield bytes(line), True
                line.clear()
                long = False
                start = end + 1
            if not long:
                line += chunk[start:]
                if len(line) > MAX_LINE_BYTES:
                    long = True
                    line.clear()
        if line:
            yield bytes(line), False


_ORG_TYPES = ("session-owner", "credential_org")


def _object(raw: bytes) -> tuple[dict[str, object] | None, bool]:
    """The object in a line, None for what is none. The second value says that the line may well be one about an
    organization that cannot be read: it is no JSON and names one, since a process that was killed can leave half a
    line and the next one goes on in it."""
    try:
        obj = parse_json(raw, parse_int=float)  # no number is read, and an integer of thousands of digits is no error
    except ValueError as e:
        marks: tuple[bytes, ...] = (b"session-owner", b"credential_org")
        if isinstance(e.__cause__, RecursionError):  # JSON that is nested deeper than Python follows, so escapes count
            marks += (b"\\u",)
        return None, any(mark in raw for mark in marks)
    return (obj if isinstance(obj, dict) else None), False


def _cwd_of(obj: dict[str, object], slug: str) -> str | None:
    """The `cwd` of a line when its project folder is `slug`."""
    c = obj.get("cwd")
    return c if isinstance(c, str) and project_slug(c) == slug else None


def transcript_cwd(ctx: Context, path: str, slug: str) -> str | None:
    """The `cwd` that `_scan` gives, reading no further than the line that has it. None when no line has it, and when
    the transcript cannot be read."""
    try:
        with closing(_lines(ctx, path)) as lines:
            for raw, ended in lines:
                # only an escape can write that key in another way
                if not ended or b'"cwd"' not in raw and b"\\u" not in raw:
                    continue
                obj = _object(raw)[0]
                if obj is not None and (cwd := _cwd_of(obj, slug)) is not None:
                    return cwd
    except FsError:
        pass
    return None


def scan_transcript(ctx: Context, path: str, slug: str) -> Transcript:
    """One pass over a transcript.

    Lines are split on `\\n`; the last segment (no trailing newline) is never a line. A line over
    65 536 bytes, not strict UTF-8 JSON, or not an object is skipped.
    """
    t = Transcript()
    with closing(_lines(ctx, path)) as lines:
        for raw, ended in lines:
            obj, unreadable = _object(raw)
            t.org_unknown = t.org_unknown or unreadable
            if obj is None:
                continue
            kind = obj.get("type")
            about_org = isinstance(kind, str) and kind in _ORG_TYPES
            if not ended:
                t.org_unknown = t.org_unknown or about_org
                continue
            if t.cwd is None:
                t.cwd = _cwd_of(obj, slug)
            if kind == "derived-from" and t.derived is None:
                sessions = obj.get("sessions")
                t.derived = sessions if isinstance(sessions, list) else []
            if not about_org:
                continue
            org = obj.get("organizationUuid")
            if isinstance(org, str) and org not in t.orgs_seen:
                t.orgs_seen.append(org)
            t.org_unknown = t.org_unknown or not is_id(org)
            if kind == "session-owner":
                acc = obj.get("accountUuid")
                t.owner = SessionOwner(acc if isinstance(acc, str) else None, org if isinstance(org, str) else None)
    return t


# (name, home, config_dir) of a directory to look for sessions in
Searched = tuple[str | None, str | None, str]


@dataclass
class Located:
    """A `SessionLocation` with its mtime in milliseconds and the rest of what its transcript says."""

    loc: SessionLocation
    ms: int
    transcript: Transcript
    records_unread: bool  # not every session record of the account could be read, so `status` may be too low


def locate_in(ctx: Context, session_id: str, only: str) -> list[Located]:
    """`locate_among` the account of one (representative) name. It finds nothing behind a link: this is for what
    moves sessions and follows their moves (B4 step 4)."""
    search: list[Searched] = [(e.name, e.home, ctx.config_home(e.name)) for e in ctx.primaries() + ctx.extras if e.name == only]
    if not search:  # it may be there
        ctx.require_listed(ctx.name_dirs())
    return locate_among(ctx, session_id, search, links=False)


def _folders_with(ctx: Context, projects: str, session_id: str) -> tuple[list[str], list[str]]:
    """The entries of a `projects` directory in which the transcript of a session can be seen, and the paths at which
    it may be but that cannot be told. One look for each folder, since there can be thousands."""

    def lost(path: str) -> bool:
        """A link that may lead to something, while a file or a link to one holds nothing."""
        return ctx.is_link(path) and ctx.presence(path) == "unreadable"

    try:
        names = ctx.fs.readdir(projects)
    except FsError as e:
        return [], [projects] if e.code not in ("ENOENT", "ENOTDIR") or lost(projects) else []
    slugs: list[str] = []
    unread: list[str] = []
    for slug in names:
        folder = ctx.P.join(projects, slug)
        try:
            ctx.fs.lstat(ctx.P.join(folder, session_id + ".jsonl"))
        except FsError as e:
            if e.code not in ("ENOENT", "ENOTDIR") or lost(folder):
                unread.append(folder)
        else:
            slugs.append(slug)
    return slugs, unread


def locate_among(
    ctx: Context, session_id: str, search: list[Searched], scan: bool = True, links: bool = True
) -> list[Located]:
    """`locate_session` on a prepared context, with all that a scan gives. With `links` it goes through a `projects`
    and project folders that are links, and gives a folder that an account has under several names once, as
    `all_sessions` does."""
    return locate_unread(ctx, session_id, search, scan, links)[0]


def locate_unread(
    ctx: Context, session_id: str, search: list[Searched], scan: bool, links: bool
) -> tuple[list[Located], list[str]]:
    """`locate_among`, and the paths that may hold the session too but cannot be looked at."""
    is_folder = leads_to_dir if links else is_plain_dir
    P, fs = ctx.P, ctx.fs
    unread: list[str] = []
    rows: list[tuple[tuple[int, bool, str, str, str], Located]] = []
    for name, home, root in search:
        projects = P.join(root, "projects")
        hits: list[tuple[str, str, int]] = []
        slugs, closed = _folders_with(ctx, projects, session_id)
        unread += closed
        if not slugs or not is_folder(ctx, projects):
            if slugs and links:
                unread.append(projects)
            continue
        seen: set[tuple[int, int]] = set()
        if links:
            slugs = folders_first(ctx, projects, slugs)
        for slug in slugs:
            folder = P.join(projects, slug)
            path = P.join(folder, session_id + ".jsonl")
            if not is_folder(ctx, folder):
                if links:  # it was there a moment ago
                    unread.append(folder)
                continue
            if links:
                try:
                    there = fs.stat(folder)
                except FsError:
                    unread.append(folder)
                    continue
                if (there.dev, there.ino) in seen:
                    continue
                seen.add((there.dev, there.ino))
            try:
                st = fs.lstat(path)
            except FsError:  # it was there a moment ago, so it may still be somewhere
                unread.append(folder)
                continue
            if st.type == FILE:
                hits.append((slug, path, round(st.mtime * 1000)))
        if not hits:
            continue
        try:
            records, closed_records = read_sessions(ctx, root)
        except FsError:
            records, records_unread = [], True
        else:
            records_unread = bool(closed_records)
        status = status_of(records, session_id)
        for slug, path, ms in hits:
            t = scan_transcript(ctx, path, slug) if scan else Transcript()
            orgs = t.orgs_seen if scan else None
            loc = SessionLocation(name, home, root, slug, path, format_millis(ms) or "", t.cwd, status, t.owner, orgs)
            rows.append(((-ms, name is None, name or "", root, slug), Located(loc, ms, t, records_unread)))
    rows.sort(key=lambda t: t[0])
    return [r[1] for r in rows], unread


def _searched_in(ctx: Context, accounts: Sequence[str | AccountPlace | None]) -> list[Searched]:
    """The accounts that references mean, then the account objects that were given, each directory once."""
    refs = [a for a in accounts if isinstance(a, str)]
    entries = chosen(ctx, refs)
    ctx.no_logins = True
    out: list[Searched] = [(a.name, a.home, a.config_dir) for a in (detected(ctx, e) for e in entries)]
    for account in accounts:
        if isinstance(account, str):
            continue
        place = require_place(account)
        key = ctx.key(place.config_dir)
        if not any(ctx.same_dir(d, place.config_dir) or ctx.key(d) == key for _, _, d in out):
            out.append((place.name, place.home, place.config_dir))
    return out


@io_errors
def locate_session(
    inp: Inputs, session_id: str, accounts: Sequence[str | AccountPlace | None] | None = None, scan: bool = True
) -> list[SessionLocation]:
    """Find `session_id` in every account in `accounts` of `detect`, or in the given `accounts`, which can be new:
    references and accounts from `detect`, `select_accounts`, `account_at` or `resolve`, mixed. Each directory is
    searched once. Without `accounts`, a directory that has to be listed to know them and cannot be is `IO_ERROR`.

    One entry per project folder that holds `<id>.jsonl` as a regular file. Links to folders are followed, as Claude
    Code does, and a transcript that is a link is skipped. A folder that two accounts share gives an entry for each,
    since each can resume the session. Newest transcript first, then account (one without a name last), then `config_dir`,
    then folder. No match is an empty list. `INVALID_SESSION_ID` for an id that fails the grammar; a transcript that
    cannot be read is `IO_ERROR`. With `scan=False` no transcript is opened, and `cwd`, `owner` and `orgs_seen` are
    None, which means that they are not known.
    """
    if not isinstance(session_id, str) or SESSION_ID_RE.fullmatch(session_id) is None:
        raise MultiAccountError(E.INVALID_SESSION_ID, f"invalid session id {session_id!r}")
    if isinstance(accounts, str):
        raise TypeError("accounts is a list of references and account objects")
    ctx = Context(inp)
    if accounts is None:
        search: list[Searched] = [(a.name, a.home, a.config_dir) for a in everywhere(ctx).accounts]
    else:
        search = _searched_in(ctx, list(accounts))
    return [x.loc for x in locate_among(ctx, session_id, search, scan)]
