"""What cannot be looked at (A3, B3, B4, A4) and names that follow `~/.claude` during a switch, on a real file system
where permissions and races are real."""

from __future__ import annotations

import os
import shutil
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from claude_code_multi_account import (
    FixedClock,
    FsError,
    Inputs,
    MemoryFs,
    MultiAccountError,
    OsFs,
    ProcessInfo,
    Stat,
    SystemClock,
    activate,
    adopt,
    detect,
    handover_session,
    launch_env,
    locate_session,
    move_session,
    plan_move,
    resolve,
    select_accounts,
)

NOW = datetime(2026, 10, 7, 12, 0, 0, tzinfo=timezone.utc)
ROOT = hasattr(os, "getuid") and os.getuid() == 0
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="needs Linux links and permissions")
closing = pytest.mark.skipif(sys.platform != "linux" or ROOT, reason="needs permissions that bind")


class Running:
    def lookup(self, pid: int) -> ProcessInfo | None:
        return ProcessInfo("host-1", proc_start="1")


def machine(tmp_path: Path, files: dict[str, str]) -> Inputs:
    """A home with these files; content `dir` is a directory and `->x` a link to x in the home."""
    home = tmp_path.resolve() / "home"
    home.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if content == "dir":
            path.mkdir(exist_ok=True)
        elif content.startswith("->"):
            path.symlink_to(home / content[2:])
        else:
            path.write_text(content)
    return Inputs(
        env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=FixedClock(NOW), processes=Running()
    )


