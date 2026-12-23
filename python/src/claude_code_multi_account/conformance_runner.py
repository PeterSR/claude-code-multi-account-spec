"""Conformance runner: reads one case on stdin, writes one JSON object on stdout.

Run as `python -m claude_code_multi_account.conformance_runner`. It builds the fake world from the
case (in-memory filesystem, fixed clock, fake process table) and calls the public API.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import (
    FixedClock,
    account_at,
    ancestors,
    apply_env,
    config_dir_key,
    detect,
    launch_env,
    LaunchEnv,
    move_session,
    plan_move,
    hops_of,
    LimitEntry,
    Inputs,
    MemoryFs,
    MultiAccountError,
    ProcessInfo,
    ResolveOptions,
    activate,
    adopt,
    available,
    available_at,
    canonical_path,
    claim,
    credentials,
    clear_limited,
    create,
    credential_locations,
    env,
    format_session_ref,
    handover_session,
    identity,
    identity_for,
    limit_from_status_line,
    limit_from_usage,
    Login,
    add_alias,
    confirm_login,
    homes,
    login,
    login_for,
    select_accounts,
    account_of_file,
    account_of_hook,
    account_of_process,
    find_session,
    organizations_of,
    all_sessions,
    publish_usage,
    limits,
    locate_session,
    parse_session_ref,
    pool_members,
    os_dirs,
    project_slug,
    session_of_pid,
    sessions_for,
    sessions_for_all,
    spec_file,
    unclaim,
    update_spec_file,
    usage_for,
    list_accounts,
    live_sessions,
    map_config_dir,
    mark_limited,
    mark_limited_for,
    next_from,
    next_in_pool,
    pick_from,
    parse_marker,
    pick,
    remove_alias,
    rename_alias,
    reserved_names,
    resolve,
    resolve_reference,
    slot,
    usage,
)
from .models import DetectedAccount, Usage, UsageReport, jsonable
from .timeutil import parse_time

WRITE_OPS = {"add_alias", "rename_alias", "remove_alias", "confirm_login", "publish_usage", "move_session", "update_spec_file", "claim", "unclaim", "create", "handover_session", "mark_limited", "clear_limited", "adopt", "activate"}


class _FakeProcessTable:
    def __init__(self, table: Mapping[str, Mapping[str, Any]]) -> None:
        self._table = table

    def environ(self, pid: int) -> Mapping[str, str] | None:
        row = self._table.get(str(pid))
        return None if row is None else row.get("env")

    def lookup(self, pid: int) -> ProcessInfo | None:
        row = self._table.get(str(pid))
        if row is None:
            return None
        return ProcessInfo(row["pidDomain"], row.get("procStart"), row.get("procStartFt"), bool(row.get("lookupError")))


def _reserved(case: Mapping[str, Any]) -> tuple[str, ...]:
    if case.get("reserved") is not None:
        return tuple(case["reserved"])
    root = os.environ.get("CONFORMANCE_REPO_ROOT") or "."
    return reserved_names(Path(root) / "spec" / "reserved.json")


def _build(case: Mapping[str, Any]) -> tuple[Inputs, MemoryFs]:
    now = parse_time(case["now"])
    opts = case.get("options", {})
    fs = MemoryFs(
        case["fs"],
        platform=case["platform"],
        case_insensitive=case["caseInsensitive"],
        now=now,
        extra_roots=[case["home"]] + ([case["cwd"]] if case["cwd"] is not None else []),
    )
    inp = Inputs(
        env=case["env"],
        cwd=case["cwd"],
        home=case["home"],
        platform=case["platform"],
        fs=fs,
        clock=FixedClock(now),
        processes=_FakeProcessTable(case.get("processes", {})),
        caller_pid_domain=case.get("callerPidDomain", "host-1"),
        reserved=_reserved(case),
        user_name=opts.get("userName"),
        can_create_symlinks=opts.get("canCreateSymlinks", True),
        case_insensitive=case["caseInsensitive"],
        temp_suffix=lambda: "1234.abcdef012345",
        home_id=lambda: "h.0123456789ab",
    )
    return inp, fs


def _entry(e: Mapping[str, Any]) -> LimitEntry:
    return LimitEntry(e.get("window"), e.get("model"), e.get("until"), e.get("reason"), e.get("updatedBy"))  # type: ignore[arg-type]


def _usage(u: Mapping[str, Any] | None) -> Usage | None:
    return None if u is None else Usage("test", u["fetchedAt"], u["data"], u["windows"], u["stale"], u.get("limits", []))


def _login(v: Mapping[str, Any] | None) -> Login | None:
    return None if v is None else Login(v.get("accountUuid"), v.get("organizationUuid"))  # type: ignore[arg-type]


def _report(r: Mapping[str, Any] | None) -> UsageReport | None:
    return None if r is None else UsageReport(r.get("source"), r.get("fetchedAt"), r.get("windows"), r.get("limits", []))  # type: ignore[arg-type]


def _signal(e: LimitEntry) -> dict[str, Any]:
    return {"window": e.window, "model": e.model, "until": e.until, "reason": e.reason}


def _account(inp: Inputs, args: Mapping[str, Any]) -> DetectedAccount | None:
    """The account a case gives in place of a name: from `account_at`, or from `detect`, the current one or the one
    with the given key."""
    if args.get("at"):
        return account_at(inp, args["at"])
    found = detect(inp)
    if args["detect"] == "current":
        return found.current
    return next((a for a in found.accounts if a.key == args["detect"]), None)


def _accounts(inp: Inputs, items: list[Any] | None) -> list[Any] | None:
    """The `accounts` of a case: references, and objects that say which account object they stand for."""
    if items is None:
        return None
    return [_account(inp, x) if isinstance(x, dict) else x for x in items]


def _on(inp: Inputs, args: Mapping[str, Any]) -> Any:
    """The `on` of `find_session`: left out, a reference, or an account object, None when there is no such account."""
    if "on" not in args:
        return ...
    on = args["on"]
    return _account(inp, on) if isinstance(on, dict) else on


def _organizations(inp: Inputs, ref: str, account: Any) -> Any:
    """`organizations_of` for the session that a reference finds."""
    found = find_session(inp, ref, logins=False)
    assert found is not None, f"no session {ref}"
    return organizations_of(inp, found.session, account)


def _run_op(inp: Inputs, case: Mapping[str, Any]) -> Any:
    op = case["op"]["name"]
    args = case["op"].get("args", {})
    o = case.get("options", {})
    options = ResolveOptions(
        trust_repo_markers=bool(o.get("trustRepoMarkers", False)),
        ignore_hook_env=bool(o.get("ignoreHookEnv", False)),
        ceiling_dirs=tuple(o.get("ceilingDirs", [])),
    )
    if "source" in args and op == "usage":
        inp = replace(inp, usage_source=lambda who: _report(args["source"].get(f"{who.login.account_uuid}.{who.login.organization_uuid}" if who.login else "")))
    logins = args.get("logins", True) is not False
    if args.get("detect") or args.get("at"):
        account = _account(inp, args)
        on_account: dict[str, Callable[[], Any]] = {
            "login": lambda: login(inp, account),
            "identity": lambda: identity(inp, account),
            "usage": lambda: usage(inp, account),
            "credentials": lambda: credentials(inp, account),
            "limits": lambda: limits(inp, account),
            "available": lambda: {"available": available(inp, account, args.get("model"))},
            "available_at": lambda: {"availableAt": available_at(inp, account, args.get("model"))},
            "mark_limited": lambda: mark_limited(inp, account, _entry(args["entry"])),
            "clear_limited": lambda: clear_limited(inp, account, args["window"], args.get("model")),
            "live_sessions": lambda: {"sessions": live_sessions(inp, account, bool(args.get("records")))},
            "session_of_pid": lambda: {"sessionId": session_of_pid(inp, account, args["pid"])},
            "credential_locations": lambda: {"locations": credential_locations(inp, account)},
            "sessions_for": lambda: {"sessions": sessions_for(inp, account, args["cwd"])},
            "organizations_of": lambda: _organizations(inp, args["ref"], account),
        }
        return on_account[op]()
    ops: dict[str, Callable[[], Any]] = {
        "canonical_path": lambda: {"path": canonical_path(inp.home, args["name"], inp.platform)},
        "discover": lambda: list_accounts(inp),
        "resolve": lambda: resolve(inp, options),
        "detect": lambda: detect(inp, logins),
        "account_at": lambda: account_at(inp, args["dir"], logins),
        "account_of_file": lambda: {"account": account_of_file(
            inp, args["path"], logins, detect(inp, logins=False) if args.get("detected") else None
        )},
        "all_sessions": lambda: all_sessions(inp),
        "find_session": lambda: find_session(inp, args["id"], args.get("lastOn"), _on(inp, args), logins),
        "account_of_hook": lambda: account_of_hook(inp, args["payload"], logins),
        "account_of_process": lambda: account_of_process(inp, args["pid"], logins),
        "organizations_of": lambda: _organizations(inp, args["ref"], args["to"]),
        "launch_env": lambda: launch_env(inp, options),
        "apply_env": lambda: {"env": apply_env(args["env"], LaunchEnv(args["change"]["set"], args["change"]["unset"]), inp.platform)},
        "config_dir_key": lambda: {"key": config_dir_key(inp, args["dir"])},
        "map_config_dir": lambda: map_config_dir(inp, args["value"]),
        "parse_marker": lambda: parse_marker(inp.fs, args["path"]),
        "create": lambda: create(inp, args["name"]),
        "env": lambda: env(inp, args["name"], bool(args.get("clearAuthOverrides"))),
        "credential_locations": lambda: {"locations": credential_locations(inp, args["name"])},
        "identity": lambda: identity_for(inp, resolve(inp, options)) if args.get("resolve") else identity(inp, args["name"]),
        "login": lambda: login_for(inp, resolve(inp, options)) if args.get("resolve") else login(inp, args["name"]),
        "resolve_reference": lambda: resolve_reference(inp, args["ref"]),
        "homes": lambda: {"homes": homes(inp)},
        "add_alias": lambda: add_alias(inp, args["ref"], args["alias"], bool(args.get("link"))),
        "rename_alias": lambda: rename_alias(inp, args["alias"], args["to"]),
        "remove_alias": lambda: remove_alias(inp, args["alias"], bool(args.get("link"))),
        "confirm_login": lambda: confirm_login(inp, args["ref"]),
        "usage": lambda: usage_for(inp, resolve(inp, options)) if args.get("resolve") else usage(inp, args["name"]),
        "limits": lambda: limits(inp, args["name"]),
        "available_at": lambda: {"availableAt": available_at(inp, args["name"], args.get("model"))},
        "pool_members": lambda: {"members": pool_members(inp, args["pool"])},
        "session_of_pid": lambda: {"sessionId": session_of_pid(inp, args["name"], args["pid"])},
        "os_dirs": lambda: os_dirs(inp),
        "project_slug": lambda: {"slug": project_slug(args["cwd"])},
        "sessions_for": lambda: {"sessions": sessions_for(inp, args["name"], args["cwd"])},
        "spec_file": lambda: spec_file(inp, args["name"]),
        "update_spec_file": lambda: update_spec_file(inp, args["name"], args["patch"]),
        "claim": lambda: claim(inp, args["name"], args["dir"]),
        "unclaim": lambda: unclaim(inp, args["name"], args["dir"]),
        "credentials": lambda: credentials(inp, args["name"]),
        "pick_from": lambda: {"account": pick_from(inp, args["candidates"], args.get("model"))},
        "next_from": lambda: {
            "account": next_from(inp, args["candidates"], args["current"], args.get("model"))
        },
        "handover_session": lambda: handover_session(
            inp, args["id"], args["from"], args["to"], bool(args.get("overwrite")), bool(args.get("force")),
            bool(args.get("fastForward")),
        ),
        "plan_move": lambda: plan_move(inp, args["ref"], args["to"]),
        "move_session": lambda: move_session(inp, args["ref"], args["to"], bool(args.get("force"))),
        "hops_of": lambda: {"hops": hops_of(inp, args["ref"])},
        "ancestors": lambda: {"entries": ancestors(inp, args["ref"])},
        "parse_session_ref": lambda: parse_session_ref(args["ref"]),
        "format_session_ref": lambda: {"ref": format_session_ref(args["account"], args["sessionId"])},
        "locate_session": lambda: {"entries": locate_session(
            inp, args["id"], _accounts(inp, args.get("accounts")), args.get("scan", True) is not False
        )},
        "sessions_for_all": lambda: {"sessions": sessions_for_all(inp, args["cwd"])},
        "select_accounts": lambda: {"accounts": select_accounts(inp, args.get("names"), logins)},
        "publish_usage": lambda: {"path": publish_usage(inp, _login(args["login"]), _report(args["report"]))},  # type: ignore[arg-type]
        "limit_from_usage": lambda: {"entries": [_signal(e) for e in limit_from_usage(_usage(args["usage"]), parse_time(case["now"]))]},
        "limit_from_status_line": lambda: {"entries": [_signal(e) for e in limit_from_status_line(args["payload"], parse_time(case["now"]))]},
        "mark_limited": lambda: mark_limited_for(inp, resolve(inp, options), _entry(args["entry"])) if args.get("resolve") else mark_limited(inp, args["name"], _entry(args["entry"])),
        "clear_limited": lambda: clear_limited(inp, args["name"], args["window"], args.get("model")),
        "available": lambda: {"available": available(inp, args["name"], args.get("model"))},
        "pick": lambda: {"account": pick(inp, args["pool"], args.get("model"))},
        "next": lambda: {"account": next_in_pool(inp, args["pool"], args["current"], args.get("model"))},
        "slot": lambda: slot(inp),
        "adopt": lambda: adopt(inp, args["name"], bool(args.get("force")), args.get("exemptPids", [])),
        "activate": lambda: activate(inp, args["name"], bool(args.get("force")), args.get("exemptPids", [])),
        "live_sessions": lambda: {"sessions": live_sessions(inp, args["name"], bool(args.get("records")))},
    }
    if op not in ops:
        raise NotImplementedError(f"op {op!r} is not implemented")
    return ops[op]()


def main() -> int:
    case = json.load(sys.stdin)
    inp, fs = _build(case)
    out: dict[str, Any] = {}
    try:
        out["result"] = jsonable(_run_op(inp, case))
    except MultiAccountError as e:
        out["error"] = {"code": e.code, "path": e.path, "message": e.message}
        if e.target:
            out["error"]["target"] = e.target
    if case["op"]["name"] in WRITE_OPS:
        out["fs"] = fs.dump()
    sys.stdout.flush()
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8", "backslashreplace"))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
