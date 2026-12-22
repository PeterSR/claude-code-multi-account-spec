"""The swap of a handover (B4) when it stops, folders that differ by case, and names taken away with something that
cannot be looked at (A2): what the shared cases cannot express."""

from __future__ import annotations

import io
import os
import random
from collections import Counter
from collections.abc import Callable
from typing import Any

import pytest

from claude_code_multi_account import (
    FixedClock,
    Fs,
    FsError,
    Inputs,
    MemoryFs,
    MultiAccountError,
    Stat,
    handover_session,
    move_session,
    plan_move,
    remove_alias,
    rename_alias,
)
from claude_code_multi_account.fs import ReadHandle
from claude_code_multi_account.handover import _COMPARE_SIZE, _is_prefix
from claude_code_multi_account.models import jsonable
from test_closed import NOW

A, B = "/home/p/.claude-a", "/home/p/.claude-b"
KINDS = ("file-history", "session-env", "tasks")


def text(content: str) -> dict[str, Any]:
    return {"type": "file", "content": content}


class TwoDisks:
    """Has the destination account on a file system of its own, which can treat case in another way. `renames`
    counts down to the one that fails; from then on so does every later one when `stuck`, and everything that
    changes something when `dead`, as when the process has ended."""

    def __init__(self, a: MemoryFs, b: MemoryFs) -> None:
        self.a, self.b = a, b
        self.renames, self.stuck, self.dead, self.failed = 0, False, False, False
        self.before: Callable[[str, str], None] | None = None  # is called before every operation on the destination
        self.renamed: list[tuple[str, str]] = []

    def on(self, path: str) -> MemoryFs:
        return self.b if path == B or path.startswith(B + "/") else self.a

    def _event(self, op: str, path: str) -> None:
        if self.before is not None and self.on(path) is self.b:
            self.before(op, path)

    def _alive(self, path: str) -> None:
        if self.failed and self.dead:
            raise FsError("EIO", path)

    def lstat(self, path: str) -> Stat:
        self._alive(path)
        self._event("lstat", path)
        st = self.on(path).lstat(path)
        return Stat(st.type, 2 if self.on(path) is self.b else st.dev, st.ino, st.size, st.mode, st.mtime)

    def stat(self, path: str) -> Stat:
        st = self.on(path).stat(path)
        return Stat(st.type, 2 if self.on(path) is self.b else st.dev, st.ino, st.size, st.mode, st.mtime)

    def readlink(self, path: str) -> str:
        return self.on(path).readlink(path)

    def readdir(self, path: str) -> list[str]:
        self._event("readdir", path)
        return self.on(path).readdir(path)

    def realpath(self, path: str) -> str:
        return self.on(path).realpath(path)

    def read_file(self, path: str, cap: int | None = None, *, nofollow: bool = False) -> bytes:
        self._event("open", path)
        return self.on(path).read_file(path, cap, nofollow=nofollow)

    def open_read(self, path: str, *, nofollow: bool = False) -> ReadHandle:
        self._event("open", path)
        return self.on(path).open_read(path, nofollow=nofollow)

    def mkdir(self, path: str, mode: int) -> None:
        self._event("mkdir", path)
        self.on(path).mkdir(path, mode)

    def write_new(self, path: str, data: bytes, mode: int) -> None:
        self.on(path).write_new(path, data, mode)

    def symlink(self, target: str, path: str, kind: str) -> None:
        self.on(path).symlink(target, path, kind)

    def rmdir(self, path: str) -> None:
        self._alive(path)
        self._event("rmdir", path)
        self.on(path).rmdir(path)

    def unlink(self, path: str) -> None:
        self._alive(path)
        self._event("unlink", path)
        self.on(path).unlink(path)

    def rename(self, src: str, dst: str) -> None:
        if ".tmp." not in src + dst and ".old." not in src:  # the others look first, and that is an event
            self._event("rename", src)
        if self.failed and (self.stuck or self.dead):
            raise FsError("EIO", src)
        self.renames -= 1
        if self.renames == 0:
            self.failed = True
            raise FsError("EACCES", src)
        self.on(src).rename(src, dst)
        self.renamed.append((src, dst))


