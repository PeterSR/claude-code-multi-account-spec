"""Shared per-call state: path flavour, account discovery and which accounts count, spec files and JSON reads."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import errors as E
from . import jsonio
from .errors import MultiAccountError
from .fs import DIR, FILE, LINK_TYPES, Fs, FsError
from .inputs import Inputs
from .jsonio import MAX_DEPTH, depth, parse_json
from .loginid import object_login
from .models import SpecWarning
from .osdirs import OS_DIRS_NAME, os_dirs
from .paths import PathOps, fold, is_valid_name, nfc
from .references import valid_home_id, valid_reference
from .reserved import reserved_names
from .timeutil import Clock

HOMES_DIR = "homes"
ALIASES_DIR = "aliases"

SPEC_FILE = ".claude-code-multi-account.json"
# The names a global config file can have (A1). As evidence they all count, whatever the environment says.
CONFIG_FILE_NAMES = (".claude.json", ".claude-custom-oauth.json", ".config.json")
_MISSING = ("ENOENT", "ENOTDIR")
_MAX_LINKS = 40  # more than that are a loop


@dataclass(eq=False)  # a group holds its own members
class Entry:
    """A discovered account (internal). A managed home without a name has its id as `name`, and a directory that
    no name can lead to has the name ""."""

    name: str
    dir: str
    state: str
    home: str | None = None  # the id of a managed home
    file: bool = False  # the alias is a file (macOS)
    ident: tuple[int, int] | None = None
    alias_of: str | None = None
    group: list[Entry] = field(default_factory=list)
    representative: Entry | None = None
    counted: bool | None = None  # memo of `Context.counts`
    also: list[str] = field(default_factory=list)  # the names that follow `~/.claude`, on what they lead to

    @property
    def rep(self) -> Entry:
        """The member of its alias group it goes by: default only when there is no other name."""
        return self.representative or self

    @property
    def kind(self) -> str:
        if self.home:
            return "managed"
        return "default" if self.name == "default" else "plain"

    @property
    def aliases(self) -> list[str]:
        """All names of the directory, sorted."""
        return sorted([*self.also, *(m.name for m in (self.group or [self]) if m.name != m.home)])

    @property
    def is_primary(self) -> bool:
        """The alias group's representative (or not in a group): the one that counts once."""
        return self.representative is None or self.representative is self


@dataclass(frozen=True)
class SpecFile:
    """Outcome of reading an account's spec file."""

    kind: str  # "none" | "invalid" | "ok"
    path: str
    data: dict[str, Any] | None = None


def require_text(ref: object) -> None:
    """A clear error for an account object given where only a name or another reference will do."""
    if not isinstance(ref, str):
        raise TypeError(f"a name or another reference is needed here, not a {type(ref).__name__}")


