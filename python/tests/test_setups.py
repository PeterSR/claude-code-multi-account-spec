"""What the shared cases cannot show (A2, B1): real directories without permissions, FIFOs, a working directory that
is gone, a file system that goes away, long files, many entries, and that the operations which return account objects
agree with each other."""

from __future__ import annotations

import os
import random
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from claude_code_multi_account import (
    DetectedAccount,
    FixedClock,
    FsError,
    Inputs,
    LaunchEnv,
    MemoryFs,
    MultiAccountError,
    OsFs,
    SystemClock,
    account_at,
    account_of_file,
    all_sessions,
    apply_env,
    canonical_path,
    config_dir_key,
    detect,
    env,
    from_process,
    homes,
    identity,
    jsonio,
    launch_env,
    limits,
    list_accounts,
    locate_session,
    login,
    login_for,
    os_dirs,
    pick_from,
    resolve,
    select_accounts,
    sessions_for_all,
    spec_file,
    update_spec_file,
)

ROOT = hasattr(os, "getuid") and os.getuid() == 0
NOW = datetime(2026, 10, 7, 12, 0, 0, tzinfo=timezone.utc)
SPEC = ".claude-code-multi-account.json"
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="needs Linux file system behaviour")
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX links and permissions")


def machine(tmp_path: Path, *entries: str) -> Inputs:
    """A real home directory, given as pairs: `dir`, `->target` within home, or the content of a file."""
    home = tmp_path.resolve() / "home"
    home.mkdir(exist_ok=True)
    for name, content in zip(entries[::2], entries[1::2], strict=True):
        p = home / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if content == "dir":
            p.mkdir(exist_ok=True)
        elif content.startswith("->"):
            p.symlink_to(home / content[2:])
        else:
            p.write_text(content)
    return Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=SystemClock())


@pytest.fixture
def chmod() -> Iterator[Callable[[Path, int], None]]:
    """Changes permissions and puts them back, so that the temporary directory can be removed."""
    if ROOT:
        pytest.skip("root can read everything")
    changed: list[Path] = []

    def change(path: Path, mode: int) -> None:
        changed.append(path)
        path.chmod(mode)

    yield change
    for path in reversed(changed):
        path.chmod(0o755)


def code_of(fn: Callable[[], object]) -> tuple[str, str | None]:
    with pytest.raises(MultiAccountError) as err:
        fn()
    return err.value.code, err.value.path


@posix_only
def test_a_directory_without_permissions(tmp_path: Path, chmod: Callable[[Path, int], None]) -> None:
    inp = machine(tmp_path, ".claude.json", "{}", ".claude-mem", "dir", ".claude-work/.claude.json", "{}")
    chmod(Path(inp.home, ".claude-mem"), 0)
    d = detect(inp)
    assert [a.name for a in d.accounts] == ["default", "work"]
    assert [(a.name, a.state) for a in d.unavailable] == [("mem", "unreadable")]
    assert not d.complete
    assert resolve(inp).account == "default"
    change = launch_env(inp)
    assert change.set == {}
    assert [w.code for w in change.warnings] == ["ACCOUNT_UNAVAILABLE"]


@posix_only
def test_a_home_without_permissions(tmp_path: Path, chmod: Callable[[Path, int], None]) -> None:
    inp = machine(tmp_path, ".claude.json", "{}")
    inp = Inputs(env={}, cwd="/", home=inp.home, platform="linux", fs=OsFs(), clock=SystemClock())
    chmod(Path(inp.home), 0)
    assert code_of(lambda: detect(inp))[0] == "IO_ERROR"
    assert code_of(lambda: launch_env(inp))[0] == "IO_ERROR"


