"""One operation in the middle of another (A3 "Taking over a stale lock" and "Look again under the lock", B7 `adopt`)."""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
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
    confirm_login,
    create,
    mark_limited,
    rename_alias,
    unclaim,
    update_spec_file,
)
from claude_code_multi_account import atomic
from test_lock import HOME1, HOME2, HP, SPEC, UNTIL, signed_in, slotted, three_homes
from test_swap import held, text

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
Action = Callable[[Inputs], object]
Tree = dict[str, str]


class Meanwhile:
    """A file system on which something else happens right before the n-th call."""

    CALLS = (
        "lstat", "stat", "readlink", "readdir", "realpath", "read_file", "open_read", "mkdir", "write_new", "rename",
        "symlink", "unlink", "rmdir",
    )

    def __init__(self, mem: MemoryFs, n: int, do: Callable[[], None]) -> None:
        self.mem, self.n, self.do = mem, n, do
        self.calls = 0
        self.at = ""

    def __getattr__(self, name: str) -> Any:
        real = getattr(self.mem, name)
        if name not in self.CALLS:
            return real

        def call(*args: Any, **kwargs: Any) -> Any:
            self.calls += 1
            if self.calls == self.n:
                self.at = f"{name} {args[1] if name == 'symlink' else args[0]}"
                self.do()
            return real(*args, **kwargs)

        return call


def said(run: Callable[[], object]) -> str:
    try:
        run()
    except MultiAccountError as e:
        return e.code
    except FsError as e:
        return str(e)
    return "ok"


def memory(has: dict[str, dict[str, Any]], platform: str = "linux") -> MemoryFs:
    return MemoryFs(has, platform=platform, case_insensitive=False, now=EPOCH)


def side(fs: Any, who: str = "a", late: float = 0, platform: str = "linux") -> Inputs:
    return Inputs(
        env={}, cwd=HP, home=HP, platform=platform, fs=fs, clock=FixedClock(EPOCH + timedelta(seconds=late)),
        temp_suffix=lambda: "1." + who * 12, home_id=lambda: "h." + who * 12,
    )


@dataclass
class Outcome:
    """What two operations left behind and what each of them said."""

    tree: Tree
    first: str
    then: str


@dataclass
class Alone:
    """The same two, one after the other in both orders, and each of them alone."""

    ab: Outcome
    ba: Outcome
    only_a: Tree
    only_b: Tree


def at_every_call(
    has: dict[str, dict[str, Any]], a: Action, b: Action, late: float, check: Callable[[str, Outcome, Alone], None]
) -> None:
    """Runs `b` in the middle of `a`, once for each call to the file system that `a` makes. The clock of `b` is `late`
    seconds ahead."""
    mem = memory(has)
    first = said(lambda: a(side(mem, "a")))
    only_a = held(mem, HP)
    then = said(lambda: b(side(mem, "b", late)))
    ab = Outcome(held(mem, HP), first, then)
    mem = memory(has)
    then = said(lambda: b(side(mem, "b", late)))
    only_b = held(mem, HP)
    first = said(lambda: a(side(mem, "a")))
    alone = Alone(ab, Outcome(held(mem, HP), first, then), only_a, only_b)
    n = 0
    while True:
        n += 1
        mem = memory(has)
        inner: list[str] = []
        fs = Meanwhile(mem, n, lambda: inner.append(said(lambda: b(side(mem, "b", late)))))
        outer = said(lambda: a(side(fs, "a")))
        if not fs.at:
            assert n >= 10, f"only {n} calls"
            return
        check(fs.at, Outcome(held(mem, HP), outer, inner[0]), alone)


def _writers() -> dict[str, Action]:
    return {
        "claim": lambda i: claim(i, "default", "/x"),
        "unclaim": lambda i: unclaim(i, "default", "/one"),
        "update_spec_file": lambda i: update_spec_file(i, "default", {"label": "x"}),
        "confirm_login": lambda i: confirm_login(i, "default"),
        "mark_limited": lambda i: mark_limited(i, "default", LimitEntry("w", None, UNTIL)),
    }


