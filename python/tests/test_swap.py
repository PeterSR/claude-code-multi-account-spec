"""The swap of a handover (B4) when it stops, folders that differ by case, and names taken away with something that
cannot be looked at (A2): what the shared cases cannot express."""

from __future__ import annotations

import os
import random
from collections import Counter
from collections.abc import Callable
from typing import Any

import pytest

from claude_code_multi_account import (
    FixedClock,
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
        self.during: Callable[[], None] | None = None  # runs once, when a file of the source is read
        self.before: Callable[[str, str], None] | None = None  # runs before each rename
        self.renamed: list[tuple[str, str]] = []

    def on(self, path: str) -> MemoryFs:
        return self.b if path == B or path.startswith(B + "/") else self.a

    def _alive(self, path: str) -> None:
        if self.failed and self.dead:
            raise FsError("EIO", path)

    def lstat(self, path: str) -> Stat:
        self._alive(path)
        st = self.on(path).lstat(path)
        return Stat(st.type, 2 if self.on(path) is self.b else st.dev, st.ino, st.size, st.mode, st.mtime)

    def stat(self, path: str) -> Stat:
        st = self.on(path).stat(path)
        return Stat(st.type, 2 if self.on(path) is self.b else st.dev, st.ino, st.size, st.mode, st.mtime)

    def readlink(self, path: str) -> str:
        return self.on(path).readlink(path)

    def readdir(self, path: str) -> list[str]:
        return self.on(path).readdir(path)

    def realpath(self, path: str) -> str:
        return self.on(path).realpath(path)

    def read_file(self, path: str, cap: int | None = None, *, nofollow: bool = False) -> bytes:
        run = self.during
        if run is not None and path == A + "/projects/P/s-1.jsonl":
            self.during = None
            run()
        return self.on(path).read_file(path, cap, nofollow=nofollow)

    def mkdir(self, path: str, mode: int) -> None:
        self.on(path).mkdir(path, mode)

    def write_new(self, path: str, data: bytes, mode: int) -> None:
        self.on(path).write_new(path, data, mode)

    def symlink(self, target: str, path: str, kind: str) -> None:
        self.on(path).symlink(target, path, kind)

    def rmdir(self, path: str) -> None:
        self._alive(path)
        self.on(path).rmdir(path)

    def unlink(self, path: str) -> None:
        self._alive(path)
        self.on(path).unlink(path)

    def rename(self, src: str, dst: str) -> None:
        if self.failed and (self.stuck or self.dead):
            raise FsError("EIO", src)
        self.renames -= 1
        if self.renames == 0:
            self.failed = True
            raise FsError("EACCES", src)
        if self.before is not None:
            self.before(src, dst)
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


@pytest.mark.parametrize("made", ["projects/P/s-1.jsonl", "tasks/s-1/a"])
def test_a_session_made_during_the_copy_is_not_replaced(made: str) -> None:
    inp, fs = disks({"projects/P/s-1.jsonl": text("1\n2\n"), "tasks/s-1/a": text("new")}, {})

    def make() -> None:
        put(fs.b, f"{B}/{made}", "theirs")

    fs.during = make
    error = raised(lambda: handover_session(inp, "s-1", "a", "b", overwrite=True))
    assert (error.code, error.path) == ("SESSION_EXISTS", None)
    after = held(fs.b, B)
    assert after[made] == "=theirs" and not [p for p in after if ".tmp." in p or ".old." in p], after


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


@pytest.mark.parametrize("way", ["fastForward", "overwrite"])
@pytest.mark.parametrize("step", range(0, 9))
def test_a_line_added_to_the_destination_before_each_step(step: int, way: str) -> None:
    """Step 0 is while the source is read, 1 to 4 before each old one steps aside, 5 before the look at the place of
    the first copy, and 6 to 8 before the renames after it. A fast-forward never loses the line."""
    inp, fs = disks(SOURCE, OLDER)
    seen = 0

    def add() -> None:
        now = fs.b.dump().get(PLACE, {}).get("content", "")
        put(fs.b, PLACE, now + "mine\n")

    def before(src: str, dst: str) -> None:
        nonlocal seen
        seen += 1
        if seen == step and step != 5:
            add()

    real, looked = fs.lstat, False

    def lstat(path: str) -> Stat:
        nonlocal looked
        if path == PLACE and seen == 4 and not looked:
            looked = True
            add()
        return real(path)

    fs.before = before
    if step == 0:
        fs.during = add
    elif step == 5:
        fs.lstat = lstat  # type: ignore[method-assign]
    try:
        handover_session(inp, "s-1", "a", "b", fast_forward=way == "fastForward", overwrite=way == "overwrite")
    except MultiAccountError as e:
        error: MultiAccountError | None = e
    else:
        error = None
    after = held(fs.b, B)
    assert not [p for p in after if ".tmp." in p], after
    kept = [c for p, c in after.items() if p.startswith("projects/P/s-1.jsonl") and "mine" in c]
    if way == "overwrite" and error is None:
        return  # asked for
    assert kept, (error, after)
    if step > 5:  # the copy is in by then, and the line goes to it
        assert error is None, error
        return
    assert error is not None
    if error.code == "SESSION_DIVERGED":
        assert error.path == PLACE and not [p for p in after if ".old." in p], after
    elif error.code == "IO_ERROR":  # the old one cannot be put back over what is there by now
        assert error.path is not None and ".old." in error.path and fs.b.dump()[error.path]
    else:
        assert error.code == "SESSION_EXISTS", error


@pytest.mark.parametrize("fails", [".old.", ".tmp."])
def test_a_transcript_that_cannot_be_read_again(fails: str) -> None:
    inp, fs = disks(SOURCE, OLDER)
    real = fs.read_file

    def read_file(path: str, cap: int | None = None, *, nofollow: bool = False) -> bytes:
        if fails in path:
            raise FsError("EIO", path)
        return real(path, cap, nofollow=nofollow)

    fs.read_file = read_file  # type: ignore[method-assign]
    before = held(fs.b, B)
    error = raised(lambda: handover_session(inp, "s-1", "a", "b", fast_forward=True))
    assert error.code == "IO_ERROR" and error.path is not None and error.path.endswith("s-1.jsonl")
    assert held(fs.b, B) == before