def everything(directory: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for top, dirs, files in os.walk(directory):
        for d in dirs:
            out[os.path.join(top, d)] = "dir"
        for f in files:
            out[os.path.join(top, f)] = Path(top, f).read_text()
    return out


@contextmanager
def closed(path: Path) -> Iterator[None]:
    mode = path.stat().st_mode
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(mode)


def error_of(call: Callable[[], object]) -> tuple[str, str | None]:
    with pytest.raises(MultiAccountError) as e:
        call()
    return e.value.code, e.value.path


def hand(inp: Inputs) -> object:
    return handover_session(inp, "s-1", "a", "b")


def over(inp: Inputs) -> object:
    return handover_session(inp, "s-1", "a", "b", overwrite=True)


def move(inp: Inputs) -> object:
    return move_session(inp, "a:s-1", "b")


def plan(inp: Inputs) -> object:
    return plan_move(inp, "a:s-1", "b")


X = "/s-1.jsonl"
BOTH = {".claude-a/projects/P1" + X: "1\n2\n", ".claude-b/projects/P1" + X: "1\n"}

# (files, what is closed, the path of the error, the operations)
CASES: dict[str, tuple[dict[str, str], str, str, tuple[Callable[[Inputs], object], ...]]] = {
    "file history": (
        {**BOTH, ".claude-a/file-history/s-1/v": "h", ".claude-b/file-history/s-1/v": "h"},
        ".claude-a/file-history", ".claude-a/file-history/s-1", (move, over, plan),
    ),
    "directory of the session": (
        {**BOTH, ".claude-a/projects/P2/s-1/f": "x", ".claude-b/projects/P2/s-1/f": "x"},
        ".claude-a/projects/P2", ".claude-a/projects/P2" + X, (move, over, plan),
    ),
    "projects": ({**BOTH, ".claude-a/tasks/s-1/t": "t"}, ".claude-a/projects", ".claude-a/projects", (over, move, plan)),
    "the project": ({**BOTH, ".claude-a/tasks/s-1/t": "t"}, ".claude-a/projects/P1", ".claude-a/projects/P1" + X, (over, move, plan)),
    "another project": (
        {**BOTH, ".claude-a/projects/P2" + X: "old", ".claude-b/projects/P2" + X: "newer"},
        ".claude-a/projects/P2", ".claude-a/projects/P2" + X, (over, move, plan),
    ),
    "only tasks": (
        {".claude-a/tasks/s-1/t": "t", ".claude-a/projects/P1" + X: "1", ".claude-b": "dir"},
        ".claude-a/projects/P1", ".claude-a/projects/P1" + X, (hand,),
    ),
    "the destination": (
        {".claude-a/projects/P1" + X: "1", ".claude-b/projects/P2" + X: "2"},
        ".claude-b/projects", ".claude-b/projects", (hand, move, plan),
    ),
    "needed in the destination": (
        {".claude-a/projects/P1" + X: "1", ".claude-b/projects/P1" + X: "2"},
        ".claude-b/projects/P1", ".claude-b/projects/P1" + X, (hand, over, plan),
    ),
    "inside the destination": (
        {**BOTH, ".claude-a/tasks/s-1/t": "t", ".claude-b/tasks/s-1/a": "a", ".claude-b/tasks/s-1/sub/b": "b"},
        ".claude-b/tasks/s-1/sub", ".claude-b/tasks/s-1/sub", (over,),
    ),
}


@closing
@pytest.mark.parametrize("name", CASES)
def test_a_handover_keeps_what_it_cannot_compare(tmp_path: Path, name: str) -> None:
    files, shut, bad, operations = CASES[name]
    inp = machine(tmp_path, files)
    b = Path(inp.home, ".claude-b")
    before = everything(b)
    for operation in operations:
        with closed(Path(inp.home, shut)):
            assert error_of(lambda: operation(inp)) == ("IO_ERROR", str(Path(inp.home, bad))), operation
        assert everything(b) == before


@closing
def test_an_unrelated_closed_folder_is_passed_over_and_named(tmp_path: Path) -> None:
    inp = machine(tmp_path, {".claude-a/projects/P1" + X: "1", ".claude-a/projects/P2/other.jsonl": "o", ".claude-b": "dir"})
    with closed(Path(inp.home, ".claude-a/projects/P2")):
        result = handover_session(inp, "s-1", "a", "b")
    assert result.copied == ["projects/P1/s-1.jsonl"] and result.skipped == ["projects/P2"]


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX links")
def test_a_loop_is_not_missing(tmp_path: Path) -> None:
    inp = machine(tmp_path, {".claude-a/projects/P1" + X: "1", ".claude": "->.claude-x", ".claude-x": "->.claude", ".claude.json": "{}"})
    projects = f"{inp.home}/.claude/projects"
    assert error_of(lambda: handover_session(inp, "s-1", "a", "default")) == ("IO_ERROR", projects)
    assert error_of(lambda: handover_session(inp, "s-1", "default", "a")) == ("IO_ERROR", projects)


@closing
@pytest.mark.parametrize("shut", [".claude/sessions", ".claude/sessions/12.json", "loop"])
def test_sessions_that_cannot_be_read(tmp_path: Path, shut: str) -> None:
    inp = machine(tmp_path, {
        ".claude/sessions/12.json": '{"sessionId":"s-1"}', ".claude.json": "{}", ".claude-b": "dir",
        ".claude/projects/P/s-1.jsonl": "1",
    })
    record = Path(inp.home, ".claude/sessions/12.json")
    if shut == "loop":
        record.unlink()
        record.symlink_to(record)

    @contextmanager
    def unreadable() -> Iterator[None]:
        if shut == "loop":
            yield
        else:
            with closed(Path(inp.home, shut)):
                yield

    directory = shut.endswith("sessions")
    want = ("IO_ERROR", str(Path(inp.home, shut))) if directory else ("SESSION_LIVE", None)
    with unreadable():
        for force in (False, True) if directory else (False,):
            with pytest.raises(MultiAccountError) as e:
                adopt(inp, "work", force=force)
            assert (e.value.code, e.value.path) == want
            assert str(record if shut == "loop" else Path(inp.home, shut)) in str(e.value)
            assert error_of(lambda: move_session(inp, "default:s-1", "b", force=force)) == want
        assert Path(inp.home, ".claude").is_dir() and not Path(inp.home, ".claude").is_symlink()
        if not directory:  # as any unknown session
            assert move_session(inp, "default:s-1", "b", force=True).copied
            adopt(inp, "work", exempt_pids=[12])


@closing
def test_an_old_copy_that_cannot_be_removed(tmp_path: Path) -> None:
    """A directory that cannot be written to, as `sudo claude` can leave it."""
    files = {
        ".claude-a/projects/P/s-1.jsonl": "1\n2\n", ".claude-a/tasks/s-1/a": "new", ".claude-b/projects/P/s-1.jsonl": "1\n",
        ".claude-b/tasks/s-1/a": "old", ".claude-b/tasks/s-1/m/f": "old",
    }
    inp = machine(tmp_path / "one", files)
    b = Path(inp.home, ".claude-b")
    (b / "tasks/s-1/m").chmod(0o555)
    try:
        move_session(inp, "a:s-1", "b")
    finally:
        for left in b.glob("tasks/*/m"):
            left.chmod(0o755)
    assert len(list(b.glob("tasks/s-1.old.*"))) == 1
    assert (b / "tasks/s-1/a").read_text() == "new" and (b / "projects/P/s-1.jsonl").read_text() == "1\n2\n"
    assert len(locate_session(inp, "s-1", ["b"])) == 1

    inp = machine(tmp_path / "two", files)
    b = Path(inp.home, ".claude-b")
    shutil.rmtree(Path(inp.home, ".claude-a/tasks"))
    before = everything(b)
    (b / "tasks").chmod(0o555)
    try:
        assert error_of(lambda: move_session(inp, "a:s-1", "b")) == ("IO_ERROR", str(b / "tasks/s-1"))
    finally:
        (b / "tasks").chmod(0o755)
    assert everything(b) == before


@closing
def test_activate_is_stopped_by_a_directory_of_records_it_cannot_list(tmp_path: Path) -> None:
    inp = machine(tmp_path, {
        ".claude-work/sessions/dir": "dir", ".claude-job/.claude.json": "{}", ".claude": "->.claude-work",
        ".claude.json": "->.claude-work/.claude.json", ".claude-work/.claude.json": "{}",
    })
    with closed(Path(inp.home, ".claude-work/sessions")):
        assert error_of(lambda: activate(inp, "job", force=True))[0] == "IO_ERROR"
    assert os.readlink(Path(inp.home, ".claude")) == str(Path(inp.home, ".claude-work"))


@closing
def test_a_level_that_cannot_be_looked_at(tmp_path: Path) -> None:
    inp = machine(tmp_path, {
        "x/y/.claude-code-multi-account": "work\n", "x/y/z": "dir", ".claude.json": "{}", ".claude-work/.claude.json": "{}",
    })
    inp = replace(inp, cwd=str(Path(inp.home, "x/y/z")))
    with closed(Path(inp.home, "x/y")):
        # the working directory itself is below the closed one, and there are two accounts
        assert error_of(lambda: resolve(inp)) == ("CWD_UNAVAILABLE", None)
    one = machine(tmp_path / "one", {"x/y": "dir", ".claude.json": "{}"})
    with closed(Path(one.home, "x")):
        assert [w.code for w in launch_env(replace(one, cwd=str(Path(one.home, "x/y")))).warnings] == ["CWD_UNAVAILABLE"]


def test_the_path_of_a_marker_that_is_not_known() -> None:
    denied = {"type": "file", "denied": True}
    fs = MemoryFs(
        {
            "/home/p/a/b/c": {"type": "dir"}, "/home/p/a/.claude-code-multi-account": denied,
            "/home/p/a/b/.claude-code-multi-account": denied, "/home/p/.claude.json": {"type": "file"},
            "/home/p/.claude-work/.claude.json": {"type": "file"},
        },
        platform="linux", case_insensitive=False, now=NOW,
    )
    inp = Inputs(env={}, cwd="/home/p/a/b/c", home="/home/p", platform="linux", fs=fs, clock=FixedClock(NOW))
    assert [(w.code, w.path) for w in launch_env(inp).warnings] == [("MARKER_UNKNOWN", "/home/p/a/b/.claude-code-multi-account")]


@linux_only
@pytest.mark.parametrize("gap", [False, True], ids=["renamed over", "removed and made"])
def test_a_follower_during_switches(tmp_path: Path, gap: bool) -> None:
    inp = machine(tmp_path, {
        ".claude-work/.claude.json": "{}", ".claude-job/.claude.json": "{}", ".claude": "->.claude-work", ".claude-aa": "->.claude",
    })
    inp = replace(inp, clock=SystemClock())
    home = Path(inp.home)
    stop = threading.Event()
    failed: list[OSError] = []
    switches = 0

    def switch() -> None:
        nonlocal switches
        try:
            while not stop.is_set():
                (home / "next").symlink_to(home / (".claude-job", ".claude-work")[switches % 2])
                if gap:  # as on Windows
                    (home / ".claude").unlink()
                (home / "next").rename(home / ".claude")
                switches += 1
        except OSError as e:
            failed.append(e)

    thread = threading.Thread(target=switch)
    thread.start()
    try:
        end = time.monotonic() + 1.5
        looks = 0
        # a slow machine takes longer to have looked often enough, and does not fail for it
        while time.monotonic() < end or (not failed and (looks <= 20 or switches <= 20)):
            found = detect(inp, logins=False).accounts
            try:
                found += select_accounts(inp, ["aa"], logins=False)
            except MultiAccountError as e:
                assert gap and e.code == "ACCOUNT_UNAVAILABLE", e  # it leads nowhere just then
            looks += 1
            assert not [a for a in found if a.name == "aa" or a.config_dir == str(home / ".claude-aa")]
    finally:
        stop.set()
        thread.join()
    assert not failed and switches > 20 and looks > 20, (failed, switches, looks)


class Switching:
    """Has another link at `~/.claude` at every look, as when each switch falls between two of them. With `gap` it is
    not there when it is looked at, as between the two steps of a switch on Windows."""

    def __init__(self, fs: MemoryFs, gap: bool) -> None:
        self.fs, self.gap, self.looks = fs, gap, 0

    def __getattr__(self, name: str) -> object:
        return getattr(self.fs, name)

    def lstat(self, path: str) -> Stat:
        if path.rpartition("/")[2].lower() == ".claude":
            self.looks += 1
            if self.gap:
                raise FsError("ENOENT", path)
            return replace(self.fs.lstat(path), ino=1_000_000 + self.looks)
        return self.fs.lstat(path)


@pytest.mark.parametrize("gap", [False, True])
@pytest.mark.parametrize(("platform", "target"), [("linux", "/home/p/.claude"), ("darwin", "/home/p/.Claude")])
def test_a_follower_is_known_by_its_name(platform: str, target: str, gap: bool) -> None:
    fold = platform == "darwin"
    fs = MemoryFs(
        {
            "/home/p/.claude-work/.claude.json": {"type": "file"},
            "/home/p/.claude": {"type": "symlink", "target": "/home/p/.claude-work"},
            "/home/p/.claude-aa": {"type": "symlink", "target": target},
        },
        platform=platform, case_insensitive=fold, now=NOW,
    )
    inp = Inputs(
        env={}, cwd="/home/p", home="/home/p", platform=platform, case_insensitive=fold,
        fs=Switching(fs, gap), clock=FixedClock(NOW),  # type: ignore[arg-type]
    )
    found = detect(inp)
    assert [a.name for a in found.accounts] == ["work"]
    assert gap or "aa" in found.accounts[0].aliases