def _switches() -> dict[str, tuple[dict[str, dict[str, Any]], Action]]:
    in_slot = slotted(three_homes())
    in_slot[f"{HOME1}/{SPEC}"] = text('{"version":1,"directories":["/one"]}')
    in_slot[f"{HOME2}/{SPEC}"] = text('{"version":1,"directories":["/two"]}')
    plain = {
        HP + "/.claude/.credentials.json": text("cred"), f"{HP}/.claude/{SPEC}": text('{"version":1,"directories":["/one"]}'),
        HP + "/.claude.json": signed_in(7),
    }
    missing = {HP + "/.claude.json": signed_in(7)}
    signed_out = slotted(three_homes())
    signed_out[HOME1 + "/.claude.json"], signed_out[HOME2 + "/.claude.json"] = text("{}"), text("{}")

    def switch(i: Inputs) -> object:
        return activate(i, "two")

    def move_in(i: Inputs) -> object:
        return adopt(i, "new")

    return {
        "activate": (in_slot, switch), "activate, signed out": (signed_out, switch), "adopt": (plain, move_in),
        "adopt, no directory": (missing, move_in),
    }


@pytest.mark.parametrize("name", list(_writers()))
def test_writers_of_default_during_a_switch(name: str) -> None:
    """While the slot is switched or adopted, a writer of default comes before or after, or one of the two is told to
    wait. The spec file of one account never gets what belongs to another."""
    writer = _writers()[name]
    for kind, (has, change) in _switches().items():
        if name == "mark_limited" and kind.startswith("adopt"):
            continue  # of a login, so it is not in ~/.claude

        def check(at: str, got: Outcome, alone: Alone) -> None:
            fits = got in (alone.ab, alone.ba)
            refused = got.first != "ok" and got.tree == alone.only_b or got.then != "ok" and got.tree == alone.only_a
            assert fits or refused, f"{name} and {kind}, at {at}: {got}"
            assert "IO_ERROR" not in (got.first, got.then), f"{name} and {kind}, at {at}: {got}"

        at_every_call(has, writer, change, 0, check)
        at_every_call(has, change, writer, 0, check)


def test_takeover_twice_at_once() -> None:
    """Of two that find the same stale lock one takes it over, and what both wrote is there."""
    has = three_homes()
    has[f"{HOME1}/{SPEC}.lock"] = {"type": "dir", "mtime": "1969-12-31T23:59:00Z"}
    busy = []

    def check(at: str, got: Outcome, alone: Alone) -> None:
        spec = got.tree.get(f"{HOME1}/{SPEC}"[len(HP) + 1 :], "")
        for directory, word in (("/x", got.first), ("/y", got.then)):
            assert word in ("ok", "LOCK_BUSY"), f"at {at}: {word}"
            if word == "LOCK_BUSY":
                busy.append(at)
            assert (directory in spec) == (word == "ok"), f"at {at}: {word} for {directory}, and the file is {spec}"
        assert not [p for p in got.tree if ".lock" in p], f"at {at}: left over: {got.tree}"

    at_every_call(has, lambda i: claim(i, "work", "/x"), lambda i: claim(i, "work", "/y"), 0, check)
    assert busy, "nobody was in the way"


def test_lock_is_for_one() -> None:
    """At no moment do two have a lock, wherever the second one tries."""
    lock = HP + "/x.lock"
    clock = FixedClock(EPOCH)
    n = 0
    while True:
        n += 1
        mem = memory({lock: {"type": "dir", "mtime": "1969-12-31T23:59:00Z"}})
        other: list[bool] = []
        fs = Meanwhile(mem, n, lambda: other.append(atomic._try_take(mem, lock, clock)))
        mine = atomic._try_take(fs, lock, clock)
        if not fs.at:
            assert n >= 6, f"only {n} calls"
            return
        assert [mine, other[0]].count(True) == 1, f"at {fs.at}: {mine}, {other[0]}"


def test_a_takeover_that_was_left() -> None:
    """A `<lock>.takeover` of its own age says nothing: it is removed when it is old, and the try is `LOCK_BUSY`."""
    lock = HP + "/x.lock"
    old = {"type": "dir", "mtime": "1969-12-31T23:59:00Z"}
    clock = FixedClock(EPOCH)
    mem = memory({lock: old, lock + ".takeover": old})
    assert not atomic._try_take(mem, lock, clock)
    assert lock + ".takeover" not in mem.dump() and lock in mem.dump()
    assert atomic._try_take(mem, lock, clock)
    assert lock + ".takeover" not in mem.dump()
    fresh = memory({lock: old, lock + ".takeover": {"type": "dir", "mtime": "1970-01-01T00:00:00Z"}})
    assert not atomic._try_take(fresh, lock, clock)
    assert lock + ".takeover" in fresh.dump() and lock in fresh.dump()