@posix_only
def test_a_home_that_can_be_entered_and_not_listed(tmp_path: Path, chmod: Callable[[Path, int], None]) -> None:
    inp = machine(tmp_path, ".claude.json", "{}", ".claude", "dir", ".claude-work/.claude.json", "{}")
    chmod(Path(inp.home), 0o311)
    d = detect(inp)
    assert [a.name for a in d.accounts] == ["default"] and d.current is not None and not d.complete
    assert [(w.code, w.path) for w in d.warnings] == [("LISTING_FAILED", inp.home)]
    for fn in (lambda: select_accounts(inp), lambda: homes(inp), lambda: sessions_for_all(inp, inp.home),
               lambda: locate_session(inp, "0f4c0b58-0a03-401c-bdec-4f22229f8208")):
        assert code_of(fn) == ("IO_ERROR", inp.home)
    listed = list_accounts(inp)
    assert len(listed.accounts) == 1 and len(listed.warnings) == 1
    at = account_at(inp, Path(inp.home, ".claude"))
    assert at.name == "default" and len(at.launch_env.unset) == 3
    # nothing can be said about a name that was not listed, and default is always found
    assert code_of(lambda: login(inp, "work")) == ("IO_ERROR", inp.home)
    assert login(inp, "default") is None


@posix_only
def test_dangling_links(tmp_path: Path) -> None:
    inp = machine(tmp_path, ".claude", "->gone/default", ".claude-work", "->gone/work", ".claude-loop", "->.claude-loop")
    d = detect(inp)
    assert d.accounts == [] and d.current is None
    # `gone` is missing, so nobody can tell whether the accounts in it were deleted or are out of reach
    assert [(a.name, a.state) for a in d.unavailable] == [("default", "unreadable"), ("loop", "unreadable"), ("work", "unreadable")]
    assert d.unavailable[2].key == str(Path(inp.home, "gone", "work"))


@linux_only
def test_a_deleted_working_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = Path(machine(tmp_path, ".claude.json", "{}").home)
    gone = home / "gone"
    gone.mkdir()
    for name in ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MULTI_ACCOUNT", "CLAUDE_CODE_MULTI_ACCOUNT_SOURCE", "XDG_DATA_HOME", "XDG_STATE_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(gone)
    gone.rmdir()
    inp = from_process()
    assert inp.cwd is None
    assert detect(inp).current is not None
    assert launch_env(inp).set == {}
    (home / ".claude-work").mkdir()
    (home / ".claude-work" / ".claude.json").write_text("{}")
    assert code_of(lambda: launch_env(inp))[0] == "CWD_UNAVAILABLE"


@posix_only
def test_config_dir_key(tmp_path: Path, chmod: Callable[[Path, int], None]) -> None:
    inp = machine(tmp_path, "real/.claude.json", "{}", ".claude-work", "->real", ".claude-gone", "->mnt/x",
                  "closed/in", "dir", "loop", "->loop", "chain", "->.claude-work")
    home = Path(inp.home)
    chmod(home / "closed", 0)
    for given, want in {
        ".claude-work": "real", "real/": "real", ".claude-gone": "mnt/x", "none/x": "none/x", ".claude-work/x": "real/x",
        "closed/in": "closed/in", "chain/x/y": "real/x/y", "loop": "loop", ".claude-gone/deeper": "mnt/x/deeper",
    }.items():
        assert config_dir_key(inp, str(home) + "/" + given) == str(home / want), given
    assert config_dir_key(inp, home / "real") == str(home / "real")  # a path object
    assert config_dir_key(inp, str(home) + "/x" * 5000) == str(home) + "/x" * 5000  # any depth
    assert config_dir_key(inp, str(home / "nul\0byte")).endswith("nul\0byte")
    assert code_of(lambda: config_dir_key(inp, "relative"))[0] == "INVALID_ENTRY"
    linked = tmp_path.resolve() / "linked-home"
    linked.symlink_to(home)
    other = Inputs(env={}, cwd=str(linked), home=str(linked), platform="linux", fs=OsFs(), clock=SystemClock())
    assert detect(other).accounts[0].key == str(home / "real")