def disks(
    a: dict[str, dict[str, Any]], b: dict[str, dict[str, Any]], fold_a: bool = False, fold_b: bool = False
) -> tuple[Inputs, TwoDisks]:
    """The two accounts; paths are below the config homes."""

    def at(root: str, fold: bool, files: dict[str, dict[str, Any]]) -> MemoryFs:
        entries: dict[str, dict[str, Any]] = {"/home/p": {"type": "dir"}, root + "/.claude.json": text("{}")}
        entries.update({f"{root}/{p}": e for p, e in files.items()})
        if root != B:  # the entry of the other account, which is looked up below it on the other disk
            entries[B] = {"type": "dir"}
        return MemoryFs(entries, platform="linux", case_insensitive=fold, now=NOW)

    fs = TwoDisks(at(A, fold_a, a), at(B, fold_b, b))
    inp = Inputs(env={}, cwd="/home/p", home="/home/p", platform="linux", fs=fs, clock=FixedClock(NOW))
    return inp, fs


def held(fs: MemoryFs, root: str) -> dict[str, str]:
    """What a disk holds below the config home, with the content of files and the targets of links."""
    out = {}
    for path, e in fs.dump().items():
        if path.startswith(root + "/"):
            value = "=" + e["content"] if "content" in e else "->" + e["target"] if "target" in e else "dir"
            out[path[len(root) + 1 :]] = value
    return out


def put(fs: MemoryFs, path: str, content: str) -> None:
    """Write a file as somebody else would, with the directories it needs."""
    parts = path.split("/")
    for i in range(4, len(parts)):
        above = "/".join(parts[:i])
        if above not in fs.dump():
            fs.mkdir(above, 0o700)
    if path in fs.dump():
        fs.unlink(path)
    fs.write_new(path, content.encode(), 0o600)


def raised(call: Callable[[], object]) -> MultiAccountError:
    with pytest.raises(MultiAccountError) as e:
        call()
    return e.value


SOURCE = {
    "projects/P/s-1.jsonl": text("1\n2\n"), "projects/P/s-1/tool": text("new"), "tasks/s-1/a": text("new"),
    "projects/Q/s-1.jsonl": text("q\n"),
}
OLDER = {
    "projects/P/s-1.jsonl": text("1\n"), "projects/P/s-1/tool": text("old"), "tasks/s-1/a": text("old"),
    "file-history/s-1/v": text("old"), "projects/P/other.jsonl": text("o"),
}


@pytest.mark.parametrize("how", ["once", "stuck", "dead"])
def test_a_swap_that_stops(how: str) -> None:
    """Whichever rename fails, the destination is as it was, or the error says where the old copy is. When the process
    ends there, nothing is lost and the same handover succeeds afterwards."""
    stopped = 0
    for n in range(1, 100):
        inp, fs = disks(SOURCE, OLDER)
        fs.renames, fs.stuck, fs.dead = n, how == "stuck", how == "dead"
        before = held(fs.b, B)
        try:
            handover_session(inp, "s-1", "a", "b", fast_forward=True)
        except MultiAccountError as e:
            assert e.code == "IO_ERROR", e
            error = e
        else:
            assert not fs.failed
            break
        stopped += 1
        after = held(fs.b, B)
        if how == "once":
            assert after == before, n
        for path, content in before.items():  # each old file is where it was, or beside it
            beside = []
            for other, value in after.items():
                at, sep, rest = other.partition(".old.")
                if sep and "/" in rest:
                    at += "/" + rest.partition("/")[2]
                if sep and at == path:
                    beside.append(value)
            assert after.get(path) == content or content in beside, (n, path, after)
        if how == "stuck" and n > 1:
            assert error.path is not None and ".old." in error.path
            fs.b.lstat(error.path)
        if how == "dead":
            fs.failed, fs.renames = False, 0
            handover_session(inp, "s-1", "a", "b", fast_forward=True)
            got = held(fs.b, B)
            assert all(got[p] == "=" + e["content"] for p, e in SOURCE.items()), (n, got)
    assert stopped == 8  # four that go and four that come


