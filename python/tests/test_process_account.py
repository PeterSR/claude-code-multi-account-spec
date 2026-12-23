"""The real process table with the environment of a process, and `account_of_process` on processes that run."""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from claude_code_multi_account import Inputs, account_of_process, from_process
from claude_code_multi_account.process import OsProcessTable, parse_proc_environ

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs /proc")

A = "11111111-1111-4111-8111-111111111111"
SESSION = "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"


def test_parse_environ() -> None:
    assert parse_proc_environ(b"A=1\0B=x=y\0C=\0\0junk\0=nameless\0") == {"A": "1", "B": "x=y", "C": ""}
    assert parse_proc_environ(b"A=1\0A=1\0") == {"A": "1"}
    assert parse_proc_environ(b"A=1\0A=2\0") is None
    assert parse_proc_environ(b"") is None
    assert parse_proc_environ(b"A=\xff\0") == {"A": os.fsdecode(b"\xff")}


@pytest.fixture
def start() -> Iterator[object]:
    """Starts a process that waits, and stops those it started."""
    started: list[subprocess.Popen[bytes]] = []
    sleep = shutil.which("sleep")
    assert sleep is not None

    def run(env: dict[str, str]) -> subprocess.Popen[bytes]:
        started.append(subprocess.Popen([sleep, "60"], env=env))
        # `Popen` can return before the kernel has set the environment of the new program up
        environ, deadline = Path(f"/proc/{started[-1].pid}/environ"), time.monotonic() + 10
        while environ.parent.parent.is_dir() and not environ.read_bytes():
            assert time.monotonic() < deadline
            time.sleep(0.001)
        return started[-1]

    yield run
    for process in started:
        process.kill()
        process.wait()


@linux
def test_environment_of_a_process(start) -> None:  # type: ignore[no-untyped-def]
    table = OsProcessTable("linux")
    env = {"HOME": "/nowhere", "ODD": os.fsdecode(b"a\xff\nb"), "EMPTY": ""}
    child = start(env)
    assert table.environ(child.pid) == env
    assert table.environ(2**22 + 12345) is None
    assert OsProcessTable("darwin").environ(child.pid) is None
    if os.getuid() != 0:
        assert table.environ(1) is None  # of another user
    child.kill()
    # ended and not yet collected: it is still there, and has no environment
    deadline = time.monotonic() + 10
    while Path(f"/proc/{child.pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z":
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert table.environ(child.pid) is None


def _config(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": A, "organizationUuid": A}}))


def _record(inp: Inputs, directory: Path, pid: int, **change: str) -> Path:
    info = inp.processes.lookup(pid)
    assert info is not None and info.proc_start
    record = {"pid": pid, "sessionId": SESSION, "procStart": info.proc_start, "pidDomain": inp.caller_pid_domain, **change}
    (directory / "sessions").mkdir(exist_ok=True)
    path = directory / "sessions" / f"{pid}.json"
    path.write_text(json.dumps(record))
    return path


@linux
def test_account_of_a_running_process(start, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    home = tmp_path.resolve() / "home"
    default, work = home / ".claude", home / ".claude-work"
    default.mkdir(parents=True)
    (home / ".claude.json").write_text("{}")
    _config(work)
    inp = from_process({"HOME": str(home)})
    env = {"HOME": str(home), "CLAUDE_CONFIG_DIR": str(work)}

    child = start(env)
    found = account_of_process(inp, child.pid)
    assert found is not None and (found.account.name, found.session_id, found.account.overridden_by) == ("work", None, [])
    path = _record(inp, work, child.pid)
    found = account_of_process(inp, child.pid)
    assert found is not None and (found.account.name, found.session_id) == ("work", SESSION)
    # one of an older process with the same number is no record
    _record(inp, work, child.pid, procStart="1")
    found = account_of_process(inp, child.pid)
    assert found is not None and found.session_id is None
    path.unlink()
    # the record and the environment do not agree
    _record(inp, default, child.pid)
    assert account_of_process(inp, child.pid) is None

    plain = start({"HOME": str(home)})
    found = account_of_process(inp, plain.pid)
    assert found is not None and found.account.name == "default"

    keyed = start({**env, "ANTHROPIC_API_KEY": "k", "CLAUDE_SECURESTORAGE_CONFIG_DIR": str(default)})
    found = account_of_process(inp, keyed.pid)
    assert found is not None and found.account.overridden_by == ["ANTHROPIC_API_KEY", "CLAUDE_SECURESTORAGE_CONFIG_DIR"]
    without = account_of_process(inp, keyed.pid, logins=False)
    assert without is not None and without.account.login is None and without.account.overridden_by is None

    elsewhere = start({"HOME": str(tmp_path), "CLAUDE_CONFIG_DIR": str(work)})
    assert account_of_process(inp, elsewhere.pid) is None
    empty_home = start({"HOME": "", "CLAUDE_CONFIG_DIR": str(work)})
    assert account_of_process(inp, empty_home.pid) is None

    child.kill()
    child.wait()
    assert account_of_process(inp, child.pid) is None


def _in_root(root: str) -> Callable[[], None]:
    """Run in the child: a user namespace of its own, in which it may change its root directory."""
    uid, gid = os.getuid(), os.getgid()

    def enter() -> None:
        if ctypes.CDLL(None, use_errno=True).unshare(0x10000000) != 0:  # CLONE_NEWUSER
            raise OSError(ctypes.get_errno(), "unshare")
        for name, text in (("setgroups", "deny"), ("uid_map", f"0 {uid} 1"), ("gid_map", f"0 {gid} 1")):
            Path("/proc/self", name).write_text(text)
        os.chroot(root)

    return enter


# /usr has a `bin` and libraries of its own on most systems, so a program runs there too
@linux
@pytest.mark.parametrize("root, known", [("/", True), ("/usr", False)])
def test_a_process_with_another_root(root: str, known: bool, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    (home / ".claude").mkdir()
    (home / ".claude.json").write_text("{}")
    inp = from_process({"HOME": str(home)})
    try:
        child = subprocess.Popen(["/bin/sleep", "60"], env={"HOME": str(home)}, preexec_fn=_in_root(root))
    except (OSError, subprocess.SubprocessError) as error:
        pytest.skip(f"no chroot here: {error}")
    try:
        environ, deadline = Path(f"/proc/{child.pid}/environ"), time.monotonic() + 10
        while not environ.read_bytes():
            assert time.monotonic() < deadline
            time.sleep(0.001)
        table = OsProcessTable("linux")
        assert (table.environ(child.pid) is not None) == known
        # without the environment there is no record to go by, so there is no answer
        assert (account_of_process(inp, child.pid) is not None) == known
    finally:
        child.kill()
        child.wait()


@pytest.mark.parametrize("pid", [0, -1, True, "1"])
def test_no_pid_is_no_account(pid: object, tmp_path: Path) -> None:
    assert account_of_process(from_process({"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}), pid) is None  # type: ignore[arg-type]