@posix_only
def test_a_fifo_never_blocks(tmp_path: Path) -> None:
    inp = machine(tmp_path, ".claude", "dir", ".claude-work", "dir")
    for p in (".claude.json", ".claude-work/.claude.json", f".claude-work/{SPEC}", ".claude/settings.json", ".claude-pipe",
              ".claude/.credentials.json"):
        os.mkfifo(Path(inp.home, p), 0o600)
    # in a process of its own, so that a FIFO that is read cannot stop the tests
    program = (
        "import sys\n"
        "from claude_code_multi_account import *\n"
        "inp = Inputs(env={}, cwd=sys.argv[1], home=sys.argv[1], platform='linux', fs=OsFs(), clock=SystemClock())\n"
        "d = detect(inp)\n"
        "assert len(d.accounts) == 2, d\n"
        "for a in d.accounts:\n"
        "    login(inp, a); identity(inp, a); usage(inp, a); credentials(inp, a); limits(inp, a)\n"
        "for fn in (lambda: launch_env(inp), lambda: list_accounts(inp), lambda: homes(inp), lambda: spec_file(inp, 'work')):\n"
        "    try:\n"
        "        fn()\n"
        "    except MultiAccountError:\n"
        "        pass\n"
    )
    # one that is read never ends: the generous limit is for a slow machine
    subprocess.run([sys.executable, "-c", program, inp.home], check=True, timeout=600)


@posix_only
def test_a_long_json_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert jsonio.MAX_JSON_BYTES == 64 << 20
    inp = machine(tmp_path, ".claude-work/.claude.json", "{}")
    spec = Path(inp.home, ".claude-work", SPEC)
    spec.write_text('{"version":1}')
    os.truncate(spec, 1 << 40)  # sparse, and far more than could be read
    assert code_of(lambda: spec_file(inp, "work"))[0] == "SPEC_FILE_INVALID"

    limit = 4096
    monkeypatch.setattr(jsonio, "MAX_JSON_BYTES", limit)
    config = Path(inp.home, ".claude-work", ".claude.json")
    signed_in = '{"oauthAccount":{"accountUuid":"a","organizationUuid":"o"}}'
    for size in (limit, limit + 1):
        config.write_text(signed_in + " " * (size - len(signed_in)))
        assert (login(inp, "work") is not None) == (size == limit)
    spec.write_text('{"version":1}')
    assert code_of(lambda: update_spec_file(inp, "work", {"label": "x" * limit}))[0] == "INVALID_ENTRY"
    assert spec.read_text() == '{"version":1}'


@posix_only
def test_warnings_are_in_order(tmp_path: Path) -> None:
    inp = machine(
        tmp_path, ".claude.json", "{}", ".claude-b.b/.claude.json", "{}", ".claude-a.a/.claude.json", "{}",
        ".claude-note", "x", ".claude-zz/.claude.json", "{}", ".claude-zz/settings.json", '{"env":{"CLAUDE_CONFIG_DIR":"/x"}}',
    )
    want = [("NAME_NOT_USABLE", ".claude-a.a"), ("NAME_NOT_USABLE", ".claude-b.b"), ("NOT_A_DIRECTORY", ".claude-note"),
            ("CONFIG_DIR_REDIRECTED", "settings.json")]
    assert [(w.code, Path(w.path or "-").name) for w in detect(inp).warnings] == want
    assert [(w.code, Path(w.path or "-").name) for w in list_accounts(inp).warnings] == want[:3]


def _snapshot(root: Path) -> list[tuple[str, int, int, int]]:
    out = []
    for p in sorted([root, *root.rglob("*")]):
        st = p.lstat()
        out.append((str(p), st.st_mode, st.st_size, st.st_mtime_ns))
    return out


@posix_only
def test_reads_never_write(tmp_path: Path) -> None:
    # only ~/.claude.json: a write would have to make ~/.claude, a read must not
    inp = machine(tmp_path, ".claude.json", "{}", ".claude-work/.claude.json", "{}", "proj", "dir")
    before = _snapshot(tmp_path)
    d = detect(inp)
    for a in d.accounts:
        account_at(inp, a.config_dir)
        login(inp, a)
        identity(inp, a)
        limits(inp, a)
    for name in ("default", "work"):
        limits(inp, name)
        login(inp, name)
    launch_env(inp)
    list_accounts(inp)
    homes(inp)
    select_accounts(inp)
    pick_from(inp, ["default", "work"])
    sessions_for_all(inp, inp.home)
    assert _snapshot(tmp_path) == before


