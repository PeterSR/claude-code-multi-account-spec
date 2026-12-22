"""B4: copy a conversation from one account to another."""

from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass, field

from . import errors as E
from .context import Context
from .errors import MultiAccountError
from .fs import DIR, FILE, JUNCTION, LINK_TYPES, FsError, ReadHandle, Stat, open_read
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
    entries: dict[str, Stat] = field(default_factory=dict)  # what is in `projects`

    def transcripts(self, session_id: str) -> list[str]:
        """The slugs with a transcript, in order."""
        return [s for s in sorted(self.slugs) if (_transcript(s, session_id), FILE) in self.locs]

    def under(self, slug: str) -> bool:
        """Whether there is a location in that project folder."""
        return any(rel.rpartition("/")[0] == f"projects/{slug}" for rel, _ in self.locs)


def _look_at(ctx: Context, path: str) -> Stat | None:
    """`lstat` of `path`, None when there is nothing. That it cannot be told is an `FsError`."""
    try:
        return ctx.fs.lstat(path)
    except FsError as e:
        if e.code in ("ENOENT", "ENOTDIR"):
            return None
        raise


def _plain(ctx: Context, home: _Home, rel: str) -> bool:
    """Look at a parent of locations: recorded in `blocked` when it is there, True when it is a plain directory."""
    st = _look_at(ctx, _abs(ctx, home.root, rel))
    if st is None:
        return False
    home.blocked[rel] = st.type != DIR
    parent, _, name = rel.rpartition("/")
    if parent == "projects":
        home.entries[name] = st
    return st.type == DIR


def _layout_of(ctx: Context, root: str) -> _Home:
    """The parents that the locations of a session are under, in one config home. Only what is not there is taken for
    missing: everything else is an `FsError`."""
    home = _Home(root)
    if _plain(ctx, home, "projects"):
        try:
            names = ctx.fs.readdir(_abs(ctx, root, "projects"))
        except FsError as e:
            if e.code not in ("ENOENT", "ENOTDIR"):  # else it has just been removed
                raise
            names = []
        home.slugs = [n for n in sorted(names) if _plain(ctx, home, f"projects/{n}")]
    for kind_dir in _KINDS:
        _plain(ctx, home, kind_dir)
    return home


def _find_locations(ctx: Context, home: _Home, session_id: str) -> None:
    """Fill in the locations of a session, by `lstat`. A project folder that cannot be looked into is `closed`."""

    def look(rel: str) -> str | None:
        return ctx.lstat_type(_abs(ctx, home.root, rel))

    for slug in sorted(home.slugs):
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


def _spell_as(ctx: Context, dst: _Home, src: _Home) -> dict[str, str]:
    """Give the project folders of the destination the names that the source has for them: where the file system
    ignores case `-Dev` and `-dev` are one folder, and what is replaced under one name must not be taken away under
    the other. The result is the name in `dst` of each folder of the source that matters and is there."""
    names: dict[str, str] = {}
    if dst.blocked.get("projects", True):  # not there, or not a directory
        return names
    taken: dict[str, str] = {}  # the listed name that has got another one
    for slug in [s for s in sorted(src.slugs) if src.under(s)] + src.closed:
        if slug in dst.entries:
            names[slug] = taken.get(slug, slug)
            continue
        st = _look_at(ctx, _abs(ctx, dst.root, f"projects/{slug}"))
        if st is None:
            continue
        names[slug] = slug
        for listed, other in sorted(dst.entries.items()):
            if (other.dev, other.ino) != (st.dev, st.ino):
                continue
            if listed in taken:
                names[slug] = taken[listed]
                break
            if names.get(listed) == listed:  # an earlier one has this very name
                names[slug] = listed
                break
            taken[listed] = slug
            if listed in dst.slugs:
                dst.slugs.remove(listed)
        if names[slug] == slug:
            dst.blocked[f"projects/{slug}"] = st.type != DIR
            if st.type == DIR:
                dst.slugs.append(slug)
    return names


@dataclass
class Survey:
    src: _Home
    dst: _Home


def _blocked_parent(path: str) -> MultiAccountError:
    return MultiAccountError(E.DESTINATION_BLOCKED, f"{path} is not a plain directory", path)


