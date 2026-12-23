"""Result types. Field names are snake_case; JSON form is camelCase (see `jsonable`)."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any, ClassVar

_WARNING_MESSAGES = {
    "EMPTY_ENV": "an empty environment variable is treated as unset",
    "ENV_NOT_APPLIED": "CLAUDE_CODE_MULTI_ACCOUNT was not applied: claude ignores it",
    "NON_CANONICAL_CONFIG_DIR": "CLAUDE_CONFIG_DIR is not the canonical path of its account",
    "NOT_A_DIRECTORY": "an account entry is not a directory",
    "MARKER_IGNORED_IN_REPO": "a marker file in a git repository was ignored",
    "RESERVED_NAME": "this account name is reserved",
    "CANDIDATE_UNAVAILABLE": "a later marker list entry is not a usable account",
    "LOGIN_MISMATCH": "another account is signed in than the one this home is meant for",
    "LOGIN_UNKNOWN": "who is signed in cannot be checked: the global config cannot be read",
    "CWD_UNAVAILABLE": "the working directory is gone, so which account it belongs to is not known",
    "ACCOUNT_UNAVAILABLE": "this account cannot be looked into, so whether it claims the working directory is not known",
    "NAME_NOT_USABLE": "Claude Code has run on this directory, but its name cannot be the name of an account",
    "LISTING_FAILED": "this directory cannot be listed, so accounts may be missing",
    "CONFIG_DIR_MISSING": "CLAUDE_CONFIG_DIR does not name a directory that is there",
    "CONFIG_DIR_REDIRECTED": "the settings of this account set CLAUDE_CONFIG_DIR, so its sessions are elsewhere",
    "DEFAULT_UNUSED": "no account applies and ~/.claude is not in use: Claude Code will ask for a sign-in",
}


@dataclass(frozen=True)
class SpecWarning:
    """A non-fatal finding `{code, message, path?, target?, state?}`. Only `CONFIG_DIR_REDIRECTED` has a `target`: where
    the sessions of the account are, as its settings say. Only `ACCOUNT_UNAVAILABLE` has a `state`: "gone",
    "unreadable" or "conflict". For "gone" a program need not stop."""

    _omit_none: ClassVar[bool] = True

    code: str
    path: str | None = None
    message: str | None = None
    target: str | None = None
    state: str | None = None

    def __post_init__(self) -> None:
        if self.message is None:
            object.__setattr__(self, "message", _WARNING_MESSAGES.get(self.code, self.code))


def sort_warnings(warnings: list[SpecWarning]) -> list[SpecWarning]:
    """The order of every result: those without a path first, as they were found, then by path and code."""

    def key(w: SpecWarning) -> tuple[bool, bytes, str]:
        if not w.path:
            return False, b"", ""
        # bytewise; a path can hold what the file system gave and UTF-8 does not
        return True, w.path.encode("utf-8", "surrogatepass"), w.code

    return sorted(warnings, key=key)


@dataclass(frozen=True)
class SpecError:
    code: str
    path: str


@dataclass(frozen=True)
class Account:
    """One entry of `list_accounts`. `home` is the id of a managed home, else None."""

    name: str
    home: str | None
    config_dir: str
    state: str  # "ok" | "gone" | "unreadable" | "conflict"
    has_spec_file: bool
    has_global_config: bool
    alias_of: str | None
    spec_error: SpecError | None
    warnings: list[SpecWarning] = field(default_factory=list)


@dataclass(frozen=True)
class Conflict:
    path: str
    accounts: list[str]


@dataclass(frozen=True)
class AccountList:
    accounts: list[Account]
    conflicts: list[Conflict]
    warnings: list[SpecWarning]


@dataclass(frozen=True)
class LaunchEnv:
    """A change to the environment that starts Claude Code on an account: variables to set and to unset. Apply all
    of it, with `apply_env`."""

    set: dict[str, str]
    unset: list[str]


@dataclass(frozen=True)
class EnvDelta:
    """`env()` result: a `LaunchEnv` plus what would still override the login."""

    set: dict[str, str]
    unset: list[str]
    overridden_by: list[str]


@dataclass(frozen=True)
class Resolution:
    """A4 result. `account` is a name, or the id of a managed home without one; `home` is the id of a managed home."""

    account: str | None
    home: str | None
    pool: str | None
    config_dir: str | None
    canonical: bool
    reason: str | None
    source: str
    matched_path: str | None
    exists: bool
    alias_of: str | None
    candidates: list[str]
    applied: bool
    global_config: str | None
    launch_env: LaunchEnv | None
    overridden_by: list[str]
    ignored_markers: list[str]
    warnings: list[SpecWarning]


@dataclass(frozen=True)
class ConfigDirMapping:
    account: str | None
    canonical: bool
    reason: str | None
    warnings: list[SpecWarning]


@dataclass(frozen=True)
class Marker:
    kind: str  # "none" | "account" | "default" | "pool" | "list"
    name: str | None = None
    pool: str | None = None
    candidates: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Created:
    """A new managed home: its first alias, its id and its path."""

    name: str
    home: str
    config_dir: str


@dataclass(frozen=True)
class Keychain:
    service: str
    account: str


@dataclass(frozen=True)
class CredentialLocation:
    """One place Claude Code looks for the login: exactly one field is set."""

    _omit_none: ClassVar[bool] = True

    file: str | None = None
    keychain: Keychain | None = None
    credential_manager: dict[str, Any] | None = None


@dataclass(frozen=True)
class Identity:
    email_address: str | None
    account_uuid: str | None
    organization_name: str | None
    organization_uuid: str | None
    organization_type: str | None
    billing_type: str | None
    user_rate_limit_tier: str | None
    organization_rate_limit_tier: str | None


@dataclass(frozen=True)
class Login:
    """Who is signed in, by Claude Code's own ids (B2). Both are needed: one account can belong to
    several organizations, each with its own plan and limits."""

    account_uuid: str
    organization_uuid: str


@dataclass(frozen=True)
class DetectedAccount:
    """An account as `detect`, `select_accounts` and `account_at` describe it. Give it to an operation in place of a
    name (`login`, `usage`, `sessions_for`, ...) to read its data, and its `launch_env` to `apply_env` to start
    Claude Code on it.

    `name` is None for the kind `custom`. `label` is what to show to a person: the name, or the directory of an account
    without one; it is not a reference. `projects_dir` is where its transcripts are, links followed: two accounts can
    share one, it may not exist, and a path found by walking it goes to `account_of_file`. `overridden_by` names what
    still replaces the login when Claude Code is started with `launch_env`, such as an API key in the environment;
    empty when nothing does, and None when it was not read, which is so only with `logins=False`. `home` is the id of a managed home. `kind` is
    `managed`, `plain`, `default` or `custom`; most programs do not need it. `config_dir` holds its sessions and
    settings: do not export it as `CLAUDE_CONFIG_DIR`, use `launch_env`. `global_config` is the path of its
    `.claude.json`, which may not exist. Store data about the account under `key`.
    """

    name: str | None
    home: str | None
    kind: str
    aliases: list[str]
    config_dir: str
    global_config: str
    login: Login | None  # who is signed in there; two accounts can have the same one
    launch_env: LaunchEnv
    key: str
    # about the directory: "ok", "gone" or "unreadable". "gone": nothing is there now, or what is there is no directory;
    # that is normal for `default` and a new account. Keep what you stored about it. "unreadable": nobody can tell now,
    # for example because a drive is not mounted: do not take another account in its place. Only `account_at`,
    # `account_of_file` and `account_of_hook` give it
    state: str | None = None
    label: str = ""
    projects_dir: str = ""
    overridden_by: list[str] | None = None
    _omit_if_none: ClassVar[tuple[str, ...]] = ("state",)


@dataclass(frozen=True)
class UnavailableAccount:
    """A directory or link that is there and cannot be looked into. `state` is `gone` (nothing is there now, mostly a
    link to a deleted directory), `unreadable` (such as one on a drive that is not mounted) or `conflict`. A program
    that deletes data about accounts it no longer finds has to keep that of these."""

    name: str | None
    home: str | None
    kind: str
    config_dir: str
    state: str
    key: str
    label: str = ""  # what to show to a person, as in `DetectedAccount`


@dataclass(frozen=True)
class Detected:
    """The result of `detect` (A2).

    `accounts` are the accounts to read, each directory once. `current` is the account this process runs on, None
    when it is on none; its directory is in `accounts` too, or in `unavailable`, and its `global_config`, `login`
    and `launch_env` are the ones in use now. `complete` says that everything could be listed, `unavailable` is empty
    and `CLAUDE_CONFIG_DIR` does not name a missing directory. It says nothing about custom directories, except the
    one this process runs on.

    Delete a record you have stored when you have just read the directory it came from and the record is not in it.
    An account that is not in `accounts` is no reason to delete, since the empty mount point of a drive that is not
    mounted cannot be told from a directory that has not been used. For data you cannot tie to a directory you read,
    `complete` must be True as well.
    """

    accounts: list[DetectedAccount]
    current: DetectedAccount | None
    default: DetectedAccount | None
    unavailable: list[UnavailableAccount]
    complete: bool
    warnings: list[SpecWarning]


@dataclass(frozen=True)
class LaunchResult:
    """The result of `launch_env` (B1): the change to the environment (`set`, `unset`, for `apply_env`) and what it
    is about.

    `account` is the name of the account, None when `CLAUDE_CONFIG_DIR` names a directory without one. When what
    applies is `default` and `~/.claude` leads to a named account, it is that name, and the login that runs can be
    another: take it from `detect(...).current`. `source` is `env`, `config-dir`, `marker-file`, `claim` or
    `default`. `candidates` are the accounts there were to choose from when a marker names several or a pool.
    `overridden_by` lists what replaces the login of the account and is still there after the change.
    """

    set: dict[str, str]
    unset: list[str]
    account: str | None
    source: str
    candidates: list[str]
    warnings: list[SpecWarning]
    overridden_by: list[str]


@dataclass(frozen=True)
class UsageLogin:
    """Whose usage is wanted from an `Inputs.usage_source`. Either can be None when it is not known."""

    account: str | None
    login: Login | None


@dataclass(frozen=True)
class UsageReport:
    """What a usage provider says about one login (B2). Any program that knows can be a provider.

    `fetched_at` is an RFC 3339 instant; `windows` maps Claude Code's window keys, such as
    `five_hour`, to `{"utilization": percent or None, "resetsAt": RFC 3339 or None}`. `limits` is for a provider
    that knows them, as in `Usage`; without it, model limits that have no window of their own are not reported.
    """

    source: str
    fetched_at: str
    windows: dict[str, dict[str, Any]]
    limits: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class Usage:
    """`source` is a provider's name or `claude-code`; `data` is Claude Code's cache verbatim, else None.

    `limits` holds the meters Claude Code reports by kind, which also name limits of one model:
    `{"kind", "scopeKey", "percent", "resetsAt"}`, where all but `kind` can be None.
    """

    source: str
    fetched_at: str | None
    data: dict[str, Any] | None
    windows: dict[str, dict[str, Any]]
    stale: bool
    limits: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class Credentials:
    """Stored OAuth token from `.credentials.json`, read-only.

    There is deliberately no refresh token: tools must never refresh (it rotates and logs
    Claude Code out).
    """

    source: str
    path: str
    access_token: str = field(repr=False)
    expires_at: str | None
    expired: bool
    scopes: list[str]
    subscription_type: str | None
    rate_limit_tier: str | None


@dataclass(frozen=True)
class ResolvedReference:
    """What a reference means (A2): each home as a reference to it (its name, else its id), and who is signed in there."""

    homes: list[str]
    login: Login | None


@dataclass(frozen=True)
class Home:
    """One Claude Code config directory (A1), as `homes` lists it.

    `id` is a managed home's id, None for the others. `name` is a reference to it. `expected_login` is the one
    recorded with `confirm_login`.
    """

    id: str | None
    kind: str  # "managed" | "plain" | "default"
    name: str
    config_dir: str
    aliases: list[str]
    login: Login | None
    expected_login: Login | None
    state: str


@dataclass(frozen=True)
class AliasResult:
    """The id of a home and its names afterwards."""

    home: str
    aliases: list[str]


@dataclass(frozen=True)
class ConfirmedLogin:
    login: Login


@dataclass(frozen=True)
class Claims:
    directories: list[str]


@dataclass(frozen=True)
class ProjectSession:
    id: str
    mtime: str


@dataclass(frozen=True)
class SessionRef:
    """A6: a session reference `<account>:<session-id>` split into its parts."""

    account: str
    session_id: str


@dataclass(frozen=True)
class SessionOwner:
    """The last `session-owner` record of a transcript; a part is None when absent or not a string."""

    account_uuid: str | None
    organization_uuid: str | None


@dataclass(frozen=True)
class SessionLocation:
    """B4: one transcript of a session id (`locate_session`)."""

    account: str | None  # None for a directory without a name: show `config_dir` then
    home: str | None
    config_dir: str
    slug: str
    transcript_path: str
    mtime: str
    cwd: str | None
    status: str  # "live" | "unknown" | "dead" | "none"
    owner: SessionOwner | None
    orgs_seen: list[str] | None  # None when the transcript was not read (`scan=False`), as `cwd` and `owner` are


@dataclass(frozen=True)
class SessionCopy:
    """B4: a session in one account. `account` is as `detect` describes it, so its `launch_env` starts Claude Code
    there. `session` is the newest transcript there; its `owner` and `orgs_seen` are None, which means not read."""

    account: DetectedAccount
    session: SessionLocation


@dataclass(frozen=True)
class UnreadPath:
    """B4: a path in `unread` of `FoundSession`. `code` says why: `ACCOUNT_UNAVAILABLE`, `CONFIG_DIR_MISSING`,
    `LISTING_FAILED` or `IO_ERROR` for what cannot be read now, and `CONFIG_DIR_REDIRECTED` for the settings of an
    account that keeps its sessions elsewhere."""

    path: str
    code: str


@dataclass(frozen=True)
class FoundSession:
    """B4: the result of `find_session`: the account to go on with, and the rest.

    `session.cwd` is where `claude --resume` has to run, None when the transcript names no such directory or cannot be
    read. `others` are the other accounts with a copy, in the order in which they would be taken; their `cwd` is None,
    which means not read. `unread` are the paths that may hold a copy and were not looked into, sorted by path.
    `id` is the session id, without an account in front.

    `status` says whether the session runs, here or in any account of `others`: "live", else "unknown", also when the
    records of one of them cannot be read, else "dead", else "none". Ask the user before you resume one that is live or
    unknown. That of `session` is about this account only.
    """

    id: str
    account: DetectedAccount
    session: SessionLocation
    status: str
    others: list[SessionCopy]
    unread: list[UnreadPath]


@dataclass(frozen=True)
class ProcessAccount:
    """B3: the account that a running Claude Code works on.

    `account` is None when it cannot be told, and `reason` says why: "no_process", "unreadable", "other_environment",
    "no_account", "redirected", "several_records", "switched", "not_certain" or "no_record". `record` is what the
    process last recorded, as Claude Code wrote it, None when it has no record that is live, or several and nothing
    decides; its fields are Claude Code's and may change or be missing. `session_id` is the one in it. Only with a
    record is it certain that the process is a Claude Code. `recorded_in` is the account with `record` when `account`
    is None.
    """

    account: DetectedAccount | None
    session_id: str | None
    record: dict[str, Any] | None
    recorded_in: DetectedAccount | None
    reason: str | None


@dataclass(frozen=True)
class HookAccount:
    """B3: the account of the session that called a program as a hook or a status line. `account` is None when it
    cannot be told, and `reason` says why: "no_account", "unknown_path", "disagree", "several_accounts", "switched" or
    "redirected". Then record nothing about an account. `overridden_by` of the account is None when nobody knows
    whether a key replaces the login."""

    account: DetectedAccount | None
    reason: str | None


@dataclass(frozen=True)
class Organization:
    """B8: an organization of a login. `name` is what a login on this machine calls it, None when none does: show
    `uuid` then."""

    uuid: str
    name: str | None


@dataclass(frozen=True)
class Organizations:
    """B8: whether to ask before an account goes on with a conversation, and how it is resumed.

    When `ask` is True, the user MUST be asked before the account goes on. `crosses` says whether the conversation
    would reach an organization that does not have it, whose admins can read it then: True, False or "unknown" (which
    is truthy, so test `ask`, or `crosses is not False`). `reason` says why `crosses` is "unknown" or `to` is None:
    "account_unknown", "account_login_replaced", "session_login_replaced" or "session_unknown", else None. `from_` are
    the organizations that have the conversation, those that differ from that of the account first. `to` is where the
    account sends it, None when nobody knows. `resume` is None when this account does not look where the session is: take that of
    `move_session` for another account. Use it only after the question of `ask`, since `--allow-account-switch` in it takes away the
    check of Claude Code.
    """

    ask: bool
    crosses: bool | str
    reason: str | None
    from_: list[Organization]
    to: Organization | None
    resume: Resume | None


@dataclass(frozen=True)
class AccountSession:
    """B4: one entry of `sessions_for_all` and `all_sessions`."""

    account: str | None  # None for a directory without a name: show `config_dir` then
    home: str | None
    config_dir: str
    id: str
    mtime: str
    slug: str = ""  # the project folder name
    transcript_path: str = ""


@dataclass(frozen=True)
class AllSessions:
    """B4: the result of `all_sessions`. `unread` are the paths that may hold more sessions and cannot be read:
    directories, links that lead nowhere, and transcripts. When it is empty, everything that can hold sessions of an
    account was read. Two things are not in it: a transcript that is a link itself, which is never listed, and an
    account whose settings send its sessions to another directory, which `detect` has the warning
    `CONFIG_DIR_REDIRECTED` for."""

    sessions: list[AccountSession]
    unread: list[str]


@dataclass(frozen=True)
class Resume:
    """B8: where and how to resume a session: run `claude` with `args` in `cwd` (None when unknown)."""

    cwd: str | None
    args: list[str]


@dataclass(frozen=True)
class MovePlan:
    """B8: what a hop would do. `logins_differ` and `crosses_org` are True, False or "unknown"."""

    source_status: str  # "live" | "unknown" | "dead" | "none"
    target_status: str  # B3 status of the session id in the target account, same values
    target_holds: str  # "none" | "prefix" | "diverged" | "other"
    logins_differ: bool | str
    crosses_org: bool | str
    reason: str | None  # this, `from_` and `to` are those of `Organizations`, to ask the user with
    from_: list[Organization]
    to: Organization | None
    resume: Resume


@dataclass(frozen=True)
class MoveResult:
    """B8: the hop record as written (a plain dict, key order fixed), what was copied and skipped, and how to resume."""

    hop: dict[str, Any]
    copied: list[str]
    skipped: list[str]
    resume: Resume
    # Old transcripts in the destination that somebody added to while they were replaced, which only happens with a
    # fast-forward: full paths, and the files stay beside the new ones. Tell the user where they are: lines in them may
    # be missing from the session, and they can be deleted once the user has seen to that. Empty otherwise.
    kept: list[str] = field(default_factory=list)
    _omit_if_empty: ClassVar[tuple[str, ...]] = ("kept",)


@dataclass(frozen=True)
class Ancestor:
    """B8: one step of a session's ancestry. `via` is how it continued from the previous entry."""

    account: str
    session_id: str
    via: str | None
    found: bool