@pytest.mark.parametrize(
    "there", [{}, {"projects/x/f": text("f")}, {"projects/-dev/f": text("f")}, {"projects/-DEV/s-1.jsonl": text("1\n")}]
)
def test_two_folders_of_the_source_do_not_fit_into_one(there: dict[str, dict[str, Any]]) -> None:
    source = {"projects/-Dev/s-1.jsonl": text("1\n2\n"), "projects/-dev/s-1.jsonl": text("1\n3\n")}
    inp, fs = disks(source, there, fold_b=True)
    before = held(fs.b, B)
    error = raised(lambda: handover_session(inp, "s-1", "a", "b", overwrite=True))
    assert (error.code, error.path) == ("DESTINATION_BLOCKED", B + "/projects/-dev")
    assert held(fs.b, B) == before
    if "projects/-dev" in before or "projects/-DEV" in before:
        error = raised(lambda: plan_move(inp, "a:s-1", "b"))
        assert (error.code, error.path) == ("DESTINATION_BLOCKED", B + "/projects/-dev")
    else:  # it shows only when the folders are made
        assert plan_move(inp, "a:s-1", "b").target_holds == "none"


def _side(r: random.Random, fold: bool) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    used: set[str] = set()
    for slug in (r.choice(["dev", "Dev", "DEV"]), r.choice(["dev", "Dev", "DEV"]), "x"):
        key = slug.lower() if fold else slug
        if key in used:
            continue
        used.add(key)
        directory = "projects/" + slug
        kind = r.randrange(8)
        if kind == 0:
            continue
        if kind == 1:
            out[directory] = {"type": "symlink", "target": "/home/p/far"}
        elif kind == 2:
            out[directory] = {"type": "dir", "unreadable": True}
        elif kind == 3:
            out[directory + "/other.jsonl"] = text("o")
        else:
            if r.randrange(4) > 0:
                out[directory + "/s-1.jsonl"] = text(r.choice(["1\n", "1\n", "1\n2\n", "1\n2\n", "1\n2\n", "1\n2\n3\n", "9\n"]))
            if r.randrange(3) == 0:
                out[f"{directory}/s-1/{r.choice('fg')}"] = text(r.choice("ab"))
            if r.randrange(12) == 0:
                out[directory + "/s-1/shut"] = {"type": "dir", "unwritable": True}
                out[directory + "/s-1/shut/f"] = text("s")
    for name in KINDS:
        kind = r.randrange(9)
        if kind == 0:
            out[name + "/s-1/f"] = text(r.choice("ab"))
        elif kind == 1:
            out[name + "/s-1"] = {"type": "symlink", "target": "/home/p/far"}
        elif kind == 2:
            out[name] = {"type": "dir", "unwritable": True}
            out[name + "/s-1/f"] = text("a")
    return out


def _of_the_session(path: str) -> bool:
    return "/s-1.jsonl" in path or "/s-1/" in path


