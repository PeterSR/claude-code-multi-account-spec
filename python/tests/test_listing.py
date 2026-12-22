"""What lists sessions (B4) and says which account a file belongs to (A2), for what the shared cases cannot express."""

from __future__ import annotations

import io
import os
from pathlib import Path

import pytest

from claude_code_multi_account import (
    Inputs,
    MultiAccountError,
    OsFs,
    SystemClock,
    account_of_file,
    all_sessions,
    handover_session,
    locate_session,
    move_session,
    plan_move,
    update_spec_file,
)
from claude_code_multi_account.fs import FsError, open_read
from test_setups import machine, posix_only


@posix_only
@pytest.mark.parametrize("how", ["both linked", "target linked", "source linked", "source linked to its own"])
def test_shared_projects(tmp_path: Path, how: str) -> None:
    """Two accounts that share projects by a link, on a real file system. The sessions are listed once and found in
    both, and a move says that there is nothing to move and changes nothing."""
    entries = [".claude-a/.claude.json", "{}", ".claude-b/.claude.json", "{}"]
    root, code, both = "shared", "SOURCE_BLOCKED", True
    if how == "both linked":
        entries += ["shared/-p/s-1.jsonl", "{}\n", ".claude-a/projects", "->shared", ".claude-b/projects", "->shared"]
    elif how == "target linked":
        root, code = ".claude-a/projects", "DESTINATION_BLOCKED"
        entries += [".claude-a/projects/-p/s-1.jsonl", "{}\n", ".claude-b/projects", "->.claude-a/projects"]
    elif how == "source linked":
        root = ".claude-b/projects"
        entries += [".claude-b/projects/-p/s-1.jsonl", "{}\n", ".claude-a/projects", "->.claude-b/projects"]
    else:
        both = False
        entries += ["shared/-p/s-1.jsonl", "{}\n", ".claude-a/projects", "->shared"]
    inp = machine(tmp_path, *entries)
    assert (len(locate_session(inp, "s-1")) == 2) == both
    found = all_sessions(inp)
    assert [s.account for s in found.sessions] == ["a"] and not found.unread, found

    def check(call: object) -> None:
        with pytest.raises(MultiAccountError) as e:
            call()  # type: ignore[operator]
        error = e.value
        assert error.code == code and error.path is not None and error.path.endswith("projects"), error
        assert error.path in error.message and ("'b' already has" in error.message) == both, error

    if how != "target linked":  # which a plan does not look at
        check(lambda: plan_move(inp, "a:s-1", "b"))
    check(lambda: move_session(inp, "a:s-1", "b", force=True))
    check(lambda: handover_session(inp, "s-1", "a", "b", overwrite=True, force=True))
    folder = Path(inp.home, root, "-p")
    assert (folder / "s-1.jsonl").read_bytes() == b"{}\n" and [p.name for p in folder.iterdir()] == ["s-1.jsonl"]


class OwnReading(OsFs):
    """A file system made for 0.4, which changes what is read by overriding `read_file` alone."""

    def read_file(self, path: str, cap: int | None = None, *, nofollow: bool = False) -> bytes:
        data = super().read_file(path, cap, nofollow=nofollow)
        return data.replace(b"sealed", b"opened")


def test_a_subclass_that_overrides_read_file(tmp_path: Path) -> None:
    (tmp_path / "f").write_text("sealed")
    handle = open_read(OwnReading(), str(tmp_path / "f"))
    assert handle.read(100) == b"opened"
    handle.close()
    assert OwnReading().read_file(str(tmp_path / "f")) == b"opened"


class OwnOpening(OsFs):
    def open_read(self, path: str, *, nofollow: bool = False) -> io.BytesIO:
        return io.BytesIO(b"mine")


def test_a_subclass_that_overrides_open_read(tmp_path: Path) -> None:
    (tmp_path / "f").write_text("sealed")
    assert OwnOpening().read_file(str(tmp_path / "f")) == b"mine"


class HalfWritten(OsFs):
    def write_new(self, path: str, data: bytes, mode: int) -> None:
        super().write_new(path, data[:1], mode)
        raise FsError("ENOSPC", path)


def test_a_write_that_fails_halfway_leaves_no_temporary_file(tmp_path: Path) -> None:
    home = tmp_path / "h"
    (home / ".claude-work").mkdir(parents=True)
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform="linux" if os.name != "nt" else "win32", fs=HalfWritten(),
                 clock=SystemClock())
    with pytest.raises(MultiAccountError) as e:
        update_spec_file(inp, "work", {"label": "x"})
    assert e.value.code == "IO_ERROR"
    assert not list((home / ".claude-work").iterdir())


@pytest.mark.parametrize("path", ["", "relative/x"])
def test_the_account_of_a_path_that_is_not_absolute(tmp_path: Path, path: str) -> None:
    inp = machine(tmp_path, ".claude.json", "{}")
    with pytest.raises(MultiAccountError) as e:
        account_of_file(inp, path)
    assert (e.value.code, e.value.path) == ("INVALID_ENTRY", None)


@posix_only
@pytest.mark.parametrize("how", ["a has a link to the projects of b", "b has its projects inside those of a"])
def test_no_account_is_left_out_of_all_sessions(tmp_path: Path, how: str) -> None:
    entries = [".claude-a/.claude.json", "{}", ".claude-b/.claude.json", "{}", ".claude-a/projects/-p/s-a.jsonl", "1"]
    if how.startswith("a has"):
        entries += [".claude-b/projects/-q/s-b.jsonl", "1", ".claude-a/projects/-b", "->.claude-b/projects"]
    else:
        entries += [".claude-a/projects/b/-q/s-b.jsonl", "1", ".claude-b/projects", "->.claude-a/projects/b"]
    inp = machine(tmp_path, *entries)
    found = all_sessions(inp)
    assert sorted(s.id for s in found.sessions) == ["s-a", "s-b"] and not found.unread, found


@posix_only
def test_a_path_below_projects_dir_that_passes_a_link(tmp_path: Path) -> None:
    inp = machine(tmp_path, ".claude-p1/.claude.json", "{}", "big/-p/s-1.jsonl", "1", "shared/projects/x", "",
                  "shared/projects/-p", "->big/-p", ".claude-p1/projects", "->shared/projects")
    found = account_of_file(inp, f"{inp.home}/shared/projects/-p/s-1.jsonl")
    assert found is not None and found.name == "p1", found