def _one_folder(path: str, other: str) -> MultiAccountError:
    return MultiAccountError(
        E.DESTINATION_BLOCKED, f"{path} is the same folder as {other!r} there, and the source has the session in both: one of the two in the "
        "source has to be renamed or removed first",
        path,
    )


def survey(ctx: Context, session_id: str, src: str, dst: str) -> Survey:
    """Looks at the source and then at the destination (B4). What cannot be looked at is an `FsError` when a handover
    could then lose something or leave it out. Another closed project folder is passed over. Two folders of the
    source that are one in the destination are `DESTINATION_BLOCKED`."""

    def unknown(home: _Home, slug: str) -> FsError:
        path = _abs(ctx, home.root, _transcript(slug, session_id))
        return FsError("EACCES", path, f"whether the session is in this folder cannot be looked at: {path}")

    source = _layout_of(ctx, src)
    _find_locations(ctx, source, session_id)
    if source.closed and not source.transcripts(session_id):
        raise unknown(source, source.closed[0])  # it may be there
    target = _layout_of(ctx, dst)
    names = _spell_as(ctx, target, source)
    _find_locations(ctx, target, session_id)
    for slug in source.closed:
        if slug in names and target.under(names[slug]):  # it would be taken away without being compared
            raise unknown(source, slug)
    for slug in target.closed:
        if source.under(slug):  # it would be written there
            raise unknown(target, slug)
    for slug in sorted(source.slugs):
        name = names.get(slug, slug)
        if name != slug and source.under(slug):
            raise _one_folder(_abs(ctx, dst, f"projects/{slug}"), name)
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
    """Fails when `path`, or a directory in it, cannot be listed, so that it could not be removed."""
    if ctx.lstat_type(path) == DIR:
        for child in ctx.fs.readdir(path):
            _can_list(ctx, ctx.P.join(path, child))


def _suffix(ctx: Context) -> str:
    made = ctx.inp.temp_suffix
    return made() if made is not None else f"{os.getpid()}.{secrets.token_hex(6)}"


def _is_transcript(rel: str) -> bool:
    return rel.startswith("projects/") and rel.endswith(".jsonl")


def _still_a_prefix(ctx: Context, location: str, old: str, copy: str) -> None:
    """Refuses to replace a transcript of the destination that has got lines since it was compared."""
    try:
        holds = _is_prefix_file(ctx, old, copy)
    except FsError as e:
        raise FsError(e.code, location) from e
    if not holds:
        raise MultiAccountError(E.SESSION_DIVERGED, f"{location} has changed while the session was copied", location)


def _swap(
    ctx: Context, dst_root: str, existing: list[str], staged: list[tuple[str, str]], compare: frozenset[str]
) -> list[tuple[str, str | None]]:
    """Move the old locations aside, then the copies in (B4, "The swap"). Transcripts step aside last and come in
    first, so that whenever this process stops, the destination has a transcript that a fast-forward can go on from,
    or nothing of the session. Each old transcript that is named in `compare` must still be a prefix of its copy when it
    has stepped aside. A failure puts everything back, but never over something that is there by now. The result is where
    the old ones are, each with its location when it is to be compared once more before it is removed."""
    steps: list[tuple[str, str]] = []  # (from, to) of each rename that was made
    aside: list[tuple[str, str]] = []  # (location, where the old one is)
    pairs: list[tuple[str, str]] = []  # (location, where it is now) of the old ones to compare
    try:
        for rel in sorted(existing, key=_is_transcript):
            path = _abs(ctx, dst_root, rel)
            old = f"{path}.old.{_suffix(ctx)}"
            try:
                ctx.fs.rename(path, old)  # a link itself, never what it leads to
            except FsError as e:
                raise FsError(e.code, path) from e
            steps.append((path, old))
            aside.append((rel, old))
            if rel in compare:
                pairs.append((rel, old))
        copies = dict(staged)
        for rel, old in pairs:
            if rel in copies:
                _still_a_prefix(ctx, _abs(ctx, dst_root, rel), old, copies[rel])
        for rel, tmp in sorted(staged, key=lambda s: not _is_transcript(s[0])):
            final = _abs(ctx, dst_root, rel)
            if _look_at(ctx, final) is not None:
                raise MultiAccountError(E.SESSION_EXISTS, f"{final} was made while the session was copied")
            try:
                ctx.fs.rename(tmp, final)
            except FsError as e:
                raise FsError(e.code, final) from e
            steps.append((tmp, final))
    except BaseException as cause:
        kept: list[str] = []
        for source, target in reversed(steps):
            try:
                if _look_at(ctx, source) is not None:
                    raise FsError("EEXIST", source)
                ctx.fs.rename(target, source)
            except FsError:
                if target.startswith(source + ".old."):
                    kept.append(target)
        if kept:
            raise MultiAccountError(
                E.IO_ERROR, f"the old copy could not be put back and is in {', '.join(kept)}: {cause}", kept[0]
            ) from cause
        raise
    compared = {old for rel, old in pairs if rel in copies}
    return [(old, _abs(ctx, dst_root, rel) if old in compared else None) for rel, old in aside]