@dataclass(frozen=True)
class OsDirs:
    """`data` holds the managed homes (A2)."""

    config: str
    state: str
    data: str


@dataclass(frozen=True)
class Session:
    pid: int
    session_id: str | None
    status: str  # "live" | "dead" | "unknown"
    # the record as Claude Code wrote it, only with `records=True`. Its fields are Claude Code's and may change or
    # be missing. Do not pass it on unread
    record: dict[str, Any] | None = None
    _omit_if_none: ClassVar[tuple[str, ...]] = ("record",)


@dataclass(frozen=True)
class LimitEntry:
    """A B5 limit to record. `model` None covers all models; `until` is an RFC 3339 instant."""

    window: str
    model: str | None
    until: str
    reason: str | None = None
    updated_by: str | None = None


@dataclass(frozen=True)
class Limits:
    """The written entries, verbatim (other tools' keys are preserved)."""

    limits: list[Any]


@dataclass(frozen=True)
class HandoverResult:
    """Relative paths from the config home, `/` separated, sorted bytewise."""

    copied: list[str]
    skipped: list[str]
    # Old transcripts in the destination that somebody added to while they were replaced, which only happens with a
    # fast-forward: full paths, and the files stay beside the new ones. Tell the user where they are: lines in them may
    # be missing from the session, and they can be deleted once the user has seen to that. Empty otherwise.
    kept: list[str] = field(default_factory=list)
    _omit_if_empty: ClassVar[tuple[str, ...]] = ("kept",)


@dataclass(frozen=True)
class SlotState:
    state: str  # "unmanaged" | "managed" | "broken" | "unsupported"
    name: str | None = None
    home: str | None = None  # the id of the managed home in the slot


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(p.title() for p in rest)


def jsonable(value: Any) -> Any:
    """Convert results to plain JSON values: dataclass fields become camelCase keys.

    Dict keys are data and are left alone. A dataclass with `_omit_none` drops None fields.
    """
    if is_dataclass(value) and not isinstance(value, type):
        omit = getattr(type(value), "_omit_none", False)
        omitted = getattr(type(value), "_omit_if_none", ())
        unset = getattr(type(value), "_omit_if_empty", ())
        out: dict[str, Any] = {}
        for f in fields(value):
            v = getattr(value, f.name)
            if v is None and (omit or f.name in omitted) or f.name in unset and not v:
                continue
            # a session record is JSON already, and can be nested deeper than this can follow
            out[_camel(f.name)] = v if f.name == "record" else jsonable(v)
        return out
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value