def test_adopt_while_others_write() -> None:
    """What another program does to the two places in the middle of an adopt is not moved and not replaced."""
    inner, config = HP + "/.claude/.claude.json", HP + "/.claude.json"
    has = {HP + "/.claude/a": text("a"), config: signed_in(7)}

    def adopt_one(i: Inputs) -> object:
        return adopt(i, "one")

    def write_inner(i: Inputs) -> None:
        if ".claude" not in held(i.fs, HP):  # type: ignore[arg-type]
            i.fs.mkdir(HP + "/.claude", 0o700)
        i.fs.write_new(inner, b"theirs", 0o600)

    def check_inner(at: str, got: Outcome, alone: Alone) -> None:
        values = list(got.tree.values())
        assert not (got.then == "ok" and values.count("=theirs") != 1), f"at {at}: {got}"
        assert values.count("=" + signed_in(7)["content"]) == 1, f"at {at}: {got}"

    at_every_call(has, adopt_one, write_inner, 0, check_inner)

    def replace_config(i: Inputs) -> None:
        try:
            regular = i.fs.lstat(config).type == "file"
        except FsError:
            regular = False
        if not regular:
            raise FsError("ENOENT", config)  # moved already
        i.fs.unlink(config)
        i.fs.symlink("/far", config, "file")

    def check_config(at: str, got: Outcome, alone: Alone) -> None:
        theirs = got.tree.get(".claude.json") == "->/far"
        assert not (at != f"rename {config}" and theirs != (got.then == "ok")), f"at {at}: {got}"
        assert not theirs or got.first in ("SLOT_TARGET_INVALID", "SLOT_STATE"), f"at {at}: {got}"

    at_every_call(has, adopt_one, replace_config, 0, check_config)


@pytest.mark.parametrize("has", [
    {HP + "/.claude.json": signed_in(7), HP + "/.claude/.credentials.json": text("cred")},
    {HP + "/.claude.json": signed_in(7)},
    {HP + "/.claude/.credentials.json": text("cred")},
], ids=["both", "no directory", "no config"])
def test_adopt_that_stands_still(has: dict[str, dict[str, Any]]) -> None:
    """An adopt that stands still for longer than its lock lasts, while another one is made, loses nothing."""

    def check(at: str, got: Outcome, alone: Alone) -> None:
        values = list(got.tree.values())
        for e in has.values():
            assert values.count("=" + e["content"]) == 1, f"at {at}: {got}"
        assert not (got.first == "IO_ERROR" and got.tree == alone.only_b), f"at {at}: the second one adopted: {got}"
        assert "ok" in (got.first, got.then), f"at {at}: {got}"

    at_every_call(has, lambda i: adopt(i, "one"), lambda i: adopt(i, "two"), 60, check)


@pytest.mark.parametrize("name", ["create", "add_alias", "rename_alias", "adopt"])
def test_name_taken_meanwhile(name: str) -> None:
    """A name that somebody takes after it was looked for is in use, for everybody who makes names."""
    has = three_homes()
    has[HP + "/.claude/a"], has[HP + "/.claude.json"] = text("a"), signed_in(7)
    ops: dict[str, Action] = {
        "create": lambda i: create(i, "x"), "add_alias": lambda i: add_alias(i, "work", "x"),
        "rename_alias": lambda i: rename_alias(i, "work", "x"), "adopt": lambda i: adopt(i, "x"),
    }

    def check(at: str, got: Outcome, alone: Alone) -> None:
        assert sorted([got.first, got.then]) == ["ACCOUNT_EXISTS", "ok"], f"{name}, at {at}: {got}"
        if got.first != "ok":
            homes = HOME1[len(HP) + 1 :].rpartition("/")[0]
            got.tree.pop(homes + "/h.aaaaaaaaaaaa", None)
            assert got.tree == alone.only_b, f"{name}, at {at}: something was changed: {got.tree}"

    at_every_call(has, ops[name], lambda i: create(i, "x"), 0, check)


