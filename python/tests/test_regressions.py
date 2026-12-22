"""Faults that were found once, and rules that nothing else holds."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from claude_code_multi_account import (
    env,
    FixedClock,
    Inputs,
    LaunchEnv,
    MemoryFs,
    MultiAccountError,
    OsFs,
    ProcessInfo,
    adopt,
    apply_env,
    clear_limited,
    create,
    from_process,
    handover_session,
    hops_of,
    jsonio,
    launch_env,
    next_from,
    osfs,
    resolve,
    select_accounts,
   
)
from claude_code_multi_account import inputs as inputs_module

NOW = datetime(2026, 10, 7, 12, 0, 0, tzinfo=timezone.utc)
SPEC = ".claude-code-multi-account.json"
HOMES = "/home/p/.local/share/claude-code-multi-account/homes/"
ID = "h.aaaaaaaaaaaa"
ROOT = hasattr(os, "getuid") and os.getuid() == 0
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX links and permissions")


def memory(entries: dict[str, dict[str, Any]], platform: str = "linux") -> MemoryFs:
    return MemoryFs(entries, platform=platform, case_insensitive=False, now=NOW)


def inputs(entries: dict[str, dict[str, Any]], env: dict[str, str] | None = None, cwd: str = "/home/p") -> Inputs:
    fs = memory({"/home/p": {"type": "dir"}, **entries})
    return Inputs(env=env or {}, cwd=cwd, home="/home/p", platform="linux", fs=fs, clock=FixedClock(NOW))


def code_of(fn: Callable[[], object]) -> str:
    with pytest.raises(MultiAccountError) as err:
        fn()
    return err.value.code


class Running:
    """A process table where every pid runs, started at "1"."""

    def lookup(self, pid: int) -> ProcessInfo | None:
        return ProcessInfo("host-1", proc_start="1")


SESSION = '{"sessionId":"s","procStart":"1"}'


def test_a_home_that_only_the_slot_leads_to_is_an_alias_of_default() -> None:
    entries: dict[str, dict[str, Any]] = {
        "/home/p/.claude": {"type": "symlink", "target": HOMES + ID},
        HOMES + ID + "/.claude.json": {"type": "file"},
    }
    inp = inputs(entries, {"CLAUDE_CODE_MULTI_ACCOUNT": ID})
    assert resolve(inp).alias_of == "default"
    assert next_from(inputs(entries), ["default", ID], "default") == "default"  # one account, tried once


@pytest.mark.parametrize("closed", ["/home/p/.claude", "/home/p/.claude/sessions", "/home/p/.claude/.credentials.json"])
def test_adopt_moves_nothing_that_it_cannot_look_at(closed: str) -> None:
    key = "unsearchable" if closed == "/home/p/.claude" else "unreadable"
    entries: dict[str, dict[str, Any]] = {
        "/home/p/.claude": {"type": "dir"},
        "/home/p/.claude/.claude.json": {"type": "file"},
        "/home/p/.claude/sessions/12.json": {"type": "file", "content": SESSION},
    }
    entries.setdefault(closed, {"type": "dir"})[key] = True
    if closed.endswith(".json"):  # only looking at the credentials file fails, which a directory cannot say
        entries["/home/p/.claude"] = {"type": "dir", "unsearchable": True}
    inp = replace(inputs(entries), processes=Running())
    fs = inp.fs
    assert isinstance(fs, MemoryFs)
    before = fs.dump()
    assert code_of(lambda: adopt(inp, "work")) == "IO_ERROR"
    assert fs.dump() == before


@posix_only
@pytest.mark.skipif(ROOT, reason="root can read everything")
@pytest.mark.parametrize(("directory", "mode"), [(".claude", 0o600), (".claude/sessions", 0o000)])
def test_adopt_does_not_get_past_a_live_session(tmp_path: Path, directory: str, mode: int) -> None:
    home = tmp_path.resolve()
    (home / ".claude" / "sessions").mkdir(parents=True)
    (home / ".claude" / ".claude.json").write_text("{}")
    (home / ".claude" / "sessions" / "12.json").write_text(SESSION)
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=FixedClock(NOW), processes=Running())
    assert code_of(lambda: adopt(inp, "work")) == "SESSION_LIVE"
    (home / directory).chmod(mode)
    try:
        assert code_of(lambda: adopt(inp, "work")) == "IO_ERROR"
    finally:
        (home / directory).chmod(0o700)
    assert not (home / ".claude").is_symlink() and not (home / ".claude-work").exists()


@pytest.mark.parametrize("closed", ["projects", "projects/x", "sessions"])
def test_a_handover_does_not_take_what_it_cannot_see_for_missing(closed: str) -> None:
    """With `overwrite`, a transcript of the source that is not seen would have the destination's copy removed."""
    flag = {"projects": "unlistable", "projects/x": "unsearchable", "sessions": "unlistable"}[closed]
    entries: dict[str, dict[str, Any]] = {
        "/home/p/.claude-a/projects/x/s.jsonl": {"type": "file", "content": "new"},
        "/home/p/.claude-a/tasks/s/1": {"type": "file"},
        "/home/p/.claude-b/projects/x/s.jsonl": {"type": "file", "content": "old"},
    }
    entries["/home/p/.claude-a/" + closed] = {"type": "dir", flag: True}
    inp = inputs(entries)
    fs = inp.fs
    assert isinstance(fs, MemoryFs)
    before = fs.dump()
    assert code_of(lambda: handover_session(inp, "s", "a", "b", overwrite=True)) == "IO_ERROR"
    assert fs.dump() == before