def test_apply_env() -> None:
    env = {"B": "2", "A": "1", "": "odd", "D": "x=y"}
    got = apply_env(env, LaunchEnv({"D": "4", "C": "3"}, ["A"]), "linux")
    assert got == {"B": "2", "": "odd", "D": "4", "C": "3"}
    assert env == {"B": "2", "A": "1", "": "odd", "D": "x=y"} and got is not env
    win = apply_env({"=C:": "C:\\x", "Path": "p", "claude_config_dir": "y"}, LaunchEnv({}, ["CLAUDE_CONFIG_DIR"]), "win32")
    assert win == {"=C:": "C:\\x", "Path": "p"}
    assert apply_env({"a": "1"}, LaunchEnv({}, ["A"]), "linux") == {"a": "1"}
    # the process's own environment is a mapping that a new process can be given
    assert apply_env(os.environ, LaunchEnv({"ADDED": "1"}, []))["ADDED"] == "1"
    assert "ADDED" not in os.environ


def test_no_account_given(tmp_path: Path) -> None:
    inp = Inputs(env={}, cwd="/home/p", home="/home/p", platform="linux", fs=_memory({"/home/p": {"type": "dir"}}), clock=FixedClock(NOW))
    assert login_for(inp, None) is None and login(inp, None) is None and identity(inp, None) is None
    assert code_of(lambda: limits(inp, None))[0] == "ACCOUNT_NOT_FOUND"
    with pytest.raises(TypeError):
        login(inp, 3)  # type: ignore[arg-type]


def test_not_found_names_the_config_dir() -> None:
    inp = Inputs(env={"CLAUDE_CONFIG_DIR": "/srv/gone"}, cwd="/home/p", home="/home/p", platform="linux",
                 fs=_memory({"/home/p": {"type": "dir"}}))
    with pytest.raises(MultiAccountError, match="/srv/gone"):
        detect(inp)


def _memory(entries: dict[str, dict[str, Any]], platform: str = "linux", case_insensitive: bool = False) -> MemoryFs:
    return MemoryFs(entries, platform=platform, case_insensitive=case_insensitive, now=NOW)


class _Failing(MemoryFs):
    """A file system where call number `left` and all later ones fail, as when a drive goes away, and where writing
    is a mistake."""

    left = 0
    code = "EIO"
    written: list[str] = []

    def _next(self, path: str) -> None:
        self.left -= 1
        if self.left < 0:
            raise FsError(self.code, path)

    def lstat(self, path: str) -> Any:
        self._next(path)
        return super().lstat(path)

    def stat(self, path: str) -> Any:
        self._next(path)
        return super().stat(path)

    def readlink(self, path: str) -> str:
        self._next(path)
        return super().readlink(path)

    def readdir(self, path: str) -> list[str]:
        self._next(path)
        return super().readdir(path)

    def realpath(self, path: str) -> str:
        self._next(path)
        return super().realpath(path)

    def read_file(self, path: str, cap: int | None = None, *, nofollow: bool = False) -> bytes:
        self._next(path)
        return super().read_file(path, cap, nofollow=nofollow)

    def mkdir(self, path: str, mode: int) -> None:
        self.written.append(path)

    def write_new(self, path: str, data: bytes, mode: int) -> None:
        self.written.append(path)

    def rename(self, src: str, dst: str) -> None:
        self.written.append(src)

    def rmdir(self, path: str) -> None:
        self.written.append(path)

    def unlink(self, path: str) -> None:
        self.written.append(path)

    def symlink(self, target: str, path: str, kind: str) -> None:
        self.written.append(path)


