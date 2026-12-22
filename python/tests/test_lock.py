"""Looking again under the lock (A3), and what a change does when it stops halfway."""

from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from claude_code_multi_account import (
    FixedClock,
    FsError,
    Inputs,
    LimitEntry,
    MemoryFs,
    MultiAccountError,
    OsFs,
    SystemClock,
    activate,
    add_alias,
    adopt,
    claim,
    clear_limited,
    confirm_login,
    create,
    handover_session,
    homes,
    mark_limited,
    mark_limited_for,
    os_dirs,
    remove_alias,
    rename_alias,
    resolve,
    slot,
    spec_file,
    unclaim,
    update_spec_file,
)
from test_closed import NOW
from test_swap import raised, text

HP = "/home/p"
HOMES = HP + "/.local/share/claude-code-multi-account/homes/"
HOME1, HOME2, HOME3 = HOMES + "h.000000000001", HOMES + "h.000000000002", HOMES + "h.000000000003"
SPEC = ".claude-code-multi-account.json"
UNTIL = "2030-01-01T00:00:00Z"


def uuid_of(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


def signed_in(n: int) -> dict[str, Any]:
    return text(f'{{"oauthAccount":{{"accountUuid":"{uuid_of(n)}","organizationUuid":"{uuid_of(n)}"}}}}')


def link(to: str) -> dict[str, Any]:
    return {"type": "symlink", "target": to}


def in_memory(entries: dict[str, dict[str, Any]], platform: str = "linux", home: str = HP) -> tuple[Inputs, MemoryFs]:
    mem = MemoryFs(entries, platform=platform, case_insensitive=False, now=NOW)
    return Inputs(env={}, cwd=home, home=home, platform=platform, fs=mem, clock=FixedClock(NOW)), mem


def three_homes() -> dict[str, dict[str, Any]]:
    return {
        HOME1 + "/.claude.json": signed_in(1), HOME2 + "/.claude.json": signed_in(2), HOME3 + "/.claude.json": signed_in(3),
        HP + "/.claude-work": link(HOME1), HP + "/.claude-job": link(HOME1), HP + "/.claude-two": link(HOME2),
        HP + "/.claude-three": link(HOME3),
    }


def slotted(entries: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    entries[HP + "/.claude"], entries[HP + "/.claude.json"] = link(HOME1), link(HOME1 + "/.claude.json")
    return entries


def when_locking(mem: MemoryFs, meanwhile: Callable[[], None], once: bool = True) -> list[str]:
    """Runs `meanwhile` just before a lock is taken. The result has the locks that it ran for."""
    real = mem.mkdir
    seen: list[str] = []
    busy = False

    def mkdir(path: str, mode: int) -> None:
        nonlocal busy
        if path.endswith(".lock") and not busy and not (once and seen):
            seen.append(path)
            busy = True
            try:
                meanwhile()
            finally:
                busy = False
        real(path, mode)

    mem.mkdir = mkdir  # type: ignore[method-assign]
    return seen


def left_over(mem: MemoryFs) -> list[str]:
    return [p for p in mem.dump() if p.endswith(".lock") or ".tmp." in p]


def names(inp: Inputs, directory: str) -> str:
    return next((" ".join(h.aliases) for h in homes(inp) if h.config_dir == directory), "none")


def job_to_two(inp: Inputs) -> None:
    remove_alias(inp, "job")
    add_alias(inp, "two", "job")


def spec_of(inp: Inputs, ref: str) -> str:
    return json.dumps(spec_file(inp, ref), separators=(",", ":"), sort_keys=True)


def sign_in_third(inp: Inputs) -> None:
    """Somebody else signs in at home 1."""
    path = HOME1 + "/.claude.json"
    inp.fs.unlink(path)
    inp.fs.write_new(path, signed_in(3)["content"].encode(), 0o600)


def limits_at(inp: Inputs, n: int) -> str:
    try:
        data = inp.fs.read_file(f"{os_dirs(inp).state}/limits/{uuid_of(n)}.{uuid_of(n)}.json")
    except FsError:
        return "0"
    return str(data.count(b'"window"'))


def _adopt_first() -> tuple[Any, ...]:
    def meanwhile(inp: Inputs) -> None:
        adopt(replace(inp, home_id=lambda: "h.000000000001"), "first")

    def run(inp: Inputs) -> object:
        return adopt(replace(inp, home_id=lambda: "h.000000000002"), "second")

    def check(inp: Inputs) -> str:
        s = slot(inp)
        return f"{s.state} {s.name} {inp.fs.read_file(HOME1 + '/.claude.json').decode()}"

    entries = {HP + "/.claude/projects/P/s.jsonl": text("1"), HP + "/.claude.json": signed_in(1)}
    return entries, meanwhile, run, "SLOT_STATE", check, "managed first " + signed_in(1)["content"]


def _with_a_session() -> dict[str, dict[str, Any]]:
    entries = slotted(three_homes())
    entries[HOME3 + "/sessions/12.json"] = {"type": "file", "unreadable": True}  # a session nobody can rule out
    return entries


def _confirm(inp: Inputs) -> object:
    assert confirm_login(inp, "work").login.account_uuid == uuid_of(3)
    return None


def _clear(inp: Inputs) -> object:
    # without the other thing happening yet: a file system with the same tree and no hook
    mark_limited(replace(inp, fs=inp.fs.plain), "work", LimitEntry("w", None, UNTIL))  # type: ignore[attr-defined]
    return clear_limited(inp, "work", "w")


def _limit_three_and_sign_in(inp: Inputs) -> None:
    mark_limited(inp, "three", LimitEntry("w", None, UNTIL))
    sign_in_third(inp)


def _claimed() -> dict[str, dict[str, Any]]:
    entries = three_homes()
    for home in (HOME1, HOME2):
        entries[f"{home}/{SPEC}"] = text('{"version":1,"directories":["/srv/x"]}')
    return entries


CASES: dict[str, tuple[Any, ...]] = {
    "adopt": _adopt_first(),
    "activate, with a session in the account that is in the slot by now": (
        _with_a_session(), lambda i: activate(i, "three"), lambda i: activate(i, "two"), "SESSION_LIVE",
        lambda i: str(slot(i).name), "three",
    ),
    "activate, by a name that leads elsewhere by now": (
        slotted(three_homes()), job_to_two, lambda i: activate(i, "job"), "", lambda i: i.fs.readlink(HP + "/.claude"), HOME2,
    ),
    "remove_alias, two of the last two": (
        three_homes(), lambda i: remove_alias(i, "work"), lambda i: remove_alias(i, "job"), "LAST_ALIAS",
        lambda i: names(i, HOME1), "job",
    ),
    "rename_alias, twice the same": (
        three_homes(), lambda i: rename_alias(i, "job", "one"), lambda i: rename_alias(i, "job", "other"), "ACCOUNT_NOT_FOUND",
        lambda i: names(i, HOME1), "one work",
    ),
    "add_alias": (
        three_homes(), job_to_two, lambda i: add_alias(i, "job", "new"), "",
        lambda i: names(i, HOME1) + ", " + names(i, HOME2), "work, job new two",
    ),
    "claim": (
        three_homes(), lambda i: claim(i, "two", "/srv/x"), lambda i: claim(i, "work", "/srv/x"), "CLAIM_CONFLICT",
        lambda i: spec_of(i, "work"), "null",
    ),
    "claim, by a name that leads elsewhere by now": (
        three_homes(), job_to_two, lambda i: claim(i, "job", "/srv/x"), "",
        lambda i: spec_of(i, "work") + spec_of(i, "two"), 'null{"directories":["/srv/x"],"version":1}',
    ),
    "unclaim": (
        _claimed(), job_to_two, lambda i: unclaim(i, "job", "/srv/x"), "",
        lambda i: spec_of(i, "work") + spec_of(i, "two"), '{"directories":["/srv/x"],"version":1}{"directories":[],"version":1}',
    ),
    "update_spec_file": (
        three_homes(), job_to_two, lambda i: update_spec_file(i, "job", {"label": "x"}), "",
        lambda i: spec_of(i, "work") + spec_of(i, "two"), 'null{"label":"x","version":1}',
    ),
    "confirm_login": (
        three_homes(), sign_in_third, _confirm, "", lambda i: spec_of(i, "work"),
        f'{{"login":{{"accountUuid":"{uuid_of(3)}","organizationUuid":"{uuid_of(3)}"}},"version":1}}',
    ),
    "mark_limited": (
        three_homes(), sign_in_third, lambda i: mark_limited(i, "work", LimitEntry("w", None, UNTIL)), "",
        lambda i: limits_at(i, 1) + limits_at(i, 3), "01",
    ),
    "mark_limited_for": (
        three_homes(), sign_in_third, lambda i: mark_limited_for(i, resolve_of(i, "work"), LimitEntry("w", None, UNTIL)), "",
        lambda i: limits_at(i, 1) + limits_at(i, 3), "01",
    ),
    "clear_limited": (
        three_homes(), _limit_three_and_sign_in, _clear, "",
        lambda i: limits_at(i, 1) + limits_at(i, 3), "10",
    ),
}


def resolve_of(inp: Inputs, name: str) -> Any:
    return resolve(replace(inp, env={"CLAUDE_CODE_MULTI_ACCOUNT": name}))


class Hooked:
    """The same tree as `plain`, with something that happens at a lock."""

    def __init__(self, mem: MemoryFs) -> None:
        self.plain = mem
        self.meanwhile: Callable[[], None] | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self.plain, name)

    def mkdir(self, path: str, mode: int) -> None:
        if path.endswith(".lock") and self.meanwhile is not None:
            run, self.meanwhile = self.meanwhile, None
            run()
        self.plain.mkdir(path, mode)


@pytest.mark.parametrize("name", list(CASES))
def test_looks_again_under_the_lock(name: str) -> None:
    """An operation decides on what it sees once it has the lock, not on what it saw before it waited for it."""
    entries, meanwhile, run, code, check, want = CASES[name]
    plain, mem = in_memory(dict(entries))
    fs = Hooked(mem)
    fs.meanwhile = lambda: meanwhile(plain)
    inp = replace(plain, fs=fs)
    if code:
        assert raised(lambda: run(inp)).code == code
    else:
        run(inp)
    assert fs.meanwhile is None, "no lock was taken"
    assert check(plain) == want
    assert not left_over(mem)


def test_never_the_right_lock() -> None:
    """A reference that leads to another home at every look ends as a lock that cannot be had."""
    plain, mem = in_memory(three_homes())
    fs = Hooked(mem)
    times = 0

    def meanwhile() -> None:
        nonlocal times
        times += 1
        remove_alias(plain, "job")
        add_alias(plain, ("two", "work")[(times + 1) % 2], "job")
        fs.meanwhile = meanwhile

    fs.meanwhile = meanwhile
    error = raised(lambda: claim(replace(plain, fs=fs), "job", "/srv/x"))
    assert error.code == "LOCK_BUSY" and error.path is not None and error.path.endswith(SPEC + ".lock") and times <= 20, (error, times)
    assert not left_over(mem)


@pytest.mark.skipif(os.name == "nt", reason="needs symbolic links")
def test_adopt_twice_at_once(tmp_path: Path) -> None:
    """Two that adopt at the same time: one does it, the other is told, and nothing is lost."""
    for n in range(20):
        home = tmp_path / str(n)
        (home / ".claude/projects/P").mkdir(parents=True)
        (home / ".claude/projects/P/s.jsonl").write_text("1")
        (home / ".claude.json").write_text(signed_in(1)["content"])
        inp = Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=SystemClock(), lock_wait=30)
        errors: list[BaseException | None] = [None, None]

        def one(i: int) -> None:
            try:
                adopt(inp, ("one", "two")[i])
            except BaseException as e:
                errors[i] = e

        threads = [threading.Thread(target=one, args=(i,)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert errors.count(None) == 1, errors
        # of the slot as it is now, or as it was in the middle of the other one
        assert isinstance(next(e for e in errors if e is not None), MultiAccountError), errors
        assert slot(inp).state == "managed"
        assert (home / ".claude.json").read_text() == signed_in(1)["content"]
        assert (home / ".claude/projects/P/s.jsonl").read_text() == "1"


class Breaks:
    """Fails the n-th changing operation, and with `rest` also every later one. Locks are left alone."""

    def __init__(self, mem: MemoryFs, n: int, rest: bool = False, at: Callable[[], None] | None = None) -> None:
        self.mem, self.n, self.rest, self.at, self.failed = mem, n, rest, at, False

    def __getattr__(self, name: str) -> Any:
        return getattr(self.mem, name)

    def _change(self, path: str) -> None:
        if path.endswith(".lock"):
            return
        self.n -= 1
        if self.n == 0 or (self.failed and self.rest):
            if self.at is not None and not self.failed:
                self.at()
            self.failed = True
            raise FsError("EIO", path)

    def mkdir(self, path: str, mode: int) -> None:
        self._change(path)
        self.mem.mkdir(path, mode)

    def rename(self, src: str, dst: str) -> None:
        self._change(src)
        self.mem.rename(src, dst)

    def symlink(self, target: str, path: str, kind: str) -> None:
        self._change(path)
        self.mem.symlink(target, path, kind)

    def unlink(self, path: str) -> None:
        self._change(path)
        self.mem.unlink(path)

    def rmdir(self, path: str) -> None:
        self._change(path)
        self.mem.rmdir(path)


def link_of(mem: MemoryFs, path: str) -> str:
    try:
        return mem.readlink(path)
    except FsError:
        return "nothing"


@pytest.mark.parametrize("platform", ["linux", "win32"])
@pytest.mark.parametrize("rest", [False, True])
def test_activate_that_stops(platform: str, rest: bool) -> None:
    """Activate switches both links or none, or says which one is wrong."""

    def p(s: str) -> str:
        if platform != "win32":
            return s
        return "C:" + s.replace("/.local/share/", "/AppData/Local/").replace("/", "\\")

    def to(target: str) -> dict[str, Any]:
        return {"type": "junction" if platform == "win32" else "symlink", "target": p(target)}

    l, j = p(HP + "/.claude"), p(HP + "/.claude.json")
    was = {l: p(HOME1), j: p(HOME1 + "/.claude.json")}
    for n in range(1, 100):
        inp, mem = in_memory({
            p(HOME1 + "/.claude.json"): signed_in(1), p(HOME2 + "/.claude.json"): signed_in(2),
            p(HP + "/.claude-one"): to(HOME1), p(HP + "/.claude-two"): to(HOME2),
            l: to(HOME1), j: link(p(HOME1 + "/.claude.json")),
        }, platform, p(HP))
        fs = Breaks(mem, n, rest)
        error: MultiAccountError | None = None
        try:
            activate(replace(inp, fs=fs), "two")
        except MultiAccountError as e:
            error = e
        if not fs.failed:
            assert error is None and n >= 4, (n, error)
            break
        assert error is not None, n
        for at, target in was.items():
            now = link_of(mem, at)
            if now != target:
                assert rest, (n, at, now, error)
                assert error.code == "IO_ERROR" and at in error.message and target in error.message, (n, at, now, error)
        if not rest:
            assert not [name for name in mem.readdir(p(HP)) if ".tmp." in name], n


def test_activate_leaves_what_others_made() -> None:
    """What somebody else has put at `~/.claude.json` meanwhile is not replaced when the first link goes back."""
    inp, mem = in_memory(slotted(three_homes()))

    def theirs() -> None:
        mem.unlink(HP + "/.claude.json")
        mem.write_new(HP + "/.claude.json", b"theirs", 0o600)

    error = raised(lambda: activate(replace(inp, fs=Breaks(mem, 3, at=theirs)), "two"))  # the new ~/.claude
    assert (error.code, error.path) == ("IO_ERROR", HP + "/.claude.json")
    assert mem.read_file(HP + "/.claude.json") == b"theirs"


@pytest.mark.parametrize("rest", [False, True])
@pytest.mark.parametrize("made", ["", HP + "/.claude", HP + "/.claude.json"])
@pytest.mark.parametrize("with_dir", [True, False])
def test_adopt_that_stops(with_dir: bool, made: str, rest: bool) -> None:
    """Adopt that cannot go back says where the data is. What others made meanwhile stays."""
    config, line = '{"projects":{}}', "1"
    has = {HP + "/.claude.json": text(config)}
    if with_dir:
        has[HP + "/.claude/projects/P/s.jsonl"] = text(line)
    for n in range(1, 100):
        inp, mem = in_memory(dict(has))
        theirs = False

        def at() -> None:
            nonlocal theirs
            if not made:
                return
            try:
                if mem.lstat(made).type != "symlink":
                    return
                mem.unlink(made)  # the one that was just made
            except FsError:
                pass
            theirs = True
            mem.write_new(made, b"theirs", 0o600)

        fs = Breaks(mem, n, rest, at)
        error: MultiAccountError | None = None
        try:
            adopt(replace(inp, fs=fs, home_id=lambda: "h.000000000001"), "work")
        except MultiAccountError as e:
            error = e
        if not fs.failed:
            assert error is None and n >= 6, (n, error)
            break
        assert error is not None, n
        after = {path: e["content"] for path, e in mem.dump().items() if "content" in e}
        if theirs:
            assert after.get(made) == "theirs", (n, after)
        first = ""
        for path, entry in has.items():
            if after.get(path) == entry["content"]:
                continue
            assert rest or theirs, (n, path, error)
            now = next((q for q, c in after.items() if c == entry["content"]), "")
            where = now
            if path != HP + "/.claude.json":  # the directory is named, not what is in it
                where = first = HOME1
            elif not first:
                first = where
            assert now and error.code == "IO_ERROR" and where in error.message, (n, path, now, error)
        if first:
            assert error.path == first, (n, error)


class LockStays:
    def __init__(self, mem: MemoryFs) -> None:
        self.mem = mem

    def __getattr__(self, name: str) -> Any:
        return getattr(self.mem, name)

    def rmdir(self, path: str) -> None:
        if path.endswith(".lock"):
            raise FsError("EACCES", path)
        self.mem.rmdir(path)


def test_a_lock_that_cannot_be_removed() -> None:
    """It does not make a failure of what was done."""
    inp, mem = in_memory(three_homes())
    inp = replace(inp, fs=LockStays(mem))
    create(inp, "new")
    claim(inp, "work", "/srv/x")
    remove_alias(inp, "job")
    error = raised(lambda: claim(inp, "work", "/srv/y"))
    assert (error.code, error.path) == ("LOCK_BUSY", f"{HOME1}/{SPEC}.lock")


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX") or os.name == "nt", reason="no unix sockets")
def test_a_socket_is_no_file(tmp_path: Path) -> None:
    home = tmp_path / "h"
    for p, content in ((".claude-a/projects/P/s-1.jsonl", "1"), (".claude-a/tasks/s-1/a", "a"), (".claude-b/.claude.json", "{}")):
        (home / p).parent.mkdir(parents=True, exist_ok=True)
        (home / p).write_text(content)
    with tempfile.TemporaryDirectory(prefix="s") as short, socket.socket(socket.AF_UNIX) as s:  # its path has to be short
        try:
            s.bind(short + "/s")
            os.rename(short + "/s", home / ".claude-a/tasks/s-1/socket")
        except OSError as e:
            pytest.skip(str(e))
        inp = Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=SystemClock())
        assert inp.fs.stat(str(home / ".claude-a/tasks/s-1/socket")).type == "device"
        result = handover_session(inp, "s-1", "a", "b")
        assert result.skipped == ["tasks/s-1/socket"] and len(result.copied) == 2, result


@pytest.mark.parametrize("path,code", [("/d/f", "EEXIST"), ("/d/g", "EACCES")])
def test_memory_fs_says_exists_before_permission(path: str, code: str) -> None:
    _, mem = in_memory({"/d": {"type": "dir", "unwritable": True}, "/d/f": text("")})
    with pytest.raises(FsError) as e:
        mem.write_new(path, b"", 0o600)
    assert e.value.code == code
