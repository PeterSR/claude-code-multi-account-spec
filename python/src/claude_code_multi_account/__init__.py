"""Python library for the claude-code-multi-account spec (Part A and building blocks B1 to B7)."""

from .aliases import add_alias, remove_alias, rename_alias
from .create import create
from .detect import account_at, config_dir_key, detect
from .discover import list_accounts, select_accounts
from .env import credential_locations, env
from .errors import MultiAccountError
from .fs import Fs, FsError, Stat
from .handover import handover_session
from .homes import confirm_login, homes, resolve_reference
from .hops import ancestors, hops_of, move_session, plan_move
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
    OsDirs,
    Resolution,
    ResolvedReference,
    Resume,
    Session,
    SessionLocation,
    SessionOwner,
    SessionRef,
    SlotState,
    SpecError,
    SpecWarning,
    UnavailableAccount,
    Usage,
    UsageLogin,
    UsageReport,
)
from .naming import canonical_path
from .osdirs import os_dirs
from .osfs import OsFs
from .place import AccountArg, AccountPlace
from .pools import next_from, next_in_pool, pick, pick_from, pool_members
from .projects import project_slug, sessions_for, sessions_for_all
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