def test_a_file_system_that_goes_away() -> None:
    """Wherever it goes away, a read gives a result or an error of the library, and writes nothing."""
    managed = "/home/p/.local/share/claude-code-multi-account/homes/"
    entries: dict[str, dict[str, Any]] = {
        "/home/p/.claude": {"type": "symlink", "target": "/home/p/.claude-work"},
        "/home/p/.claude.json": {"type": "file"},
        f"/home/p/.claude-work/{SPEC}": {"type": "file"},
        "/home/p/.claude-job": {"type": "symlink", "target": managed + "h.aaaaaaaaaaaa"},
        "/home/p/.claude-clientA/.claude.json": {"type": "file"},
        "/home/p/.claude-gone": {"type": "symlink", "target": "/mnt/x"},
        managed + "h.aaaaaaaaaaaa/.claude.json": {"type": "file"},
        managed + "h.bbbbbbbbbbbb/settings.json": {"type": "file"},
        "/home/p/proj/.claude-code-multi-account": {"type": "dir"},
        managed + "h.aaaaaaaaaaaa/projects": {"type": "symlink", "target": "/srv/p"},
        "/srv/p/-p/s.jsonl": {"type": "file"},
    }
    envs: list[dict[str, str]] = [{}, {"CLAUDE_CONFIG_DIR": "/home/p/.claude-job"}, {"CLAUDE_CONFIG_DIR": "/home/p/.claude"},
                                  {"CLAUDE_CODE_MULTI_ACCOUNT": "work"}]
    for environ in envs:
        for code in ("ENOENT", "EACCES", "EIO", "ELOOP"):
            n = 0
            while True:
                fs = _Failing(entries, platform="linux", case_insensitive=False, now=NOW)
                fs.code, fs.written = code, []
                inp = Inputs(env=environ, cwd="/home/p/proj", home="/home/p", platform="linux", fs=fs, clock=FixedClock(NOW))
                longest = 0
                operations: list[Callable[[], object]] = [
                    lambda: detect(inp), lambda: launch_env(inp), lambda: account_at(inp, "/home/p/.claude-job"),
                    lambda: config_dir_key(inp, "/home/p/.claude-job/x"), lambda: list_accounts(inp), lambda: homes(inp),
                    lambda: all_sessions(inp), lambda: account_of_file(inp, "/home/p/.claude-job/projects/-p/s.jsonl"),
                ]
                for op in operations:
                    fs.left = n
                    try:
                        op()
                    except MultiAccountError:
                        pass
                    longest = max(longest, n - fs.left)
                assert fs.written == []
                if longest <= n:
                    break  # nothing failed
                n += 1


def test_every_operation_describes_a_directory_the_same() -> None:
    """Machines from combinations of what can be at a few paths: `detect`, `select_accounts` and `account_at` agree
    on each, and `~/.claude` is only exported when this process has it so."""
    kinds: set[str] = set()
    for platform in ("linux", "darwin", "win32"):
        kinds |= _one_description(platform)
    assert kinds == {"default", "plain", "managed", "custom"}