class Context:
    """Wraps `Inputs` for one operation; caches discovery and spec files."""

    def __init__(self, inp: Inputs) -> None:
        self.inp = inp
        for_operation = getattr(inp.fs, "for_operation", None)  # a file system that can remember what it listed
        self.fs: Fs = for_operation() if for_operation is not None else inp.fs
        self.P = PathOps(inp.platform)
        self.home = inp.home
        self.env = inp.env  # `resolve` replaces it with the environment after step 0
        self.reserved: tuple[str, ...] = tuple(inp.reserved) if inp.reserved is not None else reserved_names()
        self.case_insensitive = inp.case_insensitive
        self._entries: list[Entry] | None = None
        self._by_name: dict[str, Entry] = {}
        self._followers: dict[str, Entry] = {}  # the names that follow ~/.claude (A2), which decide nothing
        self._no_default = False  # ~/.claude was not there when they were looked for, so they lead nowhere
        self.extras: list[Entry] = []  # managed homes without a name
        self._top_warnings: list[SpecWarning] = []
        self._specs: dict[str, SpecFile] = {}
        self.settings: dict[str, tuple[dict[str, object], bool]] = {}  # the `env` and helper of each settings.json read
        self._listings: dict[str, tuple[list[str], FsError | None]] = {}
        self._slot_managed: bool | None = None
        self.hook_dropped = False  # `ignore_hook_env` had something to drop
        self.no_logins = False  # leave out what takes reading a file of each account
        self.need_names = False  # not knowing which accounts there are is an error when claims are searched
        self.via_default: str | None = None  # memo of `detect.default_via`

    # ----- names and paths

    def canonical(self, name: str) -> str:
        return nfc(self.P.join(self.home, ".claude-" + name))

    def config_home(self, name: str) -> str:
        """`$HOME/.claude` for default, the real path of a managed home, else `~/.claude-<name>`."""
        if name == "default":
            return nfc(self.P.join(self.home, ".claude"))  # as Claude Code computes it (A1)
        e = self.entry(name)
        if e is not None:
            return e.dir
        return self.P.join(self.homes_dir, name) if valid_home_id(name) else self.canonical(name)

    def entry_path(self, name: str) -> str:
        return self.P.join(self.home, ".claude-" + name)

    def check_reference(self, ref: str) -> None:
        require_text(ref)
        if not valid_reference(ref):
            raise MultiAccountError(E.INVALID_NAME, f"invalid account reference {ref!r}")

    # ----- managed homes (A2)

    @property
    def data_dir(self) -> str:
        return os_dirs(self.inp).data

    @property
    def homes_dir(self) -> str:
        return self.P.join(self.data_dir, HOMES_DIR)

    @property
    def uses_alias_files(self) -> bool:
        """macOS keeps an alias as a file: a link in the home directory would be another login there."""
        return self.inp.platform == "darwin"

    @property
    def aliases_dir(self) -> str:
        return self.P.join(self.data_dir, ALIASES_DIR)

    def alias_file(self, name: str) -> str:
        return self.P.join(self.aliases_dir, name)

    def managed_home(self, path: str) -> str | None:
        """The id when `path` is absolute and ends in `claude-code-multi-account/homes/<id>`. No file is read."""
        root, comps = self.P.split(path)
        ok = root is not None and len(comps) >= 3 and comps[-3] == OS_DIRS_NAME and comps[-2] == HOMES_DIR
        return comps[-1] if ok and valid_home_id(comps[-1]) else None

    def entry_state(self, path: str) -> tuple[str, bool]:
        """The state of an entry that exists, and whether it leads to a directory."""
        try:
            st = self.fs.stat(path)
        except FsError as e:
            return ("dangling" if e.code in (*_MISSING, "ELOOP") else "unreadable"), False
        if st.type != DIR:
            return "ok", False
        return ("unreadable" if self.closed(path) else "ok"), True

    def closed(self, directory: str) -> bool:
        """Whether a directory cannot be looked into: looking for a file in it fails, and not because the file is
        missing."""
        try:
            self.fs.lstat(self.P.join(directory, SPEC_FILE))
        except FsError as e:
            return e.code not in _MISSING
        return False

    def dir_state(self, directory: str) -> str:
        state, is_dir = self.entry_state(directory)
        return "dangling" if state == "ok" and not is_dir else state

    def presence(self, directory: str) -> str:
        """`ok`, `gone` or `unreadable` (A2). `gone` is only said when it was seen that nothing is there, or that what
        is there is no directory: everything else can be an account that is only out of reach."""
        state, is_dir = self.entry_state(directory)
        if state == "ok":
            return "ok" if is_dir else "gone"
        return "unreadable" if state == "unreadable" else self.lost_state(directory)

    def shown_state(self, entry: Entry) -> str:
        """The state of an entry as it is reported. "dangling", a link or an alias file that leads nowhere, is what the
        rules are about, and what is reported for it is `gone` or `unreadable`."""
        return self.lost_state(entry.dir) if entry.state == "dangling" else entry.state

    def lost_state(self, path: str) -> str:
        """`presence` of a path that did not lead to a directory: `gone` or `unreadable`. Links are followed as far as
        they lead. A loop is not gone: nobody deleted anything."""
        try:
            there = self.fs.stat(path)
        except FsError as e:
            if e.code not in _MISSING:
                return "unreadable"
        else:
            return "unreadable" if there.type == DIR else "gone"  # a directory has just come back
        at = self.key(path)
        holder = self.P.parent(at)
        if holder is None or self._holds_drives(holder) or self._folded_a_name(path):
            return "unreadable"
        try:
            self.fs.lstat(at)
        except FsError as e:
            if e.code != "ENOENT":
                return "unreadable"
        else:
            return "unreadable"
        try:
            self.fs.readdir(holder)
        except FsError:
            return "unreadable"
        return "gone"

    def _folded_a_name(self, path: str) -> bool:
        """Whether `..` comes after a name in the target of a link on the way of a path. The key takes such a pair away as
        text, and when the name is a link to what is not there now, that gives another place than the system would. One
        in the path as given is text for every part of the library."""

        def folds(text: str) -> bool:
            names = [n for n in self.P.split(text)[1] if n != "."]
            return ".." in names[next((i for i, n in enumerate(names) if n != ".."), len(names)) :]

        current = self.P.normalize(path)
        for _ in range(_MAX_LINKS):
            root, names = self.P.split(current)
            at = root or ""
            for i, name in enumerate(names):
                at = self.P.join(at, name)
                try:
                    if self.fs.lstat(at).type not in LINK_TYPES:
                        continue
                    target = self.fs.readlink(at)
                except FsError:
                    return False
                if folds(target):
                    return True
                base = target if self.P.is_abs(target) else self.P.join(self.P.dirname(at), target)
                current = self.P.join(base, *names[i + 1 :])
                break
            else:
                return False
        return False

    def _holds_drives(self, directory: str) -> bool:
        """Whether drives are mounted right in a directory, given by its key. Their mount points can be removed with
        them. Each of the directories for drives can be a link, such as `/mnt` to `/var/mnt`, so keys are compared."""
        if self.P.win:
            return False

        def is_(path: str) -> bool:
            return self.fold_eq(directory, self.key(path))

        if is_("/Volumes") or is_("/mnt") or is_("/media"):
            return True
        up = self.P.parent(directory) or ""
        for users in ("/media", "/run/media"):  # these have a directory for each user
            if self.fold_eq(up, self.key(users)):
                return True
            try:
                names = self.fs.readdir(users)
            except FsError:
                continue
            if any(is_(self.P.join(users, n)) for n in names):
                return True
        return False

    def can_move(self, path: str) -> bool:
        """Whether an absolute path leads over the entry `~/.claude` while that is a link, so that it can lead to
        another account tomorrow."""
        try:
            default = self.fs.lstat(self.P.join(self.home, ".claude"))
        except FsError:
            return False
        if default.type not in LINK_TYPES:
            return False
        identity = (default.dev, default.ino)
        at: str | None = self.P.normalize(path)
        while at is not None:
            try:
                st = self.fs.lstat(at)
            except FsError:
                pass
            else:
                if (st.dev, st.ino) == identity or st.type in LINK_TYPES and self._arrives_at(at, identity):
                    return True
            at = self.P.parent(at)
        return False

    def extra(self, home: str, directory: str) -> Entry:
        """The entry of the managed home at `directory` when no name leads to it. It goes by its id."""
        found = self.entry(home)
        if found is not None:
            return found
        e = Entry(home, directory, self.dir_state(directory), home)
        e.group, e.representative = [e], e
        default = self.entries()[0]
        if default.home == home:  # the slot holds it
            e.group, e.representative = [*default.group, e], default.representative
            e.alias_of = e.rep.name
            e.also = default.also
        self.extras.append(e)
        self._by_name[home] = e
        return e

    def real_dir(self, entry: Entry) -> str:
        """The path of a managed home, also when the account is `default` because the slot holds it."""
        if entry.name != "default" or entry.home is None:
            return entry.dir
        for m in entry.group:
            if m.name != "default":
                return m.dir
        try:
            return self.link_target(self.fs.readlink(self.P.join(self.home, ".claude")))
        except FsError:
            return entry.dir

    def env_set(self, key: str) -> bool:
        return bool(self.env.get(key))

    @property
    def oauth_suffix(self) -> str:
        return "-custom-oauth" if self.env_set("CLAUDE_CODE_CUSTOM_OAUTH_URL") else ""

    # ----- file reads

    def is_regular(self, path: str) -> bool:
        try:
            return self.fs.stat(path).type == FILE
        except FsError:
            return False

    def read_capped(self, path: str, *, nofollow: bool = False) -> bytes | None:
        """The bytes of a file that is read as JSON, None when it is longer than the limit (A3)."""
        limit = jsonio.MAX_JSON_BYTES
        data = self.fs.read_file(path, limit + 1, nofollow=nofollow)
        return None if len(data) > limit else data

    def read_regular(self, path: str) -> bytes | None:
        """The bytes of a regular file (links followed), None for anything else, a file that is too long or a read
        error."""
        try:
            st = self.fs.stat(path)
            if st.type == FILE and st.size <= jsonio.MAX_JSON_BYTES:
                return self.read_capped(path)
        except FsError:
            pass
        return None

    def read_json(self, path: str) -> Any:
        """Parsed JSON, or None for a missing file, non-file, read error or parse failure."""
        data = self.read_regular(path)
        try:
            return None if data is None else parse_json(data)
        except ValueError:
            return None

    def global_config_in(self, config_home: str, default_home: str | None = None) -> str:
        """A1 for an explicit config home: legacy `.config.json`, else `.claude<suffix>.json`."""
        legacy = self.P.join(config_home, ".config.json")
        if self.is_regular(legacy):
            return legacy
        return self.P.join(default_home or config_home, ".claude" + self.oauth_suffix + ".json")

    @property
    def clock(self) -> Clock:
        if self.inp.clock is None:
            raise ValueError("this operation needs Inputs.clock")
        return self.inp.clock

    def now(self) -> datetime:
        return self.clock.now()

    def link_target(self, target: str) -> str:
        """The target a link stores: absolute as it is, relative against `$HOME`."""
        return self.P.normalize(target) if self.P.is_abs(target) else self.P.join(self.home, target)

    def global_config_path(self, name: str) -> str:
        """The global config of an account: for one that only plain `claude` has used it is that of `default`."""
        if name != "default":
            e = self.entry(name)
            if e is not None and self.uses_default_config(e):
                name = "default"
        return self.own_global_config_path(name)

    def own_global_config_path(self, name: str) -> str:
        """A1, where Claude Code started as that account looks: legacy `.config.json` wins, else
        `.claude<suffix>.json` (in `home` for default)."""
        home = self.config_home(name)
        return self.global_config_in(home, self.home if name == "default" else home)

    def uses_default_config(self, e: Entry) -> bool:
        """Whether an account is a directory that `~/.claude` leads to and that has no global config file of its
        own: what is signed in there is in `~/.claude.json`, and only plain `claude` finds it. In a managed slot
        `~/.claude.json` is a link into the account, which may not be there yet."""
        return self.leads_to_default(e) and not self.has_own_config(e.dir) and not self.slot_managed()

    def slot_managed(self) -> bool:
        if self._slot_managed is None:
            from .slot import slot_in  # slot.py needs a context

            self._slot_managed = slot_in(self).state == "managed"
        return self._slot_managed

    # ----- which accounts count (A2)

    def has_file(self, path: str) -> bool:
        """Whether `path` is a regular file. A link that cannot be followed counts: Claude Code writes its global
        config through one."""
        try:
            link = self.fs.lstat(path).type in LINK_TYPES
        except FsError:
            return False
        try:
            return self.fs.stat(path).type == FILE
        except FsError:
            return link

    def has_own_config(self, directory: str) -> bool:
        return any(self.has_file(self.P.join(directory, n)) for n in CONFIG_FILE_NAMES)

    def has_evidence(self, directory: str) -> bool:
        """Whether Claude Code or a tool of this spec has used a directory."""
        try:
            self.fs.lstat(self.P.join(directory, SPEC_FILE))
            return True
        except FsError:
            return self.has_own_config(directory)

    def has_home_config(self) -> bool:
        """Whether plain `claude` has a global config file."""
        return any(self.has_file(self.P.join(self.home, n)) for n in CONFIG_FILE_NAMES[:2])

    def leads_to_default(self, e: Entry) -> bool:
        """Whether `~/.claude` is the directory of `e`."""
        return any(m.name == "default" for m in e.group)

    def counts(self, e: Entry) -> bool:
        """Whether an account belongs in a list. The rule is applied to the directory and not to one of its names.
        An entry that cannot be looked into always does, with its state."""
        if e.counted is None:
            if e.home is not None or e.state != "ok":
                e.counted = True
            elif e.name != "default":
                e.counted = self.leads_to_default(e) or self.has_evidence(e.dir)
            else:
                e.counted = self.entry_state(e.dir)[1] or self.has_home_config()
        return e.counted

    def counted(self) -> list[Entry]:
        """The primaries that belong in a list."""
        return [e for e in self.primaries() if self.counts(e)]

    # ----- directories

    def ident(self, path: str) -> tuple[int, int] | None:
        try:
            st = self.fs.stat(path)
        except FsError:
            return None
        return st.dev, st.ino

    def same_dir(self, a: str, b: str) -> bool:
        """Same directory by `(dev, ino)`; when either cannot be stat'ed, equal normalised paths."""
        ia, ib = self.ident(a), self.ident(b)
        if ia is not None and ib is not None:
            return ia == ib
        return self.fold_eq(self.P.normalize(a), self.P.normalize(b))

    def lstat_type(self, path: str) -> str | None:
        """What `lstat` says is there, None when nothing is. That it cannot be told is an `FsError`: what is only
        hidden must not be taken for missing where something is moved, removed or checked."""
        try:
            return self.fs.lstat(path).type
        except FsError as e:
            if e.code in _MISSING:
                return None
            raise

    def link_at(self, path: str) -> str | None:
        """The target of the link at `path`, None when no link is there. That it cannot be told is an `FsError`."""
        try:
            return self.fs.readlink(path)
        except FsError as e:
            if e.code in (*_MISSING, "EINVAL"):
                return None
            raise

    def is_link(self, path: str) -> bool:
        try:
            return self.fs.lstat(path).type in LINK_TYPES
        except FsError:
            return False

    def is_there(self, path: str) -> bool:
        try:
            self.fs.lstat(path)
        except FsError:
            return False
        return True

    def key(self, directory: str) -> str:
        """The key of an absolute config directory (A2): its real path. Links are followed as far as they lead, so
        that a directory on a drive that is not there keeps its key; what cannot be resolved is added to the real
        path of its parent as it is. Iterative, since a path can have any depth."""
        P = self.P
        current = P.normalize(directory)
        pending: list[tuple[str, str]] = []  # (last component, why the path with it did not resolve)
        hops = 0
        while True:
            try:
                real = self.fs.realpath(current)
            except FsError as e:
                parent = P.parent(current)
                if parent is not None:
                    pending.append((P.split(current)[1][-1], e.code))
                    current = parent
                    continue
                real = current
            while pending:
                last, code = pending.pop()
                joined = P.join(real, last)
                if code in _MISSING and hops < _MAX_LINKS:
                    try:
                        target = self.fs.readlink(joined)
                    except FsError:
                        pass
                    else:  # a link to something missing has the key of what it points to
                        hops += 1
                        current = P.normalize(target) if P.is_abs(target) else P.join(real, target)
                        break
                real = joined
            else:
                return real

    # ----- listing

    def names_in(self, directory: str) -> list[str]:
        """The entries of a directory that says which accounts there are. It is read once, so that every part of an
        operation sees the same. One that is not there has none, and one that cannot be listed has none and an
        error for `list_error`."""
        found = self._listings.get(directory)
        if found is None:
            try:
                found = (self.fs.readdir(directory), None)
            except FsError as e:
                error: FsError | None = FsError(e.code, directory, f"cannot list {directory}: {e.code}")
                if e.code == "ENOENT" or (e.code == "ENOTDIR" and directory != self.home):
                    link = self.dead_link(directory)
                    if link is None:
                        error = None
                    else:
                        message = f"cannot list {directory}: the link {link} on the way leads nowhere"
                        error = FsError(e.code, directory, message)
                found = ([], error)
            # alias files that are listed and cannot be reached must not be passed over
            if found[0] and self.uses_alias_files and directory == self.aliases_dir and self.closed(directory):
                found = ([], FsError("EACCES", directory, f"cannot list {directory}: EACCES"))
            self._listings[directory] = found
        return found[0]

    def dead_link(self, path: str) -> str | None:
        """The first part of `path` that is a link that leads nowhere. What is behind such a link may well be
        there."""
        root, comps = self.P.split(path)
        if root is None:
            return None
        at = root
        for c in comps:
            at = self.P.join(at, c)
            try:
                link = self.fs.lstat(at).type in LINK_TYPES
            except FsError:
                return None
            if link:
                try:
                    self.fs.stat(at)
                except FsError:
                    return at
        return None

    def name_dirs(self) -> list[str]:
        """The directories that hold the names of accounts."""
        return [self.home, self.aliases_dir] if self.uses_alias_files else [self.home]

    def account_dirs(self) -> list[str]:
        """The directories that have to be listed to know every account."""
        return [*self.name_dirs(), self.homes_dir]

    def list_error(self, directory: str) -> FsError | None:
        self.names_in(directory)
        return self._listings[directory][1]

    def require_listed(self, directories: list[str]) -> None:
        """The first of the directories that cannot be listed as an error, which becomes `IO_ERROR`."""
        for d in directories:
            error = self.list_error(d)
            if error is not None:
                raise error

    def listing_warnings(self, directories: list[str]) -> list[SpecWarning]:
        return [SpecWarning(E.LISTING_FAILED, d) for d in directories if self.list_error(d) is not None]

    def claims_known(self) -> None:
        """Fails when it cannot be found out which accounts there are, for operations that must not take that for a
        machine without claims."""
        if self.need_names:
            self.require_listed(self.name_dirs())

    # ----- discovery

    def entries(self) -> list[Entry]:
        """`default` first, then discovered named accounts by name."""
        if self._entries is not None:
            return self._entries
        default = self._default_entry()
        out = [default]
        for n in self.names_in(self.home):
            name = n[len(".claude-"):]
            # `~/.claude-default` is not default
            if not n.startswith(".claude-") or not is_valid_name(name) or name == "default":
                continue
            found = self._discover(name, self.P.join(self.home, n))
            if found is not None:
                out.append(found)
        self._merge_alias_files(out)
        followers = self._take_followers(out)
        self._group(out)
        if len(default.group) < 2:
            default.home = self._slot_home()  # the slot can hold a home that has no name
        self._name_followers(default, followers)
        self._entries = out
        for e in out:
            self._by_name.setdefault(e.name, e)
        return out

    def _take_followers(self, out: list[Entry]) -> list[Entry]:
        """Moves the names that follow `~/.claude` out of the accounts (A2)."""
        identity = None
        try:
            default = self.fs.lstat(self.config_home("default"))
        except FsError as e:
            if e.code not in _MISSING:
                return []
            self._no_default = True  # also for a moment during a switch on Windows
        else:
            if default.type not in LINK_TYPES:
                return []
            identity = (default.dev, default.ino)
        # an alias file holds an id, so it follows nothing
        found = [e for e in out[1:] if not e.file and self._arrives_at(self.entry_path(e.name), identity)]
        out[:] = [e for e in out if e not in found]
        return found

    def _arrives_at(self, path: str, identity: tuple[int, int] | None) -> bool:
        """Whether following a link, one at a time, leads over the entry `~/.claude`: whatever is named so in the home
        directory, since a switch can replace or remove it during the operation, or the one that `lstat` identifies so."""
        P = self.P
        for _ in range(_MAX_LINKS):
            try:
                target = self.fs.readlink(path)
                if not P.is_abs(target):
                    target = P.dirname(path) + P.sep + target
                directory, last = P.split_last(target)
                if not directory or last == "..":  # a directory above, which is not the entry
                    return False
                # the directory as it is on disk, so that `..` and links in it lead where the system takes them
                directory = self.fs.realpath(directory)
                path = P.join(directory, last)
                if self.fold_eq(last, ".claude") and (home := self.ident(self.home)) is not None and self.ident(directory) == home:
                    return True
                st = self.fs.lstat(path)
            except FsError:
                return False
            if (st.dev, st.ino) == identity:
                return True
        return False

    def _name_followers(self, default: Entry, followers: list[Entry]) -> None:
        """Describes the names that follow `~/.claude` by the account they mean now, and adds them to its names."""
        for f in followers:
            self._followers[f.name] = f
            if self._no_default:  # it leads nowhere, so no account has it as a name
                f.state = "dangling"
                continue
            f.state = default.state
            if f.state == "ok":
                rep = default.rep
                f.home, f.dir, f.group, f.representative = rep.home, rep.dir, default.group, rep
                f.alias_of = rep.name
        default.also = [] if self._no_default else [f.name for f in followers]
        for m in default.group:
            m.also = default.also

    def is_follower(self, name: str | None) -> bool:
        """Whether a name follows `~/.claude`."""
        self.entries()
        return name in self._followers

    def all_entries(self) -> list[Entry]:
        """The accounts and the names that follow `~/.claude`, `default` first and then by name."""
        entries = self.entries()
        return [entries[0], *sorted([*entries[1:], *self._followers.values()], key=lambda e: e.name)]

    def _default_entry(self) -> Entry:
        """`~/.claude`, which discovery always has. It is `ok` when it does not exist yet."""
        e = Entry("default", self.config_home("default"), "ok")
        try:
            link = self.fs.lstat(e.dir).type in LINK_TYPES
        except FsError as error:
            if error.code not in _MISSING:
                e.state = "unreadable"
            return e
        state, is_dir = self.entry_state(e.dir)
        if is_dir or state == "unreadable" or link:
            e.state = state
        if not is_dir and state == "ok":
            self._top_warnings.append(SpecWarning(E.NOT_A_DIRECTORY, e.dir))
        return e

    def _discover(self, name: str, path: str) -> Entry | None:
        """The entry `~/.claude-<name>` makes, None for what is not an account."""
        try:
            link = self.fs.lstat(path).type in LINK_TYPES
        except FsError:
            # what cannot be looked at under the name of the marker file of the home directory is no account
            return None if name == "code-multi-account" else Entry(name, self.canonical(name), "unreadable")
        home, directory = None, self.canonical(name)
        if link:
            target = self._absolute_target(path)
            if target is not None and (hid := self.managed_home(target)) is not None:
                home, directory = hid, target
        state, is_dir = self.entry_state(path)
        if name == "code-multi-account" and not is_dir and state != "ok":  # the marker file, not known to be a directory
            return None
        if not is_dir:
            if state == "ok" and name != "code-multi-account":  # the marker file, ours, in the home directory
                self._top_warnings.append(SpecWarning(E.NOT_A_DIRECTORY, path))
            if not (state == "unreadable" or (state == "dangling" and link)):
                return None
        return Entry(name, directory, state, home)

    def _absolute_target(self, link: str) -> str | None:
        """The normalised target of a link when it is absolute."""
        try:
            target = self.fs.readlink(link)
        except FsError:
            return None
        return self.P.normalize(target) if self.P.is_abs(target) else None

    def _alias_files(self) -> list[Entry]:
        """The aliases kept as files (macOS), each with the state of the home it names."""
        if not self.uses_alias_files:
            return []
        out: list[Entry] = []
        for n in self.names_in(self.aliases_dir):
            path = self.alias_file(n)
            try:
                is_file = self.fs.lstat(path).type == FILE
            except FsError:
                continue
            if not is_valid_name(n) or n == "default" or not is_file:
                continue
            e = Entry(n, self.canonical(n), "unreadable", file=True)
            data = self.read_regular(path)
            text = data.strip().decode("utf-8", "replace") if data is not None else ""
            if valid_home_id(text):
                e.home, e.dir = text, self.P.join(self.homes_dir, text)
                e.state = self.dir_state(e.dir)
            out.append(e)
        return out

    def _merge_alias_files(self, out: list[Entry]) -> None:
        """Add the aliases kept as files to the entries of the home directory. One name for two different
        directories is a conflict, whichever way it came about."""
        files = self._alias_files()
        by_name: dict[str, list[Entry]] = {}
        for e in out:
            by_name.setdefault(e.name, []).append(e)
        for f in files:
            same = by_name.get(f.name, [])
            for e in same:
                e.file = True
                if e.home is None or e.home != f.home:
                    e.home, e.dir, e.state = None, self.canonical(e.name), "conflict"
            if not same:
                out.append(f)
                by_name[f.name] = [f]
        if files:
            out[1:] = sorted(out[1:], key=lambda e: e.name)

    def _slot_home(self) -> str | None:
        """The id of the managed home that `~/.claude` links straight to."""
        try:
            target = self.fs.readlink(self.P.join(self.home, ".claude"))
        except FsError:
            return None
        return self.managed_home(self.P.normalize(target)) if self.P.is_abs(target) else None

    def _group(self, out: list[Entry]) -> None:
        """Alias groups: the `ok` entries that are one directory. The representative is the first named member."""
        groups: dict[tuple[int, int], list[Entry]] = {}
        for e in out:
            if e.state != "ok":
                continue
            try:
                st = self.fs.stat(e.dir)
            except FsError:
                continue  # an identity that cannot be determined never forms an alias
            e.ident = (st.dev, st.ino)
            groups.setdefault(e.ident, []).append(e)
        for g in groups.values():
            rep = next((m for m in g if m.name != "default"), g[0])
            # one link to a managed home makes the group managed, whatever the others go through
            managed = next((m for m in g if m.home), None)
            for m in g:
                m.group, m.representative = g, rep
                m.alias_of = None if m is rep else rep.name
                if managed is not None:
                    m.home = managed.home
                    if m.name != "default":
                        m.dir = managed.dir

    def top_warnings(self) -> list[SpecWarning]:
        self.entries()
        return list(self._top_warnings)

    def entry(self, name: str) -> Entry | None:
        """The account of a name. One that follows `~/.claude` means the account it leads to now, and is its own
        entry when that cannot be used."""
        self.entries()
        follower = self._followers.get(name)
        return follower.rep if follower is not None else self._by_name.get(name)

    def lookup(self, ref: str, bind_path: str | None = None) -> list[Entry]:
        """The homes a reference means (A2): one for a name or a home id, every home signed in for an account."""
        from .homes import lookup  # homes.py reads logins and settings, which need a context

        return lookup(self, ref, bind_path)

    def gate(self, ref: str, bind_path: str | None = None) -> Entry:
        """Account gate: the one `ok` home a reference means. Callers go on with `.name` of the result,
        not with the reference."""
        found = self.lookup(ref, bind_path)
        if len(found) > 1:
            names = ", ".join(e.name for e in found)
            raise MultiAccountError(E.REFERENCE_AMBIGUOUS, f"account {ref} is signed in at several homes: {names}", bind_path)
        return found[0]

    def same_account(self, a: str, b: str) -> bool:
        """The same name, or members of one alias group."""
        if a == b:
            return True
        ea, eb = self.entry(a), self.entry(b)
        return ea is not None and eb is not None and bool(ea.group) and bool(eb.group) and ea.representative is eb.representative

    def primaries(self) -> list[Entry]:
        return [e for e in self.entries() if e.state == "ok" and e.is_primary]

    # ----- spec files

    def expand_claim(self, claim: object) -> str | None:
        """Absolute path or `~/` relative to home; None when invalid."""
        if not isinstance(claim, str):
            return None
        if self.P.is_abs(claim):
            return self.P.normalize(claim)
        if claim.startswith("~/") or (self.P.win and claim.startswith("~\\")):
            return self.P.join(self.home, claim[2:])
        return None

    def spec_file(self, entry: Entry) -> SpecFile:
        cached = self._specs.get(entry.name)
        if cached is None:
            cached = self._read_spec(entry)
            self._specs[entry.name] = cached
        return cached

    def read_spec_fresh(self, entry: Entry) -> SpecFile:
        """Read the spec file again, bypassing the cache (used under a lock)."""
        return self._read_spec(entry)

    def valid_spec_data(self, data: Any) -> bool:
        """The A3 validity rules for an already parsed spec object."""
        if not isinstance(data, dict) or depth(data) > MAX_DEPTH:
            return False
        version = data.get("version")
        if isinstance(version, bool) or not isinstance(version, (int, float)) or version != 1:
            return False
        if "login" in data and object_login(data["login"]) is None:
            return False
        if "directories" in data:
            dirs = data["directories"]
            if not isinstance(dirs, list) or any(self.expand_claim(d) is None for d in dirs):
                return False
        return "priority" not in data or _valid_priority(data["priority"])

    def _read_spec(self, entry: Entry) -> SpecFile:
        path = self.P.join(entry.dir, SPEC_FILE)
        try:
            self.fs.lstat(path)
        except FsError as e:
            if e.code in ("ENOENT", "ENOTDIR"):
                return SpecFile("none", path)
            return SpecFile("invalid", path)
        try:
            st = self.fs.stat(path)
            if st.type != FILE or st.size > jsonio.MAX_JSON_BYTES:
                return SpecFile("invalid", path)
            raw = self.read_capped(path)
            if raw is None:
                return SpecFile("invalid", path)
            data = parse_json(raw, MAX_DEPTH)
        except (FsError, ValueError):
            return SpecFile("invalid", path)
        if not self.valid_spec_data(data):
            return SpecFile("invalid", path)
        return SpecFile("ok", path, data)

    def claims(self, entry: Entry) -> list[str]:
        """Expanded claim paths of an account with a valid spec file."""
        sf = self.spec_file(entry)
        if sf.kind != "ok" or sf.data is None:
            return []
        out: list[str] = []
        for d in sf.data.get("directories", []):
            expanded = self.expand_claim(d)
            if expanded is not None:
                out.append(expanded)
        return out

    def fold_eq(self, a: str, b: str) -> bool:
        return fold(a) == fold(b) if self.case_insensitive else a == b


_MAX_SAFE = 2**53 - 1


def _valid_priority(value: object) -> bool:
    """A number with an integer value in the signed 53-bit range."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return -_MAX_SAFE <= value <= _MAX_SAFE
    if isinstance(value, float):
        return math.isfinite(value) and value == int(value) and -_MAX_SAFE <= value <= _MAX_SAFE
    return False
