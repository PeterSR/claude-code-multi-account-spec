"""Managed homes and aliases on the real filesystem, with the host's own platform value.

On Linux an alias is a symlink, on Windows a junction and on macOS a file in the data directory, so this
runs the code of every platform where it runs for real.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from claude_code_multi_account import (
    FixedClock,
    Inputs,
    MultiAccountError,
    OsFs,
    add_alias,
    create,
    env,
    homes,
    list_accounts,
    os_dirs,
    remove_alias,
    rename_alias,
    resolve,
    resolve_reference,
    valid_home_id,
    valid_reference,
)
from claude_code_multi_account.inputs import platform_name

NOW = datetime(2026, 10, 7, 12, 0, 0, tzinfo=timezone.utc)
PLATFORM = platform_name()


def _inp(tmp_path: Path) -> Inputs:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return Inputs(
        env={}, cwd=str(home), home=str(home), platform=PLATFORM, fs=OsFs(), clock=FixedClock(NOW),
        case_insensitive=PLATFORM != "linux",
    )


def _code(fn: object) -> str:
    with pytest.raises(MultiAccountError) as err:
        fn()  # type: ignore[operator]
    return err.value.code


def test_create_add_rename_list_and_remove_aliases(tmp_path: Path) -> None:
    inp = _inp(tmp_path)
    home, data = Path(inp.home), Path(os_dirs(inp).data)

    created = create(inp, "work")
    assert valid_home_id(created.home)
    assert created.config_dir == str(data / "homes" / created.home)
    assert json.loads((Path(created.config_dir) / ".claude-code-multi-account.json").read_text())["version"] == 1
    link = home / ".claude-work"
    if PLATFORM == "darwin":  # a link there would be a login of its own, so it is a file
        assert not os.path.lexists(link)
        assert (data / "aliases" / "work").read_text().strip() == created.home
    else:  # a symlink, or a junction on Windows, to the path the home really has
        assert OsFs().lstat(str(link)).is_link
        assert OsFs().readlink(str(link)) == created.config_dir

    assert add_alias(inp, "work", "caterflow").aliases == ["caterflow", "work"]
    accounts = {a.name: a for a in list_accounts(inp).accounts}
    assert sorted(accounts) == ["caterflow", "work"]  # plain claude has not been used here
    assert {accounts[n].home for n in ("caterflow", "work")} == {created.home}
    assert {accounts[n].config_dir for n in ("caterflow", "work")} == {created.config_dir}
    assert accounts["work"].state == "ok"
    assert (accounts["work"].alias_of, accounts["caterflow"].alias_of) == ("caterflow", None)

    (managed,) = [h for h in homes(inp) if h.kind == "managed"]
    assert (managed.id, managed.name, managed.aliases, managed.config_dir) == (
        created.home, "caterflow", ["caterflow", "work"], created.config_dir,
    )
    assert resolve_reference(inp, created.home).homes == ["caterflow"]
    assert resolve_reference(inp, "work").homes == ["work"]

    # launched by its own path, never through an alias, so that renaming one changes nothing
    delta = env(inp, "work")
    assert delta.set == {"CLAUDE_CONFIG_DIR": created.config_dir}
    assert "CLAUDE_CODE_MULTI_ACCOUNT" in delta.unset
    res = resolve(replace(inp, env={"CLAUDE_CONFIG_DIR": created.config_dir}))
    assert (res.account, res.home, res.canonical) == ("caterflow", created.home, True)

    assert rename_alias(inp, "caterflow", "bigco").aliases == ["bigco", "work"]
    assert _code(lambda: resolve_reference(inp, "caterflow")) == "ACCOUNT_NOT_FOUND"
    assert resolve_reference(inp, created.home).homes == ["bigco"]

    assert remove_alias(inp, "work").aliases == ["bigco"]
    assert [a.name for a in list_accounts(inp).accounts] == ["bigco"]
    assert _code(lambda: remove_alias(inp, "bigco")) == "LAST_ALIAS"  # the home is never removed with its last name
    assert Path(created.config_dir).is_dir()
    assert not (data / "aliases.lock").exists()
    assert _code(lambda: create(inp, "bigco")) == "ACCOUNT_EXISTS"
    assert _code(lambda: add_alias(inp, "default", "other")) == "HOME_NOT_MANAGED"


@pytest.mark.skipif(sys.platform != "darwin", reason="a link next to an alias file is a macOS matter")
def test_a_link_next_to_an_alias_file_is_only_made_when_asked_for(tmp_path: Path) -> None:
    inp = _inp(tmp_path)
    home, data = Path(inp.home), Path(os_dirs(inp).data)
    created = create(inp, "work")
    assert add_alias(inp, "work", "linked", link=True).aliases == ["linked", "work"]
    assert os.readlink(home / ".claude-linked") == created.config_dir
    assert (data / "aliases" / "linked").read_text().strip() == created.home  # the file is there as well
    assert [a.name for a in list_accounts(inp).accounts] == ["linked", "work"]

    assert rename_alias(inp, "linked", "moved").aliases == ["moved", "work"]
    assert os.readlink(home / ".claude-moved") == created.config_dir  # the link moves with its alias
    assert not os.path.lexists(home / ".claude-linked")

    remove_alias(inp, "moved", link=True)  # only the link
    assert not os.path.lexists(home / ".claude-moved")
    assert resolve_reference(inp, "moved").homes == ["moved"]


def test_forms_of_a_reference() -> None:
    uuid = "0123abcd-4567-89ab-cdef-0123456789ab"
    for good in ("work", "default", "h.0123456789ab", uuid, f"{uuid}.{uuid}"):
        assert valid_reference(good), good
    for bad in ("", "Work", "h.0123456789AB", "h.0123456789a", "h.0123456789abc", f"{uuid}.", f"{uuid}.{uuid}.{uuid}", f"{uuid}\n", "work\n", "a b"):
        assert not valid_reference(bad), bad
    assert valid_home_id("h.0123456789ab") and not valid_home_id("h.0123456789ab\n")