def test_clearing_a_limit_that_cannot_be_looked_at_is_an_error() -> None:
    limits_dir = "/home/p/.local/state/claude-code-multi-account/limits"
    signed_in = '{"oauthAccount":{"accountUuid":"a","organizationUuid":"o"}}'
    inp = inputs({
        "/home/p/.claude-a/.claude.json": {"type": "file", "content": signed_in},
        limits_dir: {"type": "dir", "unsearchable": True},
    })
    assert code_of(lambda: clear_limited(inp, "a", "five_hour")) == "IO_ERROR"


def test_making_an_account_removes_no_file_that_it_did_not_make() -> None:
    data = "/Users/p/.local/share/claude-code-multi-account"
    fs = memory({f"{data}/aliases/work": {"type": "file", "content": ID}, f"{data}/aliases": {"type": "dir", "unreadable": True}}, "darwin")
    inp = Inputs(env={}, cwd="/", home="/Users/p", platform="darwin", fs=fs, clock=FixedClock(NOW))
    with pytest.raises(MultiAccountError):
        create(inp, "work")
    assert f"{data}/aliases/work" in _all_files(fs)


def _all_files(fs: MemoryFs) -> list[str]:
    out = []
    for root in fs._roots.values():
        stack = [(root.name.rstrip("/"), root.node)]
        while stack:
            path, node = stack.pop()
            out.append(path)
            stack += [(f"{path}/{n}", c) for n, c in node.children.items()]
    return out


@posix_only
def test_stored_case_spells_as_the_directory_lists(tmp_path: Path) -> None:
    home = tmp_path.resolve()
    (home / "Caf\u00e9" / "Work").mkdir(parents=True)
    got = osfs._stored_case(f"{home}/CAFE\u0301/work/gone", {})
    assert got == f"{home}/Caf\u00e9/Work/gone"


@posix_only
def test_macos_lists_each_directory_once_in_an_operation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path.resolve()
    for i in range(40):
        (home / f".claude-n{i}").mkdir()
        (home / f".claude-n{i}" / ".claude.json").write_text("{}")
    listed: list[str] = []
    real_listdir = os.listdir

    def listdir(path: str) -> list[str]:
        listed.append(str(path))
        return real_listdir(path)

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(os, "listdir", listdir)
    fs = OsFs()
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform="darwin", fs=fs, clock=FixedClock(NOW), case_insensitive=True)
    assert len(select_accounts(inp)) == 40
    first = len(listed)
    assert listed.count("/") == 1 and first < 2 * len(home.parts) + 10
    select_accounts(inp)
    assert len(listed) == 2 * first  # nothing is kept from one operation to the next