def _one_description(platform: str) -> set[str]:
    win = platform == "win32"
    sep = "\\" if win else "/"
    h, root = ("C:\\Users\\p", "C:\\") if win else ("/home/p", "/")
    ci = platform != "linux"

    def join(*parts: str) -> str:
        return sep.join([parts[0].rstrip(sep), *parts[1:]])

    base = Inputs(env={}, cwd=h, home=h, platform=platform, fs=_memory({h: {"type": "dir"}}, platform, ci),
                  case_insensitive=ci, clock=FixedClock(NOW))
    data = os_dirs(base).data
    home, managed = join(h, ".claude"), join(data, "homes")
    aa, work = join(managed, "h.aaaaaaaaaaaa"), join(h, ".claude-work")
    cc, x = join(root, "srv", "cc"), join(root, "mnt", "x")
    file: dict[str, Any] = {"type": "file"}
    directory: dict[str, Any] = {"type": "dir"}
    closed: dict[str, Any] = {"type": "dir", "unreadable": True}

    def link(to: str) -> dict[str, Any]:
        return {"type": "junction" if win else "symlink", "target": to}

    def file_link(*to: str) -> dict[str, Any]:
        return {"type": "symlink", "target": join(*to)}

    choices: list[tuple[str, list[dict[str, Any] | None]]] = [
        (home, [None, directory, link(work), link(aa), link(x), closed]),
        (join(h, ".claude.json"), [None, file, file_link(work, ".claude.json"), file_link(aa, ".claude.json")]),
        (work, [None, directory, link(aa), link(x), link(cc), closed]),
        (join(h, ".claude-abc"), [None, link(work), link(cc)]),
        (aa, [None, directory, closed]),
        (join(managed, "h.bbbbbbbbbbbb"), [None, link(x)]),
        (join(cc, ".claude.json"), [file]),
        (join(h, ".claude-Big", ".claude.json"), [file]),
    ]
    if platform == "darwin":
        choices.append((join(data, "aliases", "job"), [None, {"type": "file", "content": "h.aaaaaaaaaaaa"}]))
    paths = [home, work, join(h, ".claude-abc"), join(h, ".claude-Big"), join(h, ".claude-none"), aa, cc, x]
    machines = 1
    for _, entries in choices:
        machines *= len(entries)
    run = random.Random(1).sample(range(machines), machines if os.environ.get("MULTIACCOUNT_LONG") else 80)
    kinds: set[str] = set()
    for m in run:
        files: dict[str, dict[str, Any]] = {h: directory}
        n = m
        for path, entries in choices:
            entry = entries[n % len(entries)]
            if entry is not None:
                files[path] = entry
            n //= len(entries)
        if files.get(work) is directory and m % 2 == 0:
            files[join(work, ".claude.json")] = file
        fs = _memory(files, platform, ci)
        for value in ("", home, work, cc):
            inp = Inputs(env={"CLAUDE_CONFIG_DIR": value}, cwd=h, home=h, platform=platform, fs=fs, case_insensitive=ci,
                         clock=FixedClock(NOW))
            where = f"{platform} CLAUDE_CONFIG_DIR={value!r} {files}"
            try:
                d = detect(inp)
            except MultiAccountError as e:
                assert e.code == "CLAUDE_NOT_FOUND", where
                continue

            def exported(a: DetectedAccount) -> None:
                assert not (a.launch_env.set.get("CLAUDE_CONFIG_DIR") == home and value != home), (where, a)

            listed = select_accounts(inp)
            assert listed == d.accounts[: len(listed)], where
            keys: set[str] = set()
            labels: set[str] = set()
            for a in d.accounts:
                kinds.add(a.kind)
                assert a.key not in keys, (where, d.accounts)
                keys.add(a.key)
                assert a.label and a.label not in labels and (a.name is None or a.label == a.name), (where, d.accounts)
                labels.add(a.label)
                assert a.projects_dir == config_dir_key(inp, a.config_dir + sep + "projects"), (where, a)
                assert a.overridden_by is not None, (where, a)
                exported(a)
                want = account_at(inp, a.config_dir)
                for path in (sep.join([a.config_dir, "projects", "-p", "s.jsonl"]),
                             sep.join([a.projects_dir, "-p", "s.jsonl"]), sep.join([a.config_dir, "x"])):
                    for earlier in (None, d):
                        assert account_of_file(inp, path, detected=earlier) == want, (where, path, want)
                quiet = account_of_file(inp, a.projects_dir, logins=False, detected=d)
                assert quiet is not None and quiet.login is None and quiet.overridden_by is None, (where, quiet)
                for path in dict.fromkeys([a.config_dir, a.key]):
                    assert replace(account_at(inp, path), state=None) == a, (where, path)
                for name in a.aliases:
                    assert select_accounts(inp, [name]) == [a], (where, name)
            for one in (d.current, d.default):
                if one is not None:
                    listed_as = [(a.key, a.label) for a in d.accounts] + [(u.key, u.label) for u in d.unavailable]
                    assert (one.key, one.label) in listed_as, (where, one, d)
            for u in d.unavailable:
                got = account_at(inp, u.config_dir)
                assert got.key == u.key, (where, u)
                assert u.key in keys or got.name == u.name or got.name in ("work", "abc", "job"), (where, u, got)
            if d.complete:
                assert not d.unavailable and all(w.code != "CONFIG_DIR_MISSING" for w in d.warnings), (where, d)
            for path in paths:
                exported(account_at(inp, path))
    return kinds


_LOOKS = ("lstat", "stat", "readlink", "readdir", "realpath", "read_file", "open_read")


def _counting(entries: dict[str, dict[str, Any]]) -> tuple[Inputs, Counter[str], Counter[str]]:
    """A file system that counts the calls that only look, and which files are opened."""
    fs = _memory(entries)
    calls: Counter[str] = Counter()
    opened: Counter[str] = Counter()

    def wrap(name: str, real: Callable[..., Any]) -> Callable[..., Any]:
        def call(path: str, *args: Any, **kwargs: Any) -> Any:
            calls[name] += 1
            if name == "read_file":
                opened[path] += 1
            return real(path, *args, **kwargs)

        return call

    for name in _LOOKS:
        setattr(fs, name, wrap(name, getattr(fs, name)))
    return Inputs(env={}, cwd="/home/p", home="/home/p", platform="linux", fs=fs, clock=FixedClock(NOW)), calls, opened