def _mkdirs(ctx: Context, path: str, created: list[str]) -> None:
    if ctx.lstat_type(path) is not None:
        return
    parent = ctx.P.parent(path)
    if parent is not None:
        _mkdirs(ctx, parent, created)
    try:
        ctx.fs.mkdir(path, 0o700)
    except FsError as e:
        if e.code == "EEXIST":  # somebody else has made it
            return
        raise
    created.append(path)


def _stage(
    ctx: Context,
    dst_root: str,
    top: str,
    plan: _Plan,
    staged: list[tuple[str, str]],
    created: list[str],
    folders: dict[str, Stat],
) -> None:
    """Build one location under a temporary sibling name, recorded in `staged` at once."""
    members_d = [d for d in plan.dirs if d == top or d.startswith(top + "/")]
    members_f = [f for f in plan.files if f[0] == top or f[0].startswith(top + "/")]
    if not members_d and not members_f:
        return
    final = _abs(ctx, dst_root, top)
    for rel in _parents_of(top):
        parent = _abs(ctx, dst_root, rel)
        try:
            _mkdirs(ctx, parent, created)
            st = ctx.fs.lstat(parent)  # it can be another one than was looked at before
        except FsError as e:  # the folder that was to be made, not the step on the way there
            raise FsError(e.code, parent, f"cannot make {parent}: {e.code}") from e
        if st.type != DIR:
            raise _blocked_parent(parent)
        group, _, slug = rel.partition("/")
        if group == "projects" and slug:  # two folders that were not there before can turn out to be one, now that one is made
            for other, seen in folders.items():
                if other != slug and (seen.dev, seen.ino) == (st.dev, st.ino):
                    raise _one_folder(parent, other)
            folders[slug] = st
    tmp = f"{final}.tmp.{_suffix(ctx)}"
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


_COMPARE_SIZE = 64 << 10


def _read_full(handle: ReadHandle, size: int) -> bytes:
    """`size` bytes, or what is left when the file ends first."""
    out = bytearray()
    while len(out) < size:
        piece = handle.read(size - len(out))
        if not piece:
            break
        out += piece
    return bytes(out)


def _is_prefix(old: ReadHandle, new: ReadHandle) -> bool:
    """Whether the content of one file starts that of the other. Both are read in pieces, since transcripts can be
    large."""
    while True:
        piece = _read_full(old, _COMPARE_SIZE)
        if _read_full(new, len(piece)) != piece:
            return False
        if len(piece) < _COMPARE_SIZE:  # the old one ends here
            return True


def _is_prefix_file(ctx: Context, old: str, new: str) -> bool:
    copy = open_read(ctx.fs, new, nofollow=True)
    try:
        before = open_read(ctx.fs, old, nofollow=True)
        try:
            return _is_prefix(before, copy)
        finally:
            before.close()
    finally:
        copy.close()


def fast_forward_state(ctx: Context, session_id: str, sv: Survey) -> tuple[str, str | None]:
    """What a fast-forward would do (B4, B8): `none` when the destination holds no location,
    `diverged` (with the first such destination transcript) when a destination transcript is not a
    byte prefix of its source counterpart, `prefix` when every pair is, `other` when locations exist
    but no slug has a transcript in both."""
    if not sv.dst.locs:
        return "none", None
    if unpaired(sv, session_id) is not None:
        return "other", None
    pairs = 0
    for slug in sv.src.transcripts(session_id):
        rel = _transcript(slug, session_id)
        if (rel, FILE) not in sv.dst.locs:
            continue
        pairs += 1
        dst_path = _abs(ctx, sv.dst.root, rel)
        if not _is_prefix_file(ctx, dst_path, _abs(ctx, sv.src.root, rel)):
            return "diverged", dst_path
    return ("prefix" if pairs else "other"), None


