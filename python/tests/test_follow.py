"""A name that follows `~/.claude` (A2), on a real file system and on many made up ones, and the names of variables on
Windows (A4)."""

from __future__ import annotations

import os
import random
import sys
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from claude_code_multi_account import (
    DetectedAccount,
    FixedClock,
    Inputs,
    LaunchEnv,
    MemoryFs,
    MultiAccountError,
    OsFs,
    SystemClock,
    account_at,
    activate,
    apply_env,
    config_dir_key,
    credential_locations,
    detect,
    env,
    from_process,
    homes,
    launch_env,
    list_accounts,
    live_sessions,
    locate_session,
    remove_alias,
    rename_alias,
    select_accounts,
    session_of_pid,
    sessions_for_all,
    slot,
)
from claude_code_multi_account import inputs as inputs_module

NOW = datetime(2026, 10, 7, 12, 0, 0, tzinfo=timezone.utc)
SESSION = "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"
LONG = bool(os.environ.get("MULTIACCOUNT_LONG"))
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="needs Linux links and credentials")


def config(account: str) -> str:
    return '{"oauthAccount":{"accountUuid":"%s","organizationUuid":"o1"}}' % account


@linux_only
def test_a_name_that_follows_default(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    home = root / "home"
    for name, account in (("work", "a1"), ("job", "a2")):
        (home / f".claude-{name}" / "projects" / "-x").mkdir(parents=True)
        (home / f".claude-{name}" / ".claude.json").write_text(config(account))
    (home / ".claude-work" / "projects" / "-x" / f"{SESSION}.jsonl").write_text("{}\n")
    (home / ".claude").symlink_to(home / ".claude-work")
    (home / ".claude.json").symlink_to(home / ".claude-work" / ".claude.json")
    (home / ".claude-current").symlink_to(home / ".claude")
    (home / ".claude-up").symlink_to("../home/./.claude//")
    (home / ".claude-again").symlink_to(".claude-current")
    (root / "spelled").symlink_to(home)
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=SystemClock())
    spelled = replace(inp, home=str(root / "spelled"))

    def path(p: str) -> str:
        return str(home / p)

    def active(name: str) -> DetectedAccount:
        for m in (inp, spelled):
            found = detect(m)
            assert [a.name for a in found.accounts] == ["job", "work"] and found.unavailable == []
            assert found.current is not None and found.current.name == name and found.default == found.current
            assert found.current.aliases == sorted(["again", "current", "default", "up", name])
        assert slot(inp).name == name
        (by_name,) = select_accounts(inp, ["current"])
        by_path = account_at(inp, path(".claude-current"))
        assert by_name.name == name and by_path.name == name and by_path.state == "ok"
        assert by_path.launch_env.set["CLAUDE_CONFIG_DIR"] == path(f".claude-{name}")
        listed = {a.name: a for a in list_accounts(inp).accounts}
        assert listed["current"].alias_of == name and listed["current"].config_dir == path(f".claude-{name}")
        assert [h.name for h in homes(inp)] == ["job", "work"]
        return by_path

    first = active("work")
    started = launch_env(inp)
    for to in ("current", "job", "current", "again"):  # by its own name nothing changes
        activate(inp, to)
        assert (home / ".claude").is_dir()
    active("job")
    # what was started before the switch, or is kept by its path, is still the same account
    kept = account_at(inp, first.config_dir)
    assert kept.name == "work" and kept.login is not None and kept.login.account_uuid == "a1"
    assert account_at(inp, started.set["CLAUDE_CONFIG_DIR"]).name == "work"
    assert launch_env(inp).set["CLAUDE_CONFIG_DIR"] == path(".claude-job")
    (hit,) = locate_session(inp, SESSION)
    assert hit.account == "work" and hit.config_dir == path(".claude-work")
    with pytest.raises(MultiAccountError) as removed:
        remove_alias(inp, "current")
    with pytest.raises(MultiAccountError) as renamed:
        rename_alias(inp, "current", "zed")
    assert removed.value.code == renamed.value.code == "HOME_NOT_MANAGED"


