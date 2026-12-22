"""B4: find a session in every account, with what its transcript says about owner and project."""

from __future__ import annotations

from collections.abc import Sequence

from . import errors as E
from .context import Context
from .detect import detected, everywhere
from .discover import chosen
from .errors import MultiAccountError
from .fs import FILE, FsError
from .inputs import Inputs
from .ioerr import io_errors
from .jsonio import parse_json
from .models import SessionLocation, SessionOwner
from .place import AccountPlace, require_place
from .projects import folders_first, is_plain_dir, leads_to_dir, project_slug
from .sessionref import SESSION_ID_RE
from .sessions import live_sessions_in
from .timeutil import format_millis

MAX_LINE_BYTES = 65536


def _scan(ctx: Context, path: str, slug: str) -> tuple[str | None, SessionOwner | None, list[str], list[object] | None]:
    """One pass over a transcript: the `cwd` of this project, the last owner, the organizations seen,
    and the `sessions` of the first `derived-from` line (`None` without such a line, `[]` when its
    `sessions` is not a list; B8).

    Lines are split on `\\n`; the last segment (no trailing newline) is never a line. A line over
    65 536 bytes, not strict UTF-8 JSON, or not an object is skipped.
    """
    data = ctx.fs.read_file(path, nofollow=True)
    cwd: str | None = None
    owner: SessionOwner | None = None
    orgs: list[str] = []
    derived: list[object] | None = None
    for raw in data.split(b"\n")[:-1]:
        if len(raw) > MAX_LINE_BYTES:
            continue
        try:
            obj = parse_json(raw)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        c = obj.get("cwd")
        if cwd is None and isinstance(c, str) and project_slug(c) == slug:
            cwd = c
        kind = obj.get("type")
        if kind == "derived-from" and derived is None:
            sessions = obj.get("sessions")
            derived = sessions if isinstance(sessions, list) else []
        if kind not in ("session-owner", "credential_org") or not isinstance(kind, str):
            continue
        org = obj.get("organizationUuid")
        if isinstance(org, str) and org not in orgs:
            orgs.append(org)
        if kind == "session-owner":
            acc = obj.get("accountUuid")
            owner = SessionOwner(acc if isinstance(acc, str) else None, org if isinstance(org, str) else None)
    return cwd, owner, orgs, derived


# (name, home, config_dir) of a directory to look for sessions in
Searched = tuple[str | None, str | None, str]


def locate_in(ctx: Context, session_id: str, only: str) -> list[tuple[SessionLocation, list[object] | None]]:
    """`locate_among` the account of one (representative) name. It finds nothing behind a link: this is for what
    moves sessions and follows their moves (B4 step 4)."""
    search: list[Searched] = [(e.name, e.home, ctx.config_home(e.name)) for e in ctx.primaries() + ctx.extras if e.name == only]
    if not search:  # it may be there
        ctx.require_listed(ctx.name_dirs())
    return locate_among(ctx, session_id, search, links=False)


def locate_among(
    ctx: Context, session_id: str, search: list[Searched], scan: bool = True, links: bool = True
) -> list[tuple[SessionLocation, list[object] | None]]:
    """`locate_session` on a prepared context, with the first `derived-from` sessions of each transcript (B8). With
    `links` it goes through a `projects` and project folders that are links, and gives a folder that an account has
    under several names once, as `all_sessions` does."""
    is_folder = leads_to_dir if links else is_plain_dir
    P, fs = ctx.P, ctx.fs
    rows: list[tuple[tuple[int, bool, str, str, str], tuple[SessionLocation, list[object] | None]]] = []
    for name, home, root in search:
        projects = P.join(root, "projects")
        hits: list[tuple[str, str, int]] = []
        if not is_folder(ctx, projects):
            continue
        try:
            slugs = fs.readdir(projects)
        except FsError:
            continue
        seen: set[tuple[int, int]] = set()
        if links:
            slugs = folders_first(ctx, projects, slugs)
        for slug in slugs:
            folder = P.join(projects, slug)
            path = P.join(folder, session_id + ".jsonl")
            if not is_folder(ctx, folder):
                continue
            if links:
                try:
                    there = fs.stat(folder)
                except FsError:
                    continue
                if (there.dev, there.ino) in seen:
                    continue
                seen.add((there.dev, there.ino))
            try:
                st = fs.lstat(path)
            except FsError:
                continue
            if st.type == FILE:
                hits.append((slug, path, round(st.mtime * 1000)))
        if not hits:
            continue
        states = {s.status for s in live_sessions_in(ctx, root) if s.session_id == session_id}
        status = next((x for x in ("live", "unknown", "dead") if x in states), "none")
        for slug, path, ms in hits:
            cwd, owner, orgs, derived = _scan(ctx, path, slug) if scan else (None, None, None, None)
            loc = SessionLocation(name, home, root, slug, path, format_millis(ms) or "", cwd, status, owner, orgs)
            rows.append(((-ms, name is None, name or "", root, slug), (loc, derived)))
    rows.sort(key=lambda t: t[0])
    return [r[1] for r in rows]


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
    return [loc for loc, _ in locate_among(ctx, session_id, search, scan)]
