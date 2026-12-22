"""The real OS adapter against a temporary directory, on every platform it runs on."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from claude_code_multi_account import FsError, Inputs, OsFs, ResolveOptions, from_process, list_accounts, parse_marker, resolve
from claude_code_multi_account.inputs import platform_name

WIN = sys.platform == "win32"
posix_only = pytest.mark.skipif(WIN, reason="needs POSIX symlink semantics")


@pytest.fixture()
def fs() -> OsFs:
    return OsFs()


def _link_dir(fs: OsFs, target: Path, link: Path) -> None:
    """A directory link the way the library makes one: a junction on Windows, a symlink elsewhere."""
    fs.symlink(str(target), str(link), "dir")


def _link_file(target: Path, link: Path) -> None:
    try:
        os.symlink(target, link)
    except OSError:
        if WIN:
            pytest.skip("a file symlink needs the symlink privilege on Windows")
        raise


def test_lstat_and_stat_on_link(tmp_path: Path, fs: OsFs) -> None:
    (tmp_path / "real").mkdir()
    _link_dir(fs, tmp_path / "real", tmp_path / "link")
    (tmp_path / "missing").mkdir()  # Windows makes no junction to a directory that is not there
    _link_dir(fs, tmp_path / "missing", tmp_path / "dangling")
    (tmp_path / "missing").rmdir()
    assert fs.lstat(str(tmp_path / "link")).type == ("junction" if WIN else "symlink")  # a junction is not a symlink
    assert fs.lstat(str(tmp_path / "link")).is_link
    assert fs.stat(str(tmp_path / "link")).type == "dir"
    assert fs.lstat(str(tmp_path / "real")).ino == fs.stat(str(tmp_path / "link")).ino
    # a junction stores `\\?\C:\...`: the target is given back as it was written
    assert fs.readlink(str(tmp_path / "link")) == str(tmp_path / "real")
    with pytest.raises(FsError) as err:
        fs.stat(str(tmp_path / "dangling"))
    assert err.value.code == "ENOENT"
    assert fs.lstat(str(tmp_path / "dangling")).is_link
    with pytest.raises(FsError) as err2:
        fs.readlink(str(tmp_path / "real"))
    assert err2.value.code == "EINVAL"


def test_a_directory_link_is_removed_without_its_target(tmp_path: Path, fs: OsFs) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "keep").write_text("x")
    _link_dir(fs, tmp_path / "real", tmp_path / "link")
    (fs.rmdir if WIN else fs.unlink)(str(tmp_path / "link"))  # a junction goes with rmdir, a symlink with unlink
    assert not os.path.lexists(tmp_path / "link")
    assert (tmp_path / "real" / "keep").read_text() == "x"


@pytest.mark.parametrize(
    ("stored", "given"),
    [
        ("\\\\?\\C:\\Users\\me\\homes\\h.0123456789ab", "C:\\Users\\me\\homes\\h.0123456789ab"),
        ("\\\\?\\UNC\\server\\share\\homes", "\\\\server\\share\\homes"),
        ("C:\\plain", "C:\\plain"),
    ],
)
def test_readlink_drops_the_extended_prefix_of_a_junction(monkeypatch: pytest.MonkeyPatch, stored: str, given: str) -> None:
    with monkeypatch.context() as m:
        m.setattr(os, "readlink", lambda path: stored)
        m.setattr(sys, "platform", "win32")
        assert OsFs().readlink("x") == given


def test_readdir_sorted_and_errors(tmp_path: Path, fs: OsFs) -> None:
    for n in ("b", "a", ".claude-x"):
        (tmp_path / n).write_text("")
    assert fs.readdir(str(tmp_path)) == [".claude-x", "a", "b"]
    with pytest.raises(FsError) as err:
        fs.readdir(str(tmp_path / "a"))
    assert err.value.code == "ENOTDIR"


def test_read_file_nofollow(tmp_path: Path, fs: OsFs) -> None:
    (tmp_path / "f").write_text("hello")
    _link_file(tmp_path / "f", tmp_path / "l")
    assert fs.read_file(str(tmp_path / "l")) == b"hello"
    assert fs.read_file(str(tmp_path / "f"), 2, nofollow=True) == b"he"
    with pytest.raises(FsError) as err:  # Windows has no O_NOFOLLOW: the library looks at the link itself
        fs.read_file(str(tmp_path / "l"), nofollow=True)
    assert err.value.code == "ELOOP"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs on this platform")
def test_read_file_fifo_does_not_block(tmp_path: Path, fs: OsFs) -> None:
    os.mkfifo(tmp_path / "fifo")
    # in a process of its own, so that a read that blocks fails here and does not stop the tests
    program = "import sys\nfrom claude_code_multi_account import OsFs\nassert OsFs().read_file(sys.argv[1], 16) == b''\n"
    subprocess.run([sys.executable, "-c", program, str(tmp_path / "fifo")], check=True, timeout=600)  # a read that blocks never ends


def test_files_are_read_and_written_byte_for_byte(tmp_path: Path, fs: OsFs) -> None:
    data = b'{"a": 1}\r\n{"b": 2}\n\x1a tail'  # Windows text mode would change the line ends and stop at Ctrl-Z
    fs.write_new(str(tmp_path / "f"), data, 0o600)
    assert (tmp_path / "f").read_bytes() == data
    assert fs.read_file(str(tmp_path / "f")) == data
    assert fs.read_file(str(tmp_path / "f"), 10) == data[:10]


def test_write_new_exclusive_and_rename(tmp_path: Path, fs: OsFs) -> None:
    p = str(tmp_path / "x.tmp")
    fs.write_new(p, b"data", 0o600)
    if not WIN:  # Windows has no POSIX modes
        assert (os.stat(p).st_mode & 0o777) == 0o600
    with pytest.raises(FsError) as err:
        fs.write_new(p, b"again", 0o600)
    assert err.value.code == "EEXIST"
    fs.rename(p, str(tmp_path / "x"))
    assert (tmp_path / "x").read_bytes() == b"data"
    fs.write_new(p, b"newer", 0o600)
    fs.rename(p, str(tmp_path / "x"))  # replaces
    assert (tmp_path / "x").read_bytes() == b"newer"


def test_realpath_follows_links(tmp_path: Path, fs: OsFs) -> None:
    (tmp_path / "d").mkdir()
    _link_dir(fs, tmp_path / "d", tmp_path / "l")
    assert fs.realpath(str(tmp_path / "l")) == os.path.realpath(tmp_path / "d")


@posix_only
def test_realpath_reports_loops(tmp_path: Path, fs: OsFs) -> None:  # Windows has no ELOOP to report
    os.symlink(tmp_path / "b", tmp_path / "a")
    os.symlink(tmp_path / "a", tmp_path / "b")
    with pytest.raises(FsError) as err:
        fs.realpath(str(tmp_path / "a"))
    assert err.value.code == "ELOOP"


def test_library_on_real_tree(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / ".claude-work").mkdir(parents=True)
    (home / ".claude-work" / ".claude.json").write_text("{}")  # Claude Code has run on it
    (home / ".claude.json").write_text("{}")
    (home / "proj").mkdir()
    (home / "proj" / ".claude-code-multi-account").write_text("work\n")
    platform = platform_name()
    inp = Inputs(env={}, cwd=str(home / "proj"), home=str(home), platform=platform, fs=OsFs(), case_insensitive=platform != "linux")
    res = resolve(inp, ResolveOptions(ceiling_dirs=[str(tmp_path)]))
    assert (res.account, res.source) == ("work", "marker-file")
    assert [a.name for a in list_accounts(inp).accounts] == ["default", "work"]
    assert parse_marker(OsFs(), str(home / "proj" / ".claude-code-multi-account")).name == "work"


def test_from_process_uses_real_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    inp = from_process({"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)})  # the home variable is per platform
    assert inp.cwd == os.path.realpath(tmp_path)
    assert inp.home == str(tmp_path)