@linux_only
def test_what_is_below_default_or_a_directory_is_not_followed(tmp_path: Path) -> None:
    home = tmp_path.resolve()
    (home / ".claude" / "sub").mkdir(parents=True)
    (home / ".claude" / "sub" / ".claude.json").write_text("{}")
    (home / ".claude.json").write_text("{}")
    (home / ".claude-sub").symlink_to(home / ".claude" / "sub")
    (home / ".claude-current").symlink_to(home / ".claude")
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=SystemClock())
    assert sorted(a.name or "" for a in detect(inp).accounts) == ["current", "sub"]


@linux_only
def test_loops_and_odd_link_texts(tmp_path: Path) -> None:
    home = tmp_path.resolve()
    (home / "real").mkdir()
    (home / "real" / ".claude.json").write_text("{}")
    (home / ".claude").symlink_to(home / "real")
    (home / ".claude-self").symlink_to(".claude-self")
    (home / ".claude-root").symlink_to("/")
    (home / ".claude-dot").symlink_to(".")
    (home / ".claude-up").symlink_to(".claude/..")
    (home / ".claude-through").symlink_to("real/../.claude/.")
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=OsFs(), clock=SystemClock())
    found = detect(inp)
    assert found.current is not None and "through" in found.current.aliases
    assert not {"self", "root", "dot", "up"} & set(found.current.aliases)


class SwitchesWhileRead(OsFs):
    """The real file system, on which the slot is switched just when the link of a name is followed: after
    `~/.claude` itself has been looked at. (The first read of that link is the listing of the accounts.)"""

    def __init__(self, home: Path, to: str) -> None:
        super().__init__()
        self.home, self.to, self.switched, self.reads = home, to, False, 0

    def for_operation(self) -> OsFs:
        return self

    def readlink(self, path: str) -> str:
        self.reads += path == str(self.home / ".claude-current")
        if not self.switched and self.reads == 2:
            self.switched = True
            (self.home / "tmp").symlink_to(self.home / self.to)
            (self.home / "tmp").rename(self.home / ".claude")
        return super().readlink(path)


@linux_only
def test_a_switch_during_detect_does_not_hide_a_follower(tmp_path: Path) -> None:
    home = tmp_path.resolve()
    for name in ("work", "job"):
        (home / f".claude-{name}").mkdir()
        (home / f".claude-{name}" / ".claude.json").write_text(config(name))
    (home / ".claude").symlink_to(home / ".claude-work")
    (home / ".claude.json").symlink_to(home / ".claude-work" / ".claude.json")
    (home / ".claude-current").symlink_to(home / ".claude")
    fs = SwitchesWhileRead(home, ".claude-job")
    found = detect(Inputs(env={}, cwd=str(home), home=str(home), platform="linux", fs=fs, clock=SystemClock()))
    assert fs.switched
    assert [a.name for a in found.accounts] == ["job", "work"]
    assert any("current" in a.aliases for a in found.accounts)


def test_records_and_scan_and_objects_on_a_real_file_system(tmp_path: Path) -> None:
    home = tmp_path.resolve()
    directory = home / ".claude-clientA"
    (directory / "projects" / "-x").mkdir(parents=True)
    (directory / "sessions").mkdir()
    (directory / ".claude.json").write_text(config("a1"))
    transcript = directory / "projects" / "-x" / f"{SESSION}.jsonl"
    transcript.write_text('{"type":"session-owner","organizationUuid":"o1"}\n')
    record = '{"sessionId":"%s","big":123456789012345678901234567890,"deep":%s}' % (SESSION, "[" * 400 + "]" * 400)
    (directory / "sessions" / "7.json").write_text(record)
    platform = "win32" if sys.platform == "win32" else "darwin" if sys.platform == "darwin" else "linux"
    inp = Inputs(env={}, cwd=str(home), home=str(home), platform=platform, fs=OsFs(), clock=SystemClock())
    (account,) = detect(inp).accounts
    assert account.name is None
    assert session_of_pid(inp, account, 7) == SESSION
    (plain,) = live_sessions(inp, account)
    assert plain.record is None
    (full,) = live_sessions(inp, account, records=True)
    assert full.record is not None and full.record["big"] == 123456789012345678901234567890
    transcript.chmod(0o000)
    try:
        (hit,) = locate_session(inp, SESSION, [account, account_at(inp, str(directory))], scan=False)
        assert hit.account is None and hit.cwd is None and hit.orgs_seen is None and hit.owner is None
    finally:
        transcript.chmod(0o600)
    with pytest.raises(MultiAccountError) as e:
        locate_session(inp, SESSION, [None])
    assert e.value.code == "ACCOUNT_NOT_FOUND"
    with pytest.raises(TypeError):
        locate_session(inp, SESSION, "work")