def test_handovers_on_many_machines() -> None:
    """With folder names that differ by case on either side: the source stays as it is, an error changes nothing, and
    after success every file of the source is in the destination and nothing older is left of the session."""
    rounds = 100_000 if os.environ.get("MULTIACCOUNT_LONG") else 1000
    r = random.Random(56)
    moved, codes = 0, Counter[str]()
    for round_ in range(rounds):
        fold_a, fold_b = r.random() < 0.5, r.random() < 0.5
        inp, fs = disks(_side(r, fold_a), _side(r, fold_b), fold_a, fold_b)
        src, dst = held(fs.a, A), held(fs.b, B)
        way = r.choice(["overwrite", "fastForward", "move", "plain"])
        context = (round_, way, fold_a, fold_b, src, dst)
        try:
            if way == "move":
                skipped = move_session(inp, "a:s-1", "b").skipped
            else:
                skipped = handover_session(
                    inp, "s-1", "a", "b", overwrite=way == "overwrite", fast_forward=way == "fastForward"
                ).skipped
        except MultiAccountError as e:
            codes[e.code] += 1
            assert held(fs.a, A) == src and held(fs.b, B) == dst, (context, e, held(fs.b, B))
            continue
        moved += 1
        assert held(fs.a, A) == src, context
        key: Callable[[str], str] = str.lower if fold_b else str
        after = held(fs.b, B)
        assert not [p for p in after if ".tmp." in p], (context, after)
        now = {key(p): c for p, c in after.items() if ".old." not in p}
        wanted = {
            key(p): c
            for p, c in src.items()
            if _of_the_session(p) and c.startswith("=") and not any(p == s or p.startswith(s + "/") for s in skipped)
        }
        assert all(now.get(p) == c for p, c in wanted.items()), (context, "not in the destination", skipped, after)
        older = [p for p, c in now.items() if _of_the_session(p) and c.startswith("=") and p not in wanted]
        assert not older, (context, older, after)
        for path, content in dst.items():  # what is not of the session stays
            if not _of_the_session(path) and content != "dir" and not path.endswith("/s-1"):
                assert now.get(key(path)) == content, (context, path, after)
        if way in ("fastForward", "move"):  # and nothing newer was replaced
            for path, content in dst.items():
                if path.endswith("/s-1.jsonl") and content.startswith("="):
                    assert now[key(path)].startswith(content), (context, path, after)
    assert moved >= rounds // 10 and codes["DESTINATION_BLOCKED"] and codes["SESSION_DIVERGED"] and codes["IO_ERROR"], (
        moved, codes,
    )


class FailsAt:
    """Fails one operation on one path, from the given time on that it is asked for."""

    def __init__(self, fs: MemoryFs, op: str, path: str, after: int) -> None:
        self.fs, self.op, self.path, self.after = fs, op, path, after

    def __getattr__(self, name: str) -> Any:
        real = getattr(self.fs, name)
        if name != self.op:
            return real

        def call(path: str, *args: Any) -> Any:
            if path == self.path:
                self.after -= 1
                if self.after < 0:
                    raise FsError("EACCES", path)
            return real(path, *args)

        return call


HOMES, ID = "/home/p/.local/share/claude-code-multi-account/homes/", "h.aaaaaaaaaaaa"
JOB, ZED, SLOT = "/home/p/.claude-job", "/home/p/.claude-zed", "/home/p/.claude"
STATE = "/home/p/.local/share/claude-code-multi-account"


def test_taking_a_name_away_with_what_cannot_be_looked_at() -> None:
    """It fails and changes nothing, or it is done."""

    def link(to: str) -> dict[str, Any]:
        return {"type": "symlink", "target": to}

    refused: set[tuple[str, str]] = set()
    places = [("readlink", ZED), ("lstat", ZED), ("readlink", SLOT), ("lstat", SLOT), ("lstat", JOB), ("stat", STATE)]
    for op, path in places:
        for rename, through in ((False, True), (True, True), (False, False)):
            for after in range(12):
                entries = {
                    HOMES + ID + "/.claude.json": text(""), JOB: link(HOMES + ID), "/home/p/.claude-work": link(HOMES + ID),
                    SLOT: link("/home/p/.claude-work"),
                }
                if through:
                    entries[ZED] = link(JOB)
                fs = MemoryFs(entries, platform="linux", case_insensitive=False, now=NOW)
                inp = Inputs(
                    env={}, cwd="/home/p", home="/home/p", platform="linux",
                    fs=FailsAt(fs, op, path, after), clock=FixedClock(NOW),
                )
                try:
                    if rename:
                        rename_alias(inp, "job", "new")
                    else:
                        remove_alias(inp, "job")
                except MultiAccountError as e:
                    if e.code == "IO_ERROR" and e.path == path:
                        refused.add((op, path))
                    assert JOB in fs.dump(), (op, path, after, "the name is gone")
                    continue
                assert not through and JOB not in fs.dump(), (op, path, after, "~/.claude-zed goes through it")
    wanted = {("readlink", ZED), ("lstat", ZED), ("readlink", SLOT), ("lstat", SLOT), ("stat", STATE)}
    assert wanted <= refused, refused