@pytest.mark.parametrize("named", [False, True])
def test_many_other_entries(named: bool) -> None:
    """The work for a home directory with many directories grows with their number and not with its square: every one
    more costs the same. Time is not measured, since it says more about the machine that runs this."""

    def calls(n: int, operation: Callable[[Inputs], int]) -> int:
        entries: dict[str, dict[str, Any]] = {"/home/p/.claude.json": {"type": "file", "content": "{}"}}
        for i in range(n):
            directory = f"/home/p/.claude-n{i}" if named else f"/home/p/.claude-Client{i}"
            entries[directory + "/.claude.json"] = {"type": "file", "content": "{}"}
            entries[directory + "/projects/-x/s.jsonl"] = {"type": "file"}
        inp, counted, _ = _counting(entries)
        assert operation(inp) == n
        return sum(counted.values())

    operations: dict[str, Callable[[Inputs], int]] = {
        "detect": lambda inp: len(detect(inp).accounts) - 1,
        "all_sessions": lambda inp: len(all_sessions(inp).sessions),
    }
    if named:
        operations["list_accounts"] = lambda inp: len(list_accounts(inp).accounts) - 1
    for name, operation in operations.items():
        a, b, c = (calls(n, operation) for n in (20, 40, 80))
        assert c - b == 2 * (b - a) and b - a <= 20 * 40, (name, a, b, c)


def test_read_once() -> None:
    """Settings are read once for each account, and `all_sessions` opens nothing that holds a conversation."""
    file: dict[str, Any] = {"type": "file", "content": "{}"}
    inp, _, opened = _counting({
        p: file for p in ("/home/p/.claude.json", "/home/p/.claude/settings.json", "/home/p/.claude-work/settings.json",
                          "/home/p/.claude-work/.claude.json", "/home/p/.claude-work/projects/-x/s.jsonl")
    })
    detect(inp)
    for directory in ("/home/p/.claude", "/home/p/.claude-work"):
        assert opened[directory + "/settings.json"] == 1, opened
    opened.clear()
    found = all_sessions(inp)
    assert len(found.sessions) == 1 and not found.unread and not opened, (found, opened)
    detect(inp, logins=False)
    assert not opened


@posix_only
def test_names_that_are_not_text(tmp_path: Path) -> None:
    inp = machine(tmp_path, ".claude.json", "{}", ".claude/settings.json",
                  '{"env":{"CLAUDE_CONFIG_DIR":"/\\ud800"},"apiKeyHelper":"\\u0000"}')
    try:
        os.mkdir(os.fsencode(inp.home) + b"/.claude-\xff")
        with open(os.fsencode(inp.home) + b"/.claude-\xff/.claude.json", "wb") as f:
            f.write(b"{}")
    except OSError:
        pytest.skip("the file system takes only UTF-8 names")
    d = detect(inp)
    assert [a.name for a in d.accounts] == ["default"]
    for a in d.accounts:
        assert replace(account_at(inp, a.config_dir), state=None) == a
    launch_env(inp)
    list_accounts(inp)
    homes(inp)