def _parents_of(rel: str) -> list[str]:
    """The directories in the config home that a location is in, outermost first."""
    parent = rel.rpartition("/")[0]
    return ["projects", parent] if rel.startswith("projects/") else [parent]


def _same_file(ctx: Context, a: str, b: str, rel: str) -> bool:
    """Whether the config homes have one and the same file at `rel`, whichever links lead to it."""
    try:
        x, y = ctx.fs.stat(_abs(ctx, a, rel)), ctx.fs.stat(_abs(ctx, b, rel))
    except FsError:
        return False
    return (x.dev, x.ino) == (y.dev, y.ino)


def _already_has(path: str, to: str, session_id: str) -> str:
    return f"{path} is a link, and {to!r} already has session {session_id!r}: both accounts use the same folder, so there is nothing to move"


def looks_at(ctx: Context, paths: list[str]) -> list[Stat]:
    """What is at each path, without those that are gone."""
    out: list[Stat] = []
    for path in paths:
        try:
            out.append(ctx.fs.lstat(path))
        except FsError:
            pass
    return out


def transcript_paths(ctx: Context, home: _Home, session_id: str) -> list[str]:
    return [_abs(ctx, home.root, _transcript(slug, session_id)) for slug in home.transcripts(session_id)]


def session_not_found(session_id: str, from_name: str) -> MultiAccountError:
    return MultiAccountError(E.SESSION_NOT_FOUND, f"no session {session_id!r} in {from_name!r}")


def source_blocked(
    ctx: Context, session_id: str, from_name: str, src: str, have: list[Stat], to: str = "", dst: str | None = None
) -> None:
    """Raises `SOURCE_BLOCKED` for a session whose newest transcript in the config home `src` is behind a link: none of
    `have`, the transcripts that are not, is as new, and it is none of them. When there are none and it cannot be seen
    whether there is one behind a link, that is an `IO_ERROR`."""
    projects = _abs(ctx, src, "projects")
    try:
        linked = ctx.fs.lstat(projects).type in LINK_TYPES
    except FsError:
        return
    closed: MultiAccountError | None = None

    def cannot(error: FsError, path: str, link: str) -> None:
        nonlocal closed
        if closed is None and error.code not in ("ENOENT", "ENOTDIR"):
            message = f"it cannot be seen whether session {session_id!r} is behind the link {link}: {error}"
            closed = MultiAccountError(E.IO_ERROR, message, path)

    try:
        names = sorted(ctx.fs.readdir(projects))
    except FsError as e:
        names = []
        if linked:
            cannot(e, projects, projects)
    for name in names:
        link = projects
        if not linked:
            link = ctx.P.join(projects, name)
            try:
                if ctx.fs.lstat(link).type not in LINK_TYPES:
                    continue
            except FsError:
                continue
        transcript = _abs(ctx, src, _transcript(name, session_id))
        try:
            found = ctx.fs.lstat(transcript)
        except FsError as e:
            cannot(e, transcript, link)
            continue
        # the same file can be newer too, when somebody has written to it since `have` was looked at
        ms = round(found.mtime * 1000)
        if found.type != FILE or any((h.dev, h.ino) == (found.dev, found.ino) or round(h.mtime * 1000) >= ms for h in have):
            continue
        if dst is not None and _same_file(ctx, src, dst, _transcript(name, session_id)):
            raise MultiAccountError(E.SOURCE_BLOCKED, _already_has(link, to, session_id), link)
        what = f"a newer copy of session {session_id!r} of {from_name!r}" if have else f"session {session_id!r} of {from_name!r}"
        message = f"{what} is behind the link {link}, and this library does not move sessions through links"
        raise MultiAccountError(E.SOURCE_BLOCKED, message, link)
    if closed is not None and not have:
        raise closed


def unpaired(sv: Survey, session_id: str) -> str | None:
    """A project folder in which only the destination has a transcript. A fast-forward would delete it without
    comparing it with anything."""
    source = sv.src.transcripts(session_id)
    return next((slug for slug in sv.dst.transcripts(session_id) if slug not in source), None)