PLACE = B + "/projects/P/s-1.jsonl"


def test_the_order_of_the_swap() -> None:
    """Old transcripts step aside last, the copies of transcripts come in first."""
    inp, fs = disks(SOURCE, OLDER)
    handover_session(inp, "s-1", "a", "b", fast_forward=True)
    aside = [".jsonl" in src for src, dst in fs.renamed if ".old." in dst]
    coming = [".jsonl" in dst for src, dst in fs.renamed if ".tmp." in src]
    assert aside == sorted(aside) and coming == sorted(coming, reverse=True) and any(aside) and not all(aside)
    assert [".old." in dst for _, dst in fs.renamed] == [True] * len(aside) + [False] * len(coming)


@pytest.mark.parametrize("n", range(1, 9))
def test_the_undo_goes_backwards(n: int) -> None:
    inp, fs = disks(SOURCE, OLDER)
    fs.renames = n
    raised(lambda: handover_session(inp, "s-1", "a", "b", fast_forward=True))
    made, undone = fs.renamed[: n - 1], fs.renamed[n - 1 :]
    assert undone == [(dst, src) for src, dst in reversed(made)]


def test_every_old_copy_that_stays_aside_is_named() -> None:
    inp, fs = disks(SOURCE, OLDER)
    fs.renames, fs.stuck = 5, True  # the four old ones are aside
    error = raised(lambda: handover_session(inp, "s-1", "a", "b", fast_forward=True))
    aside = [dst for _, dst in fs.renamed]
    assert error.code == "IO_ERROR" and error.path == aside[-1]
    assert len(aside) == 4 and all(p in str(error) for p in aside)


def add_to(fs: TwoDisks, rel: str, line: str) -> None:
    """Add to a file of the destination, as somebody who opens it by its path."""
    put(fs.b, f"{B}/{rel}", held(fs.b, B).get(rel, "=")[1:] + line)


@pytest.mark.parametrize("had", [False, True], ids=["nothing there", "an old one there"])
@pytest.mark.parametrize("made", ["projects/P/s-1.jsonl", "tasks/s-1/a"])
@pytest.mark.parametrize("way", ["overwrite", "fast_forward"])
def test_a_session_made_during_the_copy(way: str, made: str, had: bool) -> None:
    """What is made in the destination while a session is swapped in stays, with the old copy beside it."""
    old = {"projects/P/s-1.jsonl": "1\n", "tasks/s-1/a": "old"} if had else {}
    inp, fs = disks(
        {"projects/P/s-1.jsonl": text("1\n2\n"), "tasks/s-1/a": text("new")}, {p: text(c) for p, c in old.items()}
    )
    location = made.removesuffix("/a")
    at = f"{B}/{location}"

    def before(op: str, path: str) -> None:  # when the old one, if any, has stepped aside
        if op != "lstat" or path != at:
            return
        now = held(fs.b, B)
        if location not in now and any(f"{B}/{p}".startswith(at + ".tmp.") for p in now):
            add_to(fs, made, "theirs")

    fs.before = before
    error = raised(
        lambda: handover_session(inp, "s-1", "a", "b", overwrite=way == "overwrite", fast_forward=way == "fast_forward")
    )
    after = held(fs.b, B)
    assert after[made] == "=theirs", (error, after)
    if not had:
        assert (error.code, error.path) == ("SESSION_EXISTS", None) and len(after) <= 5, (error, after)
        return
    assert error.code == "IO_ERROR" and error.path is not None and error.path.startswith(at + ".old."), error
    assert error.path in str(error)
    rel = error.path[len(B) + 1 :]
    assert "=" + old[made] in (after.get(rel), after.get(rel + "/a")), after
    assert all(after[p] == "=" + c for p, c in old.items() if p != made), after  # the other one is back