@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
def test_a_switch_changes_no_launch_env(platform: str) -> None:
    """Whatever leads to `~/.claude`: no account has a directory that goes through it, except as plain `claude`, and a
    switch changes nothing for a `launch_env` that sets `CLAUDE_CONFIG_DIR`. What this process has set itself is given
    again as it is."""
    win = platform == "win32"
    h, root, sep = ("C:\\Users\\p", "C:\\", "\\") if win else ("/home/p", "/", "/")

    def join(*parts: str) -> str:
        return sep.join(p.rstrip(sep) for p in parts)

    base = Inputs(
        env={}, cwd=h, home=h, platform=platform, fs=MemoryFs({}, platform=platform, case_insensitive=False, now=NOW),
        clock=FixedClock(NOW), case_insensitive=platform != "linux",
    )
    data = {"linux": join(h, ".local", "share"), "darwin": join(h, "Library", "Application Support"),
            "win32": join(h, "AppData", "Local")}[platform]
    data = join(data, "claude-code-multi-account")
    ident = "h.aaaaaaaaaaaa"

    def at(name: str) -> str:
        return join(h, ".claude" + name)

    home, work, aa = at(""), at("-work"), join(data, "homes", ident)
    dot, other, via = join(root, "srv", "dot"), join(root, "srv", "other"), join(root, "srv", "l")
    none: dict[str, Any] = {}
    file: dict[str, Any] = {"type": "file", "content": "{}"}
    folder: dict[str, Any] = {"type": "dir"}
    closed: dict[str, Any] = {"type": "dir", "unreadable": True}

    def link(to: str) -> dict[str, Any]:
        return {"type": "junction" if win else "symlink", "target": to}

    def config_link(d: str) -> dict[str, Any]:
        return {"type": "symlink", "target": join(d, ".claude.json")}

    choices: list[tuple[str, Sequence[dict[str, Any]]]] = [
        (home, [link(work), link(aa), link(dot), link(at("-abc")), link(at("-cur")), link(join(root, "srv", "gone"))]),
        (at(".json"), [none, file, config_link(work), config_link(aa)]),
        (work, [none, folder, link(aa), link(dot), closed]),
        (at("-abc"), [none, link(work), link(home), link(at("-cur"))]),
        (at("-cur"), [link(home), {"type": "symlink", "target": ".claude"}, link(via), link(at("-abc"))]),
        (at("-zed"), [none, link(aa)]),
        (aa, [none, folder, closed]),
        (via, [link(home)]),
        (dot, [folder, closed]),
    ]
    if platform == "darwin":
        choices.append((join(data, "aliases", "job"), [none, {"type": "file", "content": ident}]))
    total = 1
    for _, entries in choices:
        total *= len(entries)
    refs = ["default", "work", "abc", "cur", "zed", "job", ident]
    seen = followed = 0
    for m in random.Random(3).sample(range(total), 1500 if LONG else 60):
        tree: dict[str, dict[str, Any]] = {h: folder, join(other, ".claude.json"): file}
        n = m
        for where, entries in choices:
            entry = entries[n % len(entries)]
            if entry:
                tree[where] = entry
            n //= len(entries)
        for i, d in enumerate((work, aa, dot)):  # with and without a global config of its own
            if tree.get(d, none).get("type") == "dir" and m >> i & 1 == 0:
                tree[join(d, ".claude.json")] = file
        switched = {**tree, home: link(other)}
        kwargs: dict[str, Any] = {"platform": platform, "case_insensitive": base.case_insensitive, "now": NOW}
        before, after = MemoryFs(tree, **kwargs), MemoryFs(switched, **kwargs)
        inp = replace(base, fs=before)
        follows = tree[at("-cur")]["target"] != at("-abc") or tree.get(at("-abc"), none).get("target") == home
        if config_dir_key(inp, home) == home:
            continue  # ~/.claude is a loop: nothing can be started on it, and a path in the loop is only itself
        for value in ("", home, at("-cur"), work, dot):
            inp = replace(base, fs=before, env={"CLAUDE_CONFIG_DIR": value})

            def stays(what: str, directory: str) -> None:
                nonlocal seen
                if not directory or directory == value:
                    return
                seen += 1
                then = config_dir_key(replace(inp, fs=after), directory)
                assert config_dir_key(inp, directory) == then, (what, directory, value, tree)

            def account(what: str, a: DetectedAccount) -> None:
                nonlocal followed
                started = a.launch_env.set.get("CLAUDE_CONFIG_DIR", "")
                stays(what + " launch_env", started)
                if a.config_dir != home or (started and started != value):
                    stays(what + " config_dir", a.config_dir)
                if follows and "cur" in a.aliases:
                    followed += 1
                    assert a.name != "cur", (what, a, value, tree)

            found = None
            try:
                found = detect(inp)
            except MultiAccountError:
                pass
            if found is not None:
                for a in found.accounts:
                    account("detect", a)
                if found.current is not None:
                    account("current", found.current)
                if found.default is not None:
                    account("default", found.default)
                if not value:
                    assert found.current == found.default, (found, tree)
            for p in (home, at("-cur"), at("-abc"), work, aa, dot):
                account("account_at " + p, account_at(inp, p))
                credential_locations(inp, account_at(inp, p))
            for ref in refs:
                try:
                    account("select " + ref, select_accounts(inp, [ref])[0])
                except MultiAccountError:
                    pass
                try:
                    stays("env " + ref, env(inp, ref).set.get("CLAUDE_CONFIG_DIR", ""))
                except MultiAccountError:
                    pass
                try:
                    named = replace(inp, env={"CLAUDE_CODE_MULTI_ACCOUNT": ref})
                    stays("launch_env " + ref, launch_env(named).set.get("CLAUDE_CONFIG_DIR", ""))
                except MultiAccountError:
                    pass
            try:
                stays("launch_env", launch_env(inp).set.get("CLAUDE_CONFIG_DIR", ""))
            except MultiAccountError:
                pass
            state = slot(inp)
            assert not (state.state == "managed" and state.name == "cur"), (state, tree)
            for listing in (lambda: locate_session(inp, SESSION), lambda: sessions_for_all(inp, h)):
                try:
                    listing()
                except MultiAccountError:
                    pass
    assert seen > 300 and followed > 30, (seen, followed)


def test_variable_names_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    environ = {
        "claude_config_dir": "a", "Claude_Config_Dir": "b", "claude_code_multi_account": "lower",
        "CLAUDE_CODE_MULTI_ACCOUNT": "", "LocalAppData": "c", "UserProfile": "C:\\Users\\p", "Path": "p",
        "U\u017fER": "not ascii",
    }
    monkeypatch.setattr(inputs_module, "platform_name", lambda: "win32")
    got = from_process(environ)
    assert got.env == {
        "CLAUDE_CONFIG_DIR": "a", "CLAUDE_CODE_MULTI_ACCOUNT": "", "LOCALAPPDATA": "c", "USERPROFILE": "C:\\Users\\p",
        "Path": "p", "U\u017fER": "not ascii",
    }
    assert got.home == "C:\\Users\\p"
    change = LaunchEnv({"CLAUDE_CONFIG_DIR": "new"}, ["CLAUDE_CODE_MULTI_ACCOUNT"])
    assert apply_env(environ, change, "win32") == {
        "LocalAppData": "c", "UserProfile": "C:\\Users\\p", "Path": "p", "U\u017fER": "not ascii", "CLAUDE_CONFIG_DIR": "new",
    }
