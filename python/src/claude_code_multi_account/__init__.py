"""Python library for the claude-code-multi-account spec (Part A and building blocks B1 to B8).

A program that has to work with one account and with several needs `from_process`, `detect`, `launch_env` and
`apply_env`, and nothing else:

- which accounts there are: the `accounts` of `detect`;
- start Claude Code on the account that applies in the working directory: `launch_env`;
- start it on an account that the user has chosen: the `launch_env` of the account that `select_accounts` gives for its
  name. Not `env`, which takes any name, so that a mistyped one starts Claude Code signed out in a new directory;
- find the sessions of a project in every account: `sessions_for_all`. All sessions: `all_sessions`;
- go on with a session that has an id: `find_session`. Before an account goes on with it: `organizations_of`;
- tell which account a running Claude Code works on: `account_of_process`;
- tell which account a hook or a status line is called for: `account_of_hook`;
- tell which account a transcript belongs to, for a program with an index of its own: `account_of_file`.

Show an account by its `label`, and check its `overridden_by` before saying that its login is used.

The other operations are for tools that manage accounts.

Read what every account on this machine holds:

    claude = detect(from_process())  # CLAUDE_NOT_FOUND where Claude Code has not been used
    for account in claude.accounts:
        print(account.label, account.config_dir)

Start Claude Code on the account that applies in the working directory. When `launch_env` fails, do not start it: it
would run on the wrong account:

    inp = from_process()
    launch = launch_env(inp)
    subprocess.run(["claude"], env=apply_env(dict(os.environ), launch, inp.platform))

Start it on an account that the user has chosen by name:

    account = select_accounts(inp, ["work"])[0]  # ACCOUNT_NOT_FOUND for a name that does not exist
    if account.overridden_by:
        print("this login is replaced by", account.overridden_by)  # such as an API key in the environment
    subprocess.run(["claude"], env=apply_env(dict(os.environ), account.launch_env, inp.platform))

Find the sessions of the project in the working directory, or every session, in every account:

    for s in sessions_for_all(inp, inp.cwd):
        print(s.config_dir, s.id)
    found = all_sessions(inp)
    for s in found.sessions:
        print(s.mtime, s.transcript_path)
    for path in found.unread:
        print("cannot be read, so sessions may be missing:", path)

Tell which account each transcript of an index belongs to:

    accounts = detect(inp, logins=False)
    for path in sys.argv[1:]:
        account = account_of_file(inp, path, logins=False, detected=accounts)
        if account is not None:  # to resume it, start Claude Code with account.launch_env
            print(account.label, path)
"""