def test_an_old_copy_goes_nowhere_unseen() -> None:
    """Before an old copy goes back, a place that cannot be looked at counts as taken."""
    inp, fs = disks(
        {"projects/P/s-1.jsonl": text("1\n2\n")}, {"projects/P/s-1.jsonl": text("1\n"), "tasks/s-1/a": text("old")}
    )
    fs.renames = 3  # the copy of the transcript cannot come in
    real = fs.lstat

    def lstat(path: str) -> Stat:
        if fs.failed and path == PLACE:
            raise FsError("EACCES", path)
        return real(path)

    fs.lstat = lstat  # type: ignore[method-assign]
    error = raised(lambda: handover_session(inp, "s-1", "a", "b", fast_forward=True))
    assert error.code == "IO_ERROR" and error.path is not None and error.path.startswith(PLACE + ".old."), error
    after = held(fs.b, B)
    assert after["tasks/s-1/a"] == "=old" and after[error.path[len(B) + 1 :]] == "=1\n", after


def test_a_line_added_during_the_swap() -> None:
    """A line that is added to the transcript in the destination, before whatever step, is never lost by a
    fast-forward. `by_open` is somebody who has the file open, up to where it is compared."""
    rel = "projects/P/s-1.jsonl"
    codes: Counter[str] = Counter()
    for by_open in (False, True):
        for n in range(1, 500):
            inp, fs = disks(
                {rel: text("1\n2\n"), "projects/Q/s-1.jsonl": text("q\n"), "tasks/s-1/a": text("new")},
                {rel: text("1\n"), "tasks/s-1/a": text("old")},
            )
            seen, added, compared = 0, False, False

            def before(op: str, path: str) -> None:
                nonlocal seen, added, compared
                if by_open and compared:  # later ones keep the old copy: see test_a_line_added_to_the_old_copy
                    return
                compared = compared or (op == "open" and ".old." in path)
                if by_open and op != "rename" and not (op == "open" and ".old." in path):
                    return
                seen += 1
                if seen != n:
                    return
                added = True
                to = rel
                if by_open:
                    to = next((p for p in held(fs.b, B) if p.startswith(rel + ".old.")), rel)
                add_to(fs, to, "theirs\n")

            fs.before = before
            error: MultiAccountError | None = None
            try:
                handover_session(inp, "s-1", "a", "b", fast_forward=True)
            except MultiAccountError as e:
                error = e
            if not added:
                assert error is None and n >= 3, (n, error)
                break
            codes[error.code if error else "done"] += 1
            after = held(fs.b, B)
            assert any(p.startswith(rel) and "theirs\n" in c for p, c in after.items()), (n, error, after)
            if by_open:
                assert error is not None and (error.code, error.path) == ("SESSION_DIVERGED", PLACE), (n, error, after)
                assert after["tasks/s-1/a"] == "=old" and len(after) == 7, after
    assert codes["SESSION_DIVERGED"] and codes["IO_ERROR"] and codes["done"], codes