@posix_only
def test_the_example_for_a_standard_setup(tmp_path: Path) -> None:
    home = Path(machine(tmp_path, ".claude.json", "{}", ".claude", "dir").home)
    claude = tmp_path / "bin" / "claude"
    claude.parent.mkdir()
    claude.write_text('#!/bin/sh\necho "dir=${CLAUDE_CONFIG_DIR-unset} other=$OTHER args=$*"\n')
    claude.chmod(0o755)
    example = Path(__file__).parents[1] / "examples" / "standard_setup.py"
    env = {"HOME": str(home), "PATH": f"{claude.parent}{os.pathsep}/usr/bin:/bin", "OTHER": "kept", "PYTHONPATH": os.pathsep.join(sys.path)}
    done = subprocess.run([sys.executable, str(example), "-p", "hi"], env=env, cwd=home, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "dir=unset other=kept args=-p hi\n"


@posix_only
def test_a_data_directory_behind_a_dead_link_or_closed_alias_files(tmp_path: Path, chmod: Callable[[Path, int], None]) -> None:
    inp = machine(tmp_path, ".claude.json", "{}", "data", "->mnt/data")
    env = {"XDG_DATA_HOME": str(Path(inp.home, "data"))}
    away = Inputs(env=env, cwd=inp.home, home=inp.home, platform="linux", fs=OsFs(), clock=SystemClock())
    d = detect(away)
    assert not d.complete and [w.code for w in d.warnings] == ["LISTING_FAILED"]
    assert code_of(lambda: login(away, "h.aaaaaaaaaaaa"))[0] == "IO_ERROR"

    aliases = Path(inp.home, ".local", "share", "claude-code-multi-account", "aliases")
    aliases.mkdir(parents=True)
    (aliases / "job").write_text("h.aaaaaaaaaaaa")
    mac = Inputs(env={}, cwd=inp.home, home=inp.home, platform="darwin", fs=OsFs(), clock=SystemClock())
    chmod(aliases, 0o600)  # listed, and no file in it can be reached
    d = detect(mac)
    assert not d.complete and [(w.code, w.path) for w in d.warnings] == [("LISTING_FAILED", str(aliases))]
    assert resolve(mac).account == "default"
    assert code_of(lambda: login(mac, "job")) == ("IO_ERROR", str(aliases))


def test_login_warnings_carry_the_file_that_says_it() -> None:
    """The runners compare warnings by code only."""
    signed_in = '{"oauthAccount":{"accountUuid":"other","organizationUuid":"o"}}'
    fs = _memory({
        f"/home/p/.claude-a/{SPEC}": {"type": "file", "content": '{"version":1}'},
        "/home/p/.claude-b/.claude.json": {"type": "file", "content": signed_in},
        f"/home/p/.claude-b/{SPEC}": {"type": "file", "content": '{"version":1,"login":{"accountUuid":"a","organizationUuid":"o"}}'},
        f"/home/p/.claude-c/{SPEC}": {"type": "file", "content": '{"version":1,"login":{"accountUuid":"a","organizationUuid":"o"}}'},
        "/home/p/.claude-c/.claude.json": {"type": "file", "content": "not JSON"},
        "/home/p/proj/.claude-code-multi-account": {"type": "file", "content": "a,b,c\n"},
    })
    inp = Inputs(env={}, cwd="/home/p/proj", home="/home/p", platform="linux", fs=fs, clock=FixedClock(NOW))
    mismatch = ("LOGIN_MISMATCH", f"/home/p/.claude-b/{SPEC}")
    unknown = ("LOGIN_UNKNOWN", "/home/p/.claude-c/.claude.json")
    assert [(w.code, w.path) for w in resolve(inp).warnings] == [mismatch, unknown]  # by path
    assert [(w.code, w.path) for w in resolve(replace(inp, env={"CLAUDE_CODE_MULTI_ACCOUNT": "b"}, cwd="/")).warnings if w.code != "ENV_NOT_APPLIED"] == [mismatch]
    by_dir = resolve(replace(inp, env={"CLAUDE_CONFIG_DIR": "/home/p/.claude-c"}, cwd="/"))
    assert [(w.code, w.path) for w in by_dir.warnings] == [unknown]


def test_the_config_dir_of_default_is_in_nfc() -> None:
    home = "/home/e\u0301"
    inp = Inputs(env={}, cwd="/", home=home, platform="linux", fs=_memory({home + "/.keep": {"type": "file"}, "/home/\u00e9/.claude": {"type": "dir"}}), clock=FixedClock(NOW))
    want = "/home/\u00e9/.claude"
    assert canonical_path(home, "default", "linux") == want
    assert "CLAUDE_CONFIG_DIR" not in env(inp, "default").set
    assert detect(inp).accounts[0].config_dir == want
    assert resolve(inp).config_dir == want


def test_the_error_for_a_dead_link_on_the_way_names_the_link() -> None:
    fs = _memory({"/home/p": {"type": "dir"}, "/data": {"type": "symlink", "target": "/mnt/gone"}})
    inp = Inputs(env={"XDG_DATA_HOME": "/data/x"}, cwd="/home/p", home="/home/p", platform="linux", fs=fs)
    with pytest.raises(MultiAccountError, match="the link /data on the way leads nowhere") as err:
        homes(inp)
    assert (err.value.code, err.value.path) == ("IO_ERROR", "/data/x/claude-code-multi-account/homes")
