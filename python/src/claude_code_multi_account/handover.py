"""B4: copy a conversation from one account to another."""

from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass, field

from . import errors as E
from .context import Context
from .errors import MultiAccountError
from .fs import DIR, FILE, JUNCTION, FsError
from .inputs import Inputs
from .ioerr import io_errors
from .models import HandoverResult
from .sessions import not_in_use

_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", re.ASCII)


@dataclass
class _Plan:
    """What to copy: `dirs` (relative, parents first) and `files` (relative, bytes, mode)."""

    dirs: list[str] = field(default_factory=list)
    files: list[tuple[str, bytes, int]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


_KINDS = ("file-history", "session-env", "tasks")


def _abs(ctx: Context, root: str, rel: str) -> str:
    return ctx.P.join(root, *rel.split("/"))


def _transcript(slug: str, session_id: str) -> str:
    return f"projects/{slug}/{session_id}.jsonl"


@dataclass
class _Home:
    """What one config home has of a session, by `lstat`. Nothing behind a parent that is a link is a location."""

    root: str
    blocked: dict[str, bool] = field(default_factory=dict)  # parents that were looked at: True when not a plain dir
    slugs: list[str] = field(default_factory=list)
    locs: list[tuple[str, str]] = field(default_factory=list)  # (relative path, type)
    closed: list[str] = field(default_factory=list)  # project folders that cannot be looked into

    def transcripts(self, session_id: str) -> list[str]:
        """The slugs with a transcript, in order."""
        return [s for s in sorted(self.slugs) if (_transcript(s, session_id), FILE) in self.locs]

    def under(self, slug: str) -> bool:
        """Whether there is a location in that project folder."""
        return any(rel.rpartition("/")[0] == f"projects/{slug}" for rel, _ in self.locs)


def _survey_of(ctx: Context, root: str, session_id: str, slugs: list[str]) -> _Home:
    """The locations of a session in one config home, under its own project folders and the ones given. Only what is
    not there is taken for missing: everything else is an `FsError`, except in a project folder, which is then
    `closed`."""
    home = _Home(root)

    def look(rel: str) -> str | None:
        return ctx.lstat_type(_abs(ctx, root, rel))

    def plain(rel: str) -> bool:
        kind = look(rel)
        if kind is None:
            return False
        home.blocked[rel] = kind != DIR
        return kind == DIR

    if plain("projects"):
        try:
            names = ctx.fs.readdir(_abs(ctx, root, "projects"))
        except FsError as e:
            if e.code not in ("ENOENT", "ENOTDIR"):  # else it has just been removed
                raise
            names = []
        home.slugs = [n for n in sorted(names) if plain(f"projects/{n}")]
    for kind_dir in _KINDS:
        plain(kind_dir)
    if not home.blocked.get("projects"):
        for slug in sorted({*home.slugs, *slugs}):
            if home.blocked.get(f"projects/{slug}"):
                continue
            rels = [_transcript(slug, session_id), f"projects/{slug}/{session_id}"]
            try:
                found = [(rel, look(rel)) for rel in rels]
            except FsError:
                home.closed.append(slug)
                continue
            home.locs += [(rel, kind) for rel, kind in found if kind is not None]
    for kind_dir in _KINDS:
        if not home.blocked.get(kind_dir):
            rel = f"{kind_dir}/{session_id}"
            if (kind := look(rel)) is not None:
                home.locs.append((rel, kind))
    return home


@dataclass
class Survey:
    src: _Home
    dst: _Home


def survey(ctx: Context, session_id: str, src: str, dst: str) -> Survey:
    """Looks at the source and then at the destination (B4). What cannot be looked at is an `FsError` when a handover
    could then lose something or leave it out. Another closed project folder is passed over."""

    def unknown(home: _Home, slug: str) -> FsError:
        path = _abs(ctx, home.root, _transcript(slug, session_id))
        return FsError("EACCES", path, f"whether the session is in this folder cannot be looked at: {path}")

    source = _survey_of(ctx, src, session_id, [])
    if source.closed and not source.transcripts(session_id):
        raise unknown(source, source.closed[0])  # it may be there
    target = _survey_of(ctx, dst, session_id, source.slugs)
    for slug in source.closed:
        if target.under(slug):  # it would be taken away without being compared
            raise unknown(source, slug)
    for slug in target.closed:
        if source.under(slug):  # it would be written there
            raise unknown(target, slug)
    return Survey(source, target)


def _scan(ctx: Context, root: str, rel: str, plan: _Plan) -> None:
    """Plan one entry by `lstat`: directories and regular files only, nothing is followed."""
    path = _abs(ctx, root, rel)
    st = ctx.fs.lstat(path)
    if st.type == DIR:
        plan.dirs.append(rel)
        for child in ctx.fs.readdir(path):
            _scan(ctx, root, rel + "/" + child, plan)
    elif st.type == FILE:
        plan.files.append((rel, ctx.fs.read_file(path, nofollow=True), st.mode))
    else:
        plan.skipped.append(rel)


def remove_all(ctx: Context, path: str) -> None:
    """Remove a location; a link is unlinked and its target left alone."""
    kind = ctx.lstat_type(path)
    if kind == DIR:
        for child in ctx.fs.readdir(path):
            remove_all(ctx, ctx.P.join(path, child))
        ctx.fs.rmdir(path)
    elif kind == JUNCTION:
        ctx.fs.rmdir(path)
    elif kind is not None:
        ctx.fs.unlink(path)


def _can_list(ctx: Context, path: str) -> None:
    """Fails when `path`, or a directory in it, cannot be listed, so that `remove_all` would stop halfway."""
    if ctx.lstat_type(path) == DIR:
        for child in ctx.fs.readdir(path):
            _can_list(ctx, ctx.P.join(path, child))


def _mkdirs(ctx: Context, path: str, created: list[str]) -> None:
    if ctx.lstat_type(path) is not None:
        return
    parent = ctx.P.parent(path)
    if parent is not None:
        _mkdirs(ctx, parent, created)
    ctx.fs.mkdir(path, 0o700)
    created.append(path)


def _stage(
    ctx: Context, dst_root: str, top: str, plan: _Plan, staged: list[tuple[str, str]], created: list[str]
) -> None:
    """Build one location under a temporary sibling name, recorded in `staged` at once."""
    members_d = [d for d in plan.dirs if d == top or d.startswith(top + "/")]
    members_f = [f for f in plan.files if f[0] == top or f[0].startswith(top + "/")]
    if not members_d and not members_f:
        return
    final = _abs(ctx, dst_root, top)
    parent = ctx.P.dirname(final)
    try:
        _mkdirs(ctx, parent, created)
    except FsError as e:  # the folder that was to be made, not the step on the way there
        raise FsError(e.code, parent, f"cannot make {parent}: {e.code}") from e
    tmp = f"{final}.tmp.{os.getpid()}.{secrets.token_hex(6)}"
    staged.append((top, tmp))
    if members_d:
        ctx.fs.mkdir(tmp, 0o700)
        for d in members_d[1:]:
            ctx.fs.mkdir(tmp + ctx.P.sep + d[len(top) + 1:].replace("/", ctx.P.sep), 0o700)
        for rel, data, mode in members_f:
            ctx.fs.write_new(tmp + ctx.P.sep + rel[len(top) + 1:].replace("/", ctx.P.sep), data, mode)
    else:
        _, data, mode = members_f[0]
        ctx.fs.write_new(tmp, data, mode)


def fast_forward_state(ctx: Context, session_id: str, sv: Survey) -> tuple[str, str | None]:
    """What a fast-forward would do (B4, B8): `none` when the destination holds no location,
    `diverged` (with the first such destination transcript) when a destination transcript is not a
    byte prefix of its source counterpart, `prefix` when every pair is, `other` when locations exist
    but no slug has a transcript in both."""
    if not sv.dst.locs:
        return "none", None
    pairs = 0
    for slug in sv.src.transcripts(session_id):
        rel = _transcript(slug, session_id)
        if (rel, FILE) not in sv.dst.locs:
            continue
        pairs += 1
        source_bytes = ctx.fs.read_file(_abs(ctx, sv.src.root, rel), nofollow=True)
        dst_path = _abs(ctx, sv.dst.root, rel)
        if not source_bytes.startswith(ctx.fs.read_file(dst_path, nofollow=True)):
            return "diverged", dst_path
    return ("prefix" if pairs else "other"), None


@io_errors
def handover_session(
    inp: Inputs,
    session_id: str,
    from_name: str,
    to_name: str,
    overwrite: bool = False,
    force: bool = False,
    fast_forward: bool = False,
) -> HandoverResult:
    """Copy session `session_id` from one account to another (never moves).

    Errors in order: `INVALID_SESSION_ID`, the account gates, `SAME_ACCOUNT`, `IO_ERROR` when it cannot be seen what
    there is to copy or to replace, `SESSION_NOT_FOUND`, `SESSION_LIVE` (a live session in the source, or an unknown one
    unless `force`), `SESSION_EXISTS` (unless `overwrite`). Only regular files and directories are
    copied; links, FIFOs and devices are reported in `skipped`. A failure leaves the destination
    as it was.

    With `fast_forward` (and without `overwrite`) a destination that holds an older copy is replaced:
    for each source project folder whose `<id>.jsonl` is a regular file in both accounts, every
    destination transcript must be a byte prefix of the source one (equal counts), else
    `SESSION_DIVERGED` (path: the first destination transcript by folder name). With no such pair the
    plain `SESSION_EXISTS` rule applies. `overwrite` wins and nothing is compared. Right after the source
    liveness check it also raises `SESSION_LIVE` for a session with this id in the target that is live (or
    unknown without `force`), and `SESSION_EXISTS` for a target transcript under a project folder where the
    source has none.
    """
    if not _ID_RE.fullmatch(session_id):
        raise MultiAccountError(E.INVALID_SESSION_ID, f"invalid session id {session_id!r}")
    ctx = Context(inp)
    from_name, to_name = ctx.gate(from_name).name, ctx.gate(to_name).name
    if ctx.same_account(from_name, to_name):
        raise MultiAccountError(E.SAME_ACCOUNT, f"{from_name!r} and {to_name!r} are the same account")
    sv = survey(ctx, session_id, ctx.config_home(from_name), ctx.config_home(to_name))
    src, dst = sv.src.root, sv.dst.root
    if not any(kind in (FILE, DIR) for _, kind in sv.src.locs):
        raise MultiAccountError(E.SESSION_NOT_FOUND, f"no session {session_id!r} in {from_name!r}")
    not_in_use(ctx, src, force, session_id)
    if fast_forward and not overwrite:
        # the target's copy is about to be replaced: refuse while it is in use, and refuse a transcript
        # under a slug where the source has none (it would be deleted without being compared)
        not_in_use(ctx, dst, force, session_id)
        for slug in sv.dst.transcripts(session_id):
            if slug not in sv.src.transcripts(session_id):
                rel = _transcript(slug, session_id)
                raise MultiAccountError(E.SESSION_EXISTS, f"{to_name!r} holds {rel!r} and {from_name!r} has no such transcript")
    for rel, _ in sv.src.locs:
        parts = rel.split("/")
        needed = ["projects", f"projects/{parts[1]}"] if parts[0] == "projects" else [parts[0]]
        for parent in needed:
            if sv.dst.blocked.get(parent):
                path = _abs(ctx, dst, parent)
                raise MultiAccountError(E.DESTINATION_BLOCKED, f"{path} is not a plain directory", path)
    existing = [rel for rel, _ in sv.dst.locs]
    if existing and not overwrite and fast_forward:
        holds, diverged = fast_forward_state(ctx, session_id, sv)
        if holds == "diverged":
            raise MultiAccountError(E.SESSION_DIVERGED, f"{diverged} is not a prefix of the source transcript", diverged)
        overwrite = holds == "prefix"
    if existing and not overwrite:
        raise MultiAccountError(E.SESSION_EXISTS, f"{to_name!r} already has {session_id!r}")
    for rel in existing:  # each is taken away or replaced: all of it or nothing
        _can_list(ctx, _abs(ctx, dst, rel))

    plan = _Plan()
    plan.skipped.extend(rel for rel, is_blocked in sv.src.blocked.items() if is_blocked)
    plan.skipped.extend(f"projects/{slug}" for slug in sv.src.closed)
    staged: list[tuple[str, str]] = []
    created: list[str] = []

    def clean_up() -> None:
        for _, tmp in staged:
            try:
                remove_all(ctx, tmp)
            except FsError:  # the failure that is being reported comes first
                pass
        for path in reversed(created):  # only the parents this call made, and only if empty
            try:
                ctx.fs.rmdir(path)
            except FsError:
                pass

    try:
        for rel, kind in sv.src.locs:
            if kind not in (FILE, DIR):
                plan.skipped.append(rel)
                continue
            _scan(ctx, src, rel, plan)
            _stage(ctx, dst, rel, plan, staged, created)
        for rel, tmp in staged:
            final = _abs(ctx, dst, rel)
            remove_all(ctx, final)
            ctx.fs.rename(tmp, final)
    except FsError:
        clean_up()
        raise
    # with overwrite every existing destination location goes, also those that got no replacement
    if overwrite:
        replaced = {rel for rel, _ in staged}
        for rel in existing:
            if rel not in replaced:
                remove_all(ctx, _abs(ctx, dst, rel))
    return HandoverResult(sorted(f[0] for f in plan.files), sorted(plan.skipped))