def test_mtime_drops_what_is_finer_than_a_millisecond(tmp_path: Path) -> None:
    path = tmp_path / "f"
    path.write_text("")
    os.utime(path, ns=(1_700_000_000_123_900_000, 1_700_000_000_123_900_000))
    assert round(OsFs().lstat(str(path)).mtime * 1000) == 1_700_000_000_123


@posix_only
@pytest.mark.skipif(ROOT, reason="root can read everything")
def test_an_io_error_says_what_failed_where(tmp_path: Path) -> None:
    closed = tmp_path / "closed"
    closed.mkdir(mode=0)
    try:
        with pytest.raises(Exception, match=f"lstat {closed}/x: EACCES"):
            OsFs().lstat(f"{closed}/x")
    finally:
        closed.chmod(0o700)


def test_a_listing_failure_names_the_errno() -> None:
    inp = inputs({"/home/p": {"type": "dir", "unlistable": True}})
    with pytest.raises(MultiAccountError, match="cannot list /home/p: EACCES"):
        select_accounts(inp)


def test_an_account_object_where_only_a_name_will_do() -> None:
    inp = inputs({"/home/p/.claude-a/.claude.json": {"type": "file"}})
    (account,) = select_accounts(inp)
    for fn in (lambda: select_accounts(inp, [account]), lambda: env(inp, account)):  # type: ignore[list-item,arg-type]
        with pytest.raises(TypeError, match="name"):
            fn()


def test_a_later_marker_entry_that_cannot_be_followed_is_a_warning() -> None:
    inp = inputs(
        {"/home/p": {"type": "dir", "unlistable": True}, "/home/p/proj/.claude-code-multi-account": {"type": "file", "content": "default,work"}},
        cwd="/home/p/proj",
    )
    assert [w.code for w in resolve(inp).warnings] == ["CANDIDATE_UNAVAILABLE"]


def test_an_unavailable_default_is_named_by_its_own_path() -> None:
    inp = inputs({"/home/p/.claude": {"type": "symlink", "target": "/mnt/gone"}})
    assert [(w.code, w.path) for w in launch_env(inp).warnings] == [("ACCOUNT_UNAVAILABLE", "/home/p/.claude")]


def test_warnings_are_sorted_and_not_as_found() -> None:
    signed_in = '{"oauthAccount":{"accountUuid":"other","organizationUuid":"o"}}'
    wanted = '{"version":1,"login":{"accountUuid":"a","organizationUuid":"o"}}'
    entries: dict[str, dict[str, Any]] = {
        "/home/p/proj/.claude-code-multi-account": {"type": "file", "content": "z,y,x"},
        "/home/p/.claude-z/.claude.json": {"type": "file"},
        "/home/p/.claude-y/.claude.json": {"type": "file", "content": signed_in},
        f"/home/p/.claude-y/{SPEC}": {"type": "file", "content": wanted},
        "/home/p/.claude-x/.claude.json": {"type": "file", "content": signed_in},
        f"/home/p/.claude-x/{SPEC}": {"type": "file", "content": wanted},
        "/home/p/.claude-x/settings.json": {"type": "file", "content": '{"env":{"CLAUDE_CONFIG_DIR":"/x"}}'},
        "/home/p/.claude-z/settings.json": {"type": "file", "content": '{"env":{"CLAUDE_CONFIG_DIR":"/x"}}'},
    }
    inp = inputs(entries, {"CLAUDE_CODE_OAUTH_TOKEN_UNUSED": "", "CLAUDE_CONFIG_DIR": ""}, cwd="/home/p/proj")
    want = [
        ("EMPTY_ENV", None),
        ("LOGIN_MISMATCH", f"/home/p/.claude-x/{SPEC}"),
        ("LOGIN_MISMATCH", f"/home/p/.claude-y/{SPEC}"),
        ("CONFIG_DIR_REDIRECTED", "/home/p/.claude-z/settings.json"),
    ]
    assert [(w.code, w.path) for w in resolve(inp).warnings] == want
    assert [(w.code, w.path) for w in launch_env(inp).warnings] == want
    # equal paths are sorted by code
    both = inputs({"/home/p/.claude-w/.claude.json": {"type": "file"}}, {"CLAUDE_CONFIG_DIR": "", "CLAUDE_CODE_MULTI_ACCOUNT": ""})
    assert [w.code for w in resolve(both).warnings] == ["EMPTY_ENV", "EMPTY_ENV"]