@pytest.mark.skipif(sys.platform == "win32", reason="the paths are of Linux")
def test_activate_many_at_once(tmp_path: Path) -> None:
    """Nobody who switches at the same time as somebody else hears that the slot is broken."""
    home = tmp_path.resolve()
    for name in ("one", "two"):
        (home / f".claude-{name}").mkdir()
        (home / f".claude-{name}" / ".claude.json").write_text("{}")
    (home / ".claude").symlink_to(home / ".claude-one")
    (home / ".claude.json").symlink_to(home / ".claude-one" / ".claude.json")
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=SystemClock(), lock_wait=60)
    wrong: list[str] = []

    def run(i: int) -> None:
        for n in range(100):
            try:
                state = activate(inp, ("one", "two")[(i + n) % 2]).state
            except MultiAccountError as e:
                state = f"{e.code} {e}"
            if state != "managed":
                wrong.append(state)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not wrong


class Freeing:
    """A clock on which something is freed once that much has been waited."""

    def __init__(self, after: int, free: Callable[[], None]) -> None:
        self.after, self.free = after, free
        self.slept = 0  # milliseconds

    def now(self) -> datetime:
        return EPOCH + timedelta(milliseconds=self.slept)

    def sleep(self, seconds: float) -> None:
        self.slept += round(seconds * 1000)
        if self.slept == self.after:
            self.free()


def test_lock_wait_is_for_all() -> None:
    """`lock_wait` is for the whole operation: what it waited for the slot is not there for the file."""
    slot_lock, file_lock = HP + "/.claude-slot.lock", f"{HP}/.claude/{SPEC}.lock"
    fresh = {"type": "dir", "mtime": "1970-01-01T00:00:00Z"}
    mem = memory({HP + "/.claude.json": text("{}"), slot_lock: fresh, file_lock: fresh})
    clock = Freeing(600, lambda: mem.rmdir(slot_lock))
    inp = replace(side(mem), clock=clock, lock_wait=1.0)
    with pytest.raises(MultiAccountError) as e:
        claim(inp, "default", "/x")
    assert (e.value.code, e.value.path, clock.slept) == ("LOCK_BUSY", file_lock, 1000)
    assert slot_lock not in mem.dump()


class Takes:
    """Makes a directory at a path right before a link is made there."""

    def __init__(self, mem: MemoryFs, path: str) -> None:
        self.mem, self.path = mem, path

    def __getattr__(self, name: str) -> Any:
        return getattr(self.mem, name)

    def symlink(self, target: str, path: str, kind: str) -> None:
        if path == self.path:
            self.mem.mkdir(path, 0o700)
        self.mem.symlink(target, path, kind)


@pytest.mark.parametrize("name", ["add_alias", "rename_alias"])
def test_link_of_an_alias_taken_meanwhile(name: str) -> None:
    """On macOS an alias can have a link beside its file. When somebody took the place of the link, nothing is left of
    the alias."""
    share = HP + "/.local/share/claude-code-multi-account"
    home = share + "/homes/h.000000000001"
    mem = memory({home + "/.claude.json": text("{}"), share + "/aliases/work": text("h.000000000001\n")}, "darwin")
    if name == "rename_alias":
        mem.symlink(home, HP + "/.claude-work", "dir")
    inp = side(Takes(mem, HP + "/.claude-x"), platform="darwin")
    with pytest.raises(MultiAccountError) as e:
        if name == "add_alias":
            add_alias(inp, "work", "x", link=True)
        else:
            rename_alias(inp, "work", "x")
    assert (e.value.code, e.value.path) == ("ACCOUNT_EXISTS", HP + "/.claude-x")
    tree = held(mem, HP)
    aliases = share[len(HP) + 1 :] + "/aliases/"
    assert aliases + "x" not in tree and aliases + "work" in tree, tree


class NoSlotLock:
    """The lock of the slot cannot be made, as where only `~/.claude` is writable."""

    def __init__(self, mem: MemoryFs, code: str) -> None:
        self.mem, self.code = mem, code

    def __getattr__(self, name: str) -> Any:
        return getattr(self.mem, name)

    def mkdir(self, path: str, mode: int) -> None:
        if "/.claude-slot.lock" in path:
            raise FsError(self.code, path)
        self.mem.mkdir(path, mode)