from .aliases import add_alias, remove_alias, rename_alias
from .create import create
from .detect import account_at, config_dir_key, detect
from .discover import list_accounts, select_accounts
from .env import credential_locations, env
from .errors import MultiAccountError
from .fileof import account_of_file
from .find import find_session
from .fs import Fs, FsError, Stat
from .handover import handover_session
from .homes import confirm_login, homes, resolve_reference
from .hops import ancestors, hops_of, move_session, plan_move
from .hook import account_of_hook
from .identity import credentials, identity, identity_for, usage, usage_for
from .inputs import (
    EmptyProcessTable,
    Inputs,
    ProcessInfo,
    ProcessTable,
    ResolveOptions,
    from_process,
)
from .launch import EnvChange, apply_env, launch_env
from .limits import (
    available,
    available_at,
    clear_limited,
    limits,
    mark_limited,
    mark_limited_for,
)
from .locate import locate_session
from .login import login, login_for
from .mapping import map_config_dir
from .marker import parse_marker
from .memfs import MemoryFs
from .models import (
    Account,
    AccountList,
    AccountSession,
    AliasResult,
    AllSessions,
    Ancestor,
    ConfigDirMapping,
    ConfirmedLogin,
    Conflict,
    Created,
    CredentialLocation,
    Credentials,
    Detected,
    DetectedAccount,
    EnvDelta,
    FoundSession,
    HandoverResult,
    Home,
    Identity,
    Keychain,
    LaunchEnv,
    LaunchResult,
    LimitEntry,
    Limits,
    Login,
    Marker,
    MovePlan,
    MoveResult,
    Organization,
    Organizations,
    HookAccount,
    OsDirs,
    ProcessAccount,
    Resolution,
    ResolvedReference,
    Resume,
    Session,
    SessionCopy,
    SessionLocation,
    SessionOwner,
    SessionRef,
    SlotState,
    SpecError,
    SpecWarning,
    UnavailableAccount,
    UnreadPath,
    Usage,
    UsageLogin,
    UsageReport,
)
from .naming import canonical_path
from .organizations import organizations_of
from .osdirs import os_dirs
from .osfs import OsFs
from .place import AccountArg, AccountPlace
from .pools import next_from, next_in_pool, pick, pick_from, pool_members
from .processaccount import account_of_process
from .projects import all_sessions, project_slug, sessions_for, sessions_for_all
from .references import valid_home_id, valid_reference
from .reserved import reserved_names
from .resolve import resolve
from .sessionref import format_session_ref, parse_session_ref
from .sessions import live_sessions, session_of_pid
from .signals import limit_from_status_line, limit_from_usage
from .slot import activate, adopt, slot
from .specfile import claim, spec_file, unclaim, update_spec_file
from .timeutil import Clock, FixedClock, SystemClock
from .usage import publish_usage

__all__ = [
    "account_of_file", "all_sessions", "AllSessions",
    "find_session", "FoundSession", "SessionCopy", "organizations_of", "Organization", "Organizations",
    "account_of_process", "ProcessAccount", "account_of_hook", "HookAccount", "UnreadPath",
    "detect", "account_at", "config_dir_key", "launch_env", "apply_env", "Detected", "DetectedAccount",
    "UnavailableAccount", "LaunchResult", "AccountArg", "AccountPlace", "EnvChange",
    "Ancestor", "MovePlan", "MoveResult", "Resume", "ancestors", "move_session", "plan_move", "hops_of",
    "AccountSession", "SessionLocation", "SessionOwner", "SessionRef", "format_session_ref", "limit_from_status_line",
    "Login", "login", "login_for",
    "Home", "ResolvedReference", "AliasResult", "ConfirmedLogin", "resolve_reference", "homes", "add_alias",
    "rename_alias", "remove_alias", "confirm_login", "valid_reference", "valid_home_id",
    "UsageLogin", "UsageReport", "publish_usage", "select_accounts", "limit_from_usage",
    "locate_session", "parse_session_ref", "sessions_for_all",
    "available_at", "claim", "identity_for", "limits", "pool_members", "project_slug", "session_of_pid",
    "sessions_for", "spec_file", "unclaim", "update_spec_file", "usage_for",
    "HandoverResult", "LimitEntry", "Limits", "SlotState", "activate", "adopt", "available", "clear_limited",
    "handover_session", "mark_limited", "mark_limited_for", "next_from", "next_in_pool", "pick", "pick_from", "slot",
    "Account", "AccountList", "Clock", "ConfigDirMapping", "Conflict", "Created", "CredentialLocation",
    "Credentials", "EmptyProcessTable", "EnvDelta", "FixedClock", "Fs", "FsError", "Identity", "Inputs",
    "Keychain", "LaunchEnv", "Marker", "MemoryFs", "MultiAccountError", "OsDirs", "OsFs", "ProcessInfo",
    "ProcessTable", "Resolution", "ResolveOptions", "Session", "SpecError", "SpecWarning", "Stat",
    "SystemClock", "Usage", "canonical_path", "create", "credential_locations", "credentials", "env",
    "from_process", "identity", "list_accounts", "live_sessions", "map_config_dir", "os_dirs", "parse_marker",
    "reserved_names", "resolve", "usage",
]