@pytest.mark.parametrize("parent", ["projects", "projects/P", "tasks"])
def test_a_parent_that_becomes_a_link(parent: str) -> None:
    """A link that takes the place of a folder of the destination after it was looked at is not written through."""
    inp, fs = disks({"projects/P/s-1.jsonl": text("1\n"), "tasks/s-1/a": text("new")}, {"elsewhere": {"type": "dir"}})
    at = f"{B}/{parent}"

    def before(op: str, path: str) -> None:
        if op == "mkdir" and path == at:
            fs.before = None
            fs.b.symlink(B + "/elsewhere", at, "dir")

    fs.before = before
    error = raised(lambda: handover_session(inp, "s-1", "a", "b"))
    assert (error.code, error.path) == ("DESTINATION_BLOCKED", at)
    assert not [p for p in held(fs.b, B) if p.startswith("elsewhere/") or ".tmp." in p]


def _at_second_comparison(fs: TwoDisks, rel: str, run: Callable[[str], None]) -> list[str]:
    """Calls `run` when an old transcript is opened the second time. The result gets the path of each opening."""
    opened: list[str] = []

    def before(op: str, path: str) -> None:
        if op == "open" and path.startswith(f"{B}/{rel}.old."):
            opened.append(path)
            if len(opened) == 2:
                run(path)

    fs.before = before
    return opened


@pytest.mark.parametrize("closed", [False, True])
def test_a_line_added_to_the_old_copy(closed: bool) -> None:
    """A line that is added to the old transcript up to the moment it would be removed keeps it from being removed."""
    rel = "projects/P/s-1.jsonl"
    inp, fs = disks({rel: text("1\n2\n"), "projects/Q/s-1.jsonl": text("q\n"), "tasks/s-1/a": text("new")},
                    {rel: text("1\n"), "projects/Q/s-1.jsonl": text("q\n"), "tasks/s-1/a": text("old")})

    def add(path: str) -> None:
        fs.b.unlink(path)
        fs.b.write_new(path, b"1\ntheirs\n", 0o600)
        if closed:
            fs.b._node(path, False).unreadable = True

    opened = _at_second_comparison(fs, rel, add)
    result = handover_session(inp, "s-1", "a", "b", fast_forward=True)
    assert len(opened) == 2 and result.kept == [opened[0]], (result, opened)
    fs.b.lstat(opened[0])
    after = held(fs.b, B)
    assert len([p for p in after if ".old." in p]) == 1, after
    assert after[rel] == "=1\n2\n" and after["tasks/s-1/a"] == "=new", after


class NoUnlink(TwoDisks):
    def unlink(self, path: str) -> None:
        raise FsError("EACCES", path)


@pytest.mark.parametrize("how", ["added", "stuck", ""])
def test_kept(how: str) -> None:
    """A move says so too, and nothing is said when nothing was kept, also when an old copy could not be removed."""
    rel = "projects/P/s-1.jsonl"
    inp, fs = disks({rel: text("1\n2\n")}, {rel: text("1\n")})
    if how == "added":
        def add(path: str) -> None:
            fs.b.unlink(path)
            fs.b.write_new(path, b"1\ntheirs\n", 0o600)

        _at_second_comparison(fs, rel, add)
    if how == "stuck":
        fs.__class__ = NoUnlink
    result = move_session(inp, "a:s-1", "b")
    assert (len(result.kept) == 1) == (how == "added"), result
    assert ("kept" in jsonable(result)) == bool(result.kept)