def _default_alone() -> dict[str, dict[str, Any]]:
    return {HP + "/.claude/settings.json": text("{}"), HP + "/.claude.json": signed_in(7)}


@pytest.mark.parametrize("code", ["EACCES", "EPERM", "EROFS"])
def test_a_writer_goes_on_without_the_slot_lock(code: str) -> None:
    """Who cannot write in the home directory cannot move `~/.claude` either."""
    mem = memory(_default_alone())
    claim(side(NoSlotLock(mem, code)), "default", "/x")
    assert '"/x"' in mem.dump()[f"{HP}/.claude/{SPEC}"]["content"]
    assert not [p for p in mem.dump() if p.endswith(".lock")]
    busy = memory({**_default_alone(), f"{HP}/.claude/{SPEC}.lock": {"type": "dir", "mtime": "1970-01-01T00:00:00Z"}})
    assert said(lambda: claim(side(NoSlotLock(busy, code)), "default", "/x")) == "LOCK_BUSY"


def test_a_slot_lock_that_fails_otherwise_and_a_switch_need_it() -> None:
    mem = memory(_default_alone())
    for code in ("EIO", "ENOENT"):
        assert said(lambda: claim(side(NoSlotLock(mem, code)), "default", "/x")) == "IO_ERROR"
    assert f"{HP}/.claude/{SPEC}" not in mem.dump()
    assert said(lambda: adopt(side(NoSlotLock(mem, "EACCES")), "one")) == "IO_ERROR"
    in_slot = memory(slotted(three_homes()))
    assert said(lambda: activate(side(NoSlotLock(in_slot, "EACCES")), "two")) == "IO_ERROR"


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs a directory that cannot be written")
def test_writers_where_home_is_not_writable(tmp_path: Path) -> None:
    """As in a container that mounts only `~/.claude`."""
    home = tmp_path.resolve() / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text("{}")
    (home / ".claude.json").write_text(signed_in(7)["content"])
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=SystemClock())
    home.chmod(0o555)
    try:
        claim(inp, "default", "/x")
        confirm_login(inp, "default")
        unclaim(inp, "default", "/x")
        with pytest.raises(MultiAccountError) as e:
            adopt(inp, "new")
    finally:
        home.chmod(0o755)
    assert (e.value.code, e.value.path) == ("IO_ERROR", str(home / ".claude-slot.lock"))


def test_the_slot_that_is_the_home_directory() -> None:
    """`~/.claude` is a link to the home directory: the lock of the slot is in it, and is not taken twice."""
    mem = memory({HP + "/.claude": {"type": "symlink", "target": HP}, HP + "/.claude.json": signed_in(7)})
    assert said(lambda: adopt(side(mem), "one")) == "SLOT_STATE"
    assert said(lambda: claim(side(mem), "default", "/x")) == "ok"


@pytest.mark.parametrize("name", ["claim", "confirm_login", "claim by its own name"])
def test_a_switch_outside_a_sandbox(name: str) -> None:
    """A writer in a sandbox where the home directory is read-only, while somebody outside switches `~/.claude`."""
    has = slotted(three_homes())
    has[f"{HOME1}/{SPEC}"] = text('{"version":1,"directories":["/one"]}')
    has[f"{HOME2}/{SPEC}"] = text('{"version":1,"directories":["/two"]}')
    spec = f"{HOME2}/{SPEC}"[len(HP) + 1 :]
    writer: Action = {
        "claim": lambda i: claim(i, "default", "/x"),
        "confirm_login": lambda i: confirm_login(i, "default"),
        "claim by its own name": lambda i: claim(i, "work", "/x"),
    }[name]

    def inside(i: Inputs) -> object:
        return writer(replace(i, fs=NoSlotLock(i.fs, "EROFS")))  # type: ignore[arg-type]

    def check(at: str, got: Outcome, alone: Alone) -> None:
        assert got.then == "ok" and got.tree.get(spec) == alone.only_b.get(spec), f"{name}, at {at}: {got}"
        assert not [p for p in got.tree if ".lock" in p or ".tmp." in p], f"{name}, at {at}: left over: {got.tree}"

    at_every_call(has, inside, lambda i: activate(i, "two"), 0, check)