def target_blocked(ctx: Context, session_id: str, to: str, sv: Survey) -> None:
    """Raises for a destination parent that is no plain directory and would receive a location."""
    for rel, _ in sv.src.locs:
        for parent in _parents_of(rel):
            if not sv.dst.blocked.get(parent):
                continue
            path = _abs(ctx, sv.dst.root, parent)
            if any(_same_file(ctx, sv.src.root, sv.dst.root, _transcript(slug, session_id)) for slug in sv.src.transcripts(session_id)):
                raise MultiAccountError(E.DESTINATION_BLOCKED, _already_has(path, to, session_id), path)
            raise _blocked_parent(path)


def can_replace(ctx: Context, sv: Survey) -> None:
    """Fails when a location in the destination cannot be taken away or replaced as a whole."""
    for rel, _ in sv.dst.locs:
        _can_list(ctx, _abs(ctx, sv.dst.root, rel))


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
    there is to copy or to replace, `SOURCE_BLOCKED` for a session whose newest transcript is behind a link (path),
    `SESSION_NOT_FOUND`, `SESSION_LIVE` (a live session in the source, or an unknown one
    unless `force`), `DESTINATION_BLOCKED`, `SESSION_EXISTS` (unless `overwrite`). Only regular files and directories are
    copied; links, FIFOs and devices are reported in `skipped`. A failure leaves the destination
    as it was. An old copy that cannot be removed afterwards stays as `<location>.old.<suffix>`, and the
    handover has succeeded. So does, with `fast_forward`, an old transcript that somebody has added to meanwhile, and
    `kept` says where it is.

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
    source_blocked(ctx, session_id, from_name, src, looks_at(ctx, transcript_paths(ctx, sv.src, session_id)), to_name, dst)
    if not any(kind in (FILE, DIR) for _, kind in sv.src.locs):
        raise session_not_found(session_id, from_name)
    not_in_use(ctx, src, force, session_id)
    if fast_forward and not overwrite:
        # the target's copy is about to be replaced: refuse while it is in use, and refuse a transcript
        # under a slug where the source has none (it would be deleted without being compared)
        not_in_use(ctx, dst, force, session_id)
        if (slug := unpaired(sv, session_id)) is not None:
            rel = _transcript(slug, session_id)
            raise MultiAccountError(E.SESSION_EXISTS, f"{to_name!r} holds {rel!r} and {from_name!r} has no such transcript")
    target_blocked(ctx, session_id, to_name, sv)
    existing = [rel for rel, _ in sv.dst.locs]
    compare = frozenset[str]()  # the old transcripts that a fast-forward looks at again after they have stepped aside
    if fast_forward and not overwrite:
        compare = frozenset(rel for rel, kind in sv.dst.locs if kind == FILE and _is_transcript(rel))
    if existing and not overwrite and fast_forward:
        holds, diverged = fast_forward_state(ctx, session_id, sv)
        if holds == "diverged":
            raise MultiAccountError(E.SESSION_DIVERGED, f"{diverged} is not a prefix of the source transcript", diverged)
        overwrite = holds == "prefix"
    if existing and not overwrite:
        raise MultiAccountError(E.SESSION_EXISTS, (
            f"session {session_id!r} already exists in {to_name!r}: fast_forward goes on when the source continues it, "
            "also after an interrupted handover, and overwrite replaces it"
        ))
    can_replace(ctx, sv)  # each is taken away or replaced: all of it or nothing

    plan = _Plan()
    plan.skipped.extend(rel for rel, is_blocked in sv.src.blocked.items() if is_blocked)
    plan.skipped.extend(f"projects/{slug}" for slug in sv.src.closed)
    staged: list[tuple[str, str]] = []
    created: list[str] = []
    folders: dict[str, Stat] = {}  # the project folders that are written to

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
            _stage(ctx, dst, rel, plan, staged, created, folders)
        aside = _swap(ctx, dst, existing, staged, compare)
    except BaseException:
        clean_up()
        raise
    kept: list[str] = []
    for old, location in aside:
        if location is not None:  # somebody who has it open can still have added to it
            try:
                still = _is_prefix_file(ctx, old, location)
            except FsError:
                still = False
            if not still:
                kept.append(old)
                continue
        try:
            remove_all(ctx, old)
        except FsError:  # it is out of the way, so what cannot be removed does no harm
            pass
    return HandoverResult(sorted(f[0] for f in plan.files), sorted(plan.skipped), sorted(kept))