class Pieces:
    """Gives half of what is asked for, and fails at the second read when `fails`."""

    def __init__(self, content: str, fails: bool = False) -> None:
        self.data, self.fails, self.reads = io.BytesIO(content.encode()), fails, 0

    def read(self, size: int) -> bytes:
        self.reads += 1
        if self.fails and self.reads > 1:
            raise FsError("EIO", "x")
        return self.data.read((size + 1) // 2)

    def close(self) -> None:
        pass


def test_is_prefix_in_pieces() -> None:
    size = _COMPARE_SIZE
    long = "0123456789abcdef" * (3 * size // 16)
    for old, new, want in [
        ("", "", True), ("", "a", True), ("a", "", False), (long, long, True), (long, long + "x", True),
        (long + "x", long, False), (long[:size], long, True), (long[: size + 1], long[:size], False),
        (long[:size] + "x", long, False), (long[:-1] + "x", long, False),
    ]:
        assert _is_prefix(Pieces(old), Pieces(new)) is want, (len(old), len(new))
    with pytest.raises(FsError):
        _is_prefix(Pieces(long, fails=True), Pieces(long))


@pytest.mark.parametrize("fails", [".old.", ".tmp."])
def test_a_transcript_that_cannot_be_read_again(fails: str) -> None:
    inp, fs = disks(SOURCE, OLDER)
    real = fs.open_read

    def open_read(path: str, *, nofollow: bool = False) -> ReadHandle:
        # the first comparison reads the transcripts themselves, the second what stepped aside and the copy
        if fails in path:
            raise FsError("EIO", path)
        return real(path, nofollow=nofollow)

    fs.open_read = open_read  # type: ignore[method-assign]
    before = held(fs.b, B)
    error = raised(lambda: handover_session(inp, "s-1", "a", "b", fast_forward=True))
    assert error.code == "IO_ERROR" and error.path is not None and error.path.endswith("s-1.jsonl")
    assert held(fs.b, B) == before


class WithoutOpenRead:
    """A filesystem as callers wrote it before there was `open_read`."""

    def __init__(self, fs: MemoryFs) -> None:
        self.fs = fs

    def lstat(self, path: str) -> Stat:
        return self.fs.lstat(path)

    def stat(self, path: str) -> Stat:
        return self.fs.stat(path)

    def readlink(self, path: str) -> str:
        return self.fs.readlink(path)

    def readdir(self, path: str) -> list[str]:
        return self.fs.readdir(path)

    def realpath(self, path: str) -> str:
        return self.fs.realpath(path)

    def read_file(self, path: str, cap: int | None = None, *, nofollow: bool = False) -> bytes:
        return self.fs.read_file(path, cap, nofollow=nofollow)

    def mkdir(self, path: str, mode: int) -> None:
        self.fs.mkdir(path, mode)

    def write_new(self, path: str, data: bytes, mode: int) -> None:
        self.fs.write_new(path, data, mode)

    def rename(self, src: str, dst: str) -> None:
        self.fs.rename(src, dst)

    def symlink(self, target: str, path: str, kind: str) -> None:
        self.fs.symlink(target, path, kind)

    def rmdir(self, path: str) -> None:
        self.fs.rmdir(path)

    def unlink(self, path: str) -> None:
        self.fs.unlink(path)


@pytest.mark.parametrize("continues", [True, False])
def test_a_filesystem_without_open_read(continues: bool) -> None:
    """The comparisons of a fast-forward read with `read_file` then."""
    older = "1\n" * _COMPARE_SIZE
    newer = older + "2\n" if continues else "3\n" + older
    entries = {A + "/projects/P/s-1.jsonl": text(newer), B + "/projects/P/s-1.jsonl": text(older)}
    for root in (A, B):
        entries[root + "/.claude.json"] = text("{}")
    fs = MemoryFs(entries, platform="linux", case_insensitive=False, now=NOW)
    old_style = WithoutOpenRead(fs)
    assert isinstance(old_style, Fs) and not hasattr(old_style, "open_read")
    inp = Inputs(env={}, cwd="/home/p", home="/home/p", platform="linux", fs=old_style, clock=FixedClock(NOW))
    if continues:
        handover_session(inp, "s-1", "a", "b", fast_forward=True)
    else:
        assert raised(lambda: handover_session(inp, "s-1", "a", "b", fast_forward=True)).code == "SESSION_DIVERGED"
    assert held(fs, B)["projects/P/s-1.jsonl"] == "=" + (newer if continues else older)