def test_a_hop_file_that_is_too_long_is_skipped_and_the_search_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    hop = '{"version":1,"at":"2026-10-07T12:00:00.000Z","from":{"account":"a","sessionId":"s"},"to":{"account":"b","sessionId":"s"}}'
    state = "/home/p/.local/state/claude-code-multi-account/hops"
    inp = inputs({
        "/home/p/.claude-a": {"type": "dir"},
        f"{state}/20261007T120000Z-1.json": {"type": "file", "content": hop + " " * 500},
        f"{state}/20261007T120000Z-2.json": {"type": "file", "content": hop},
    })
    monkeypatch.setattr(jsonio, "MAX_JSON_BYTES", 300)
    assert [r["file"] for r in hops_of(inp, "a:s")] == ["20261007T120000Z-2.json"]


def _tree(root: Path) -> list[tuple[str, int]]:
    return sorted((str(p), p.lstat().st_mtime_ns) for p in [root, *root.rglob("*")])


def test_from_process_writes_nothing_and_gives_the_physical_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path.resolve() / "home"
    (home / "real" / "deep").mkdir(parents=True)
    try:
        (home / "link").symlink_to(home / "real", target_is_directory=True)
    except OSError:
        pytest.skip("no links here")
    monkeypatch.chdir(home / "link" / "deep")
    env = {"HOME": str(home), "USERPROFILE": str(home)}
    before = _tree(home)
    inp = from_process(env)
    assert inp.cwd == str(home / "real" / "deep")
    if sys.platform != "win32":  # which has to probe for symlinks
        assert _tree(home) == before


@posix_only
def test_the_working_directory_after_it_was_renamed_and_another_made(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    (root / "a").mkdir()
    monkeypatch.chdir(root / "a")
    (root / "a").rename(root / "b")
    (root / "a").mkdir()
    assert from_process({"HOME": str(root)}).cwd == str(root / "b")


@posix_only
def test_an_empty_home_is_that_of_the_user_database(monkeypatch: pytest.MonkeyPatch) -> None:
    import pwd

    monkeypatch.setenv("HOME", "")
    want = pwd.getpwuid(os.getuid()).pw_dir
    assert from_process().home == want
    assert from_process({"HOME": ""}).home == want


def test_windows_finds_variables_whatever_their_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(inputs_module, "platform_name", lambda: "win32")
    env = {
        "UserProfile": str(tmp_path), "claude_config_dir": "C:\\other", "Claude_Code_Multi_Account": "lower",
        "CLAUDE_CODE_MULTI_ACCOUNT": "usual", "Path": "p",
    }
    got = from_process(env)
    assert got.home == str(tmp_path)
    assert got.env == {
        "USERPROFILE": str(tmp_path), "CLAUDE_CONFIG_DIR": "C:\\other", "CLAUDE_CODE_MULTI_ACCOUNT": "usual", "Path": "p",
    }
    # and the change for the child takes such a variable away, or replaces it, in whatever case the parent has it
    changed = apply_env(env, LaunchEnv({"CLAUDE_CODE_MULTI_ACCOUNT": "work"}, ["CLAUDE_CONFIG_DIR"]), "win32")
    assert changed == {"UserProfile": str(tmp_path), "Path": "p", "CLAUDE_CODE_MULTI_ACCOUNT": "work"}


def test_an_invalid_spec_file_is_the_path_of_login_unknown() -> None:
    work = "/home/p/.claude-work"
    spec_path = f"{work}/.claude-code-multi-account.json"
    fs = MemoryFs(
        {
            f"{work}/.claude.json": {"type": "file", "content": "{}"},
            spec_path: {"type": "file", "content": '{"version":1,"directories":5}'},
        },
        platform="linux", case_insensitive=False, now=datetime(2026, 10, 6, tzinfo=timezone.utc),
    )
    r = resolve(Inputs(env={"CLAUDE_CODE_MULTI_ACCOUNT": "work"}, cwd="/home/p", home="/home/p", platform="linux", fs=fs))
    assert r is not None
    assert [w.path for w in r.warnings if w.code == "LOGIN_UNKNOWN"] == [spec_path]
