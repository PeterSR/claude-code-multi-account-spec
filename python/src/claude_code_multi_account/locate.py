"""B4: find a session in every account, with what its transcript says about owner and project."""

from __future__ import annotations

from . import errors as E
from .context import Context
from .errors import MultiAccountError
from .fs import DIR, FILE, FsError
from .inputs import Inputs
from .ioerr import io_errors
from .jsonio import parse_json
from .models import SessionLocation, SessionOwner
from .projects import project_slug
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


def locate_in(ctx: Context, session_id: str, only: str | None = None) -> list[tuple[SessionLocation, list[object] | None]]:
    """`locate_session` on a prepared context, with the first `derived-from` sessions of each
    transcript (B8). `only` restricts the search to the account of that (representative) name."""
    P, fs = ctx.P, ctx.fs
    rows: list[tuple[int, str, str, tuple[SessionLocation, list[object] | None]]] = []
    searched = ctx.primaries() + (ctx.extras if only is not None else [])
    for acct in searched:
        name = acct.name
        if only is not None and name != only:
            continue
        root = ctx.config_home(name)
        projects = P.join(root, "projects")
        hits: list[tuple[str, str, int]] = []
        try:
            if fs.lstat(projects).type != DIR:
                continue
            slugs = fs.readdir(projects)
        except FsError:
            continue
        for slug in slugs:
            folder = P.join(projects, slug)
            path = P.join(folder, session_id + ".jsonl")
            try:
                if fs.lstat(folder).type != DIR:
                    continue
                st = fs.lstat(path)
            except FsError:
                continue
            if st.type == FILE:
                hits.append((slug, path, round(st.mtime * 1000)))
        if not hits:
            continue
        states = {s.status for s in live_sessions_in(ctx, name) if s.session_id == session_id}
        status = next((x for x in ("live", "unknown", "dead") if x in states), "none")
        for slug, path, ms in hits:
            cwd, owner, orgs, derived = _scan(ctx, path, slug)
            loc = SessionLocation(name, acct.home, slug, path, format_millis(ms) or "", cwd, status, owner, orgs)
            rows.append((ms, name, slug, (loc, derived)))
    rows.sort(key=lambda t: (-t[0], t[1], t[2]))
    return [r[3] for r in rows]


@io_errors
def locate_session(inp: Inputs, session_id: str) -> list[SessionLocation]:
    """Find `session_id` in every `ok` account (one per alias group, named after its representative).

    One entry per project folder that holds `<id>.jsonl` as a regular file. Folders and transcripts
    that are links are skipped. Newest transcript first, then account, then folder. No match is an
    empty list. `INVALID_SESSION_ID` for an id that fails the grammar; a transcript that cannot be
    read is `IO_ERROR`.
    """
    if not isinstance(session_id, str) or SESSION_ID_RE.fullmatch(session_id) is None:
        raise MultiAccountError(E.INVALID_SESSION_ID, f"invalid session id {session_id!r}")
    return [loc for loc, _ in locate_in(Context(inp), session_id)]
