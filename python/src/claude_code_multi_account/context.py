"""Shared per-call state: path flavour, account discovery, spec files and JSON reads."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import errors as E
from .errors import MultiAccountError
from .fs import DIR, FILE, Fs, FsError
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


@dataclass
class Entry:
    """A discovered account (internal). A managed home without a name has its id as `name`."""

    name: str
    dir: str
    state: str
    home: str | None = None  # the id of a managed home
    file: bool = False  # the alias is a file (macOS)
    ident: tuple[int, int] | None = None
    alias_of: str | None = None
    group: list[Entry] = field(default_factory=list)
    representative: Entry | None = None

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


class Context:
    """Wraps `Inputs` for one operation; caches discovery and spec files."""

    def __init__(self, inp: Inputs) -> None:
        self.inp = inp
        self.fs: Fs = inp.fs
        self.P = PathOps(inp.platform)
        self.home = inp.home
        self.env = inp.env
        self.reserved: tuple[str, ...] = tuple(inp.reserved) if inp.reserved is not None else reserved_names()
        self.case_insensitive = inp.case_insensitive
        self._entries: list[Entry] | None = None
        self.extras: list[Entry] = []  # managed homes without a name
        self._top_warnings: list[SpecWarning] = []
        self._specs: dict[str, SpecFile] = {}

    # ----- names and paths

    def canonical(self, name: str) -> str:
        return nfc(self.P.join(self.home, ".claude-" + name))

    def config_home(self, name: str) -> str:
        """`$HOME/.claude` for default, the real path of a managed home, else `~/.claude-<name>`."""
        if name == "default":
            return self.P.join(self.home, ".claude")
        e = self.entry(name)
        if e is not None:
            return e.dir
        return self.P.join(self.homes_dir, name) if valid_home_id(name) else self.canonical(name)

    def entry_path(self, name: str) -> str:
        return self.P.join(self.home, ".claude-" + name)

    def check_reference(self, ref: str) -> None:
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

    def alias_file(self, name: str) -> str:
        return self.P.join(self.data_dir, ALIASES_DIR, name)

    def managed_home(self, path: str) -> str | None:
        """The id when `path` is absolute and ends in `claude-code-multi-account/homes/<id>`. No file is read."""
        root, comps = self.P.split(path)
        ok = root is not None and len(comps) >= 3 and comps[-3] == OS_DIRS_NAME and comps[-2] == HOMES_DIR
        return comps[-1] if ok and valid_home_id(comps[-1]) else None

    def dir_state(self, directory: str) -> str:
        try:
            if self.fs.stat(directory).type == DIR:
                return "ok"
        except FsError as e:
            if e.code == "EACCES":
                return "unreadable"
        return "dangling"

    def extra(self, home: str, directory: str) -> Entry:
        """The entry of the managed home at `directory` when no name leads to it. It goes by its id."""
        found = self.entry(home)
        if found is not None:
            return found
        e = Entry(home, directory, "ok", home)
        e.group, e.representative = [e], e
        default = self.entries()[0]
        if default.home == home:  # the slot holds it
            e.group, e.representative = [*default.group, e], default.representative
        self.extras.append(e)
        return e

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

    def read_regular(self, path: str) -> bytes | None:
        """The bytes of a regular file (links followed), None for anything else or a read error."""
        try:
            if self.fs.stat(path).type == FILE:
                return self.fs.read_file(path)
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
        """A1: legacy `.config.json` wins, else `.claude<suffix>.json` (in `home` for default)."""
        home = self.config_home(name)
        return self.global_config_in(home, self.home if name == "default" else home)

    # ----- discovery

    def entries(self) -> list[Entry]:
        """`default` first, then discovered named accounts by name."""
        if self._entries is not None:
            return self._entries
        out = [Entry("default", self.config_home("default"), "ok")]
        try:
            names = self.fs.readdir(self.home)
        except FsError:
            names = []
        for n in sorted(names):
            if not n.startswith(".claude-") or not is_valid_name(n[len(".claude-"):]):
                continue
            found = self._discover(n[len(".claude-"):], self.P.join(self.home, n))
            if found is not None:
                out.append(found)
        self._merge_alias_files(out)
        self._group(out)
        self._entries = out
        return out

    def _discover(self, name: str, path: str) -> Entry | None:
        """The entry `~/.claude-<name>` makes, None for what is not an account."""
        try:
            lst = self.fs.lstat(path)
        except FsError:
            return Entry(name, self.canonical(name), "unreadable")
        home, directory = None, self.canonical(name)
        if lst.is_link:
            target = self._absolute_target(path)
            if target is not None and (hid := self.managed_home(target)) is not None:
                home, directory = hid, target
        try:
            st = self.fs.stat(path)
        except FsError as e:
            if not lst.is_link:
                return None
            return Entry(name, directory, "unreadable" if e.code == "EACCES" else "dangling", home)
        if st.type != DIR:
            self._top_warnings.append(SpecWarning(E.NOT_A_DIRECTORY, path))
            return None
        return Entry(name, directory, "ok", home)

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
        try:
            names = self.fs.readdir(self.P.join(self.data_dir, ALIASES_DIR))
        except FsError:
            return []
        out: list[Entry] = []
        for n in names:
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
        for f in files:
            same = [e for e in out if e.name == f.name]
            for e in same:
                e.file = True
                if e.home is None or e.home != f.home:
                    e.home, e.dir, e.state = None, self.canonical(e.name), "conflict"
            if not same:
                out.append(f)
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
            named = [m for m in g if m.name != "default"]
            rep = named[0] if named else g[0]
            if not named:
                rep.home = self._slot_home()  # the slot can hold a home that has no name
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
        return next((e for e in (*self.entries(), *self.extras) if e.name == name), None)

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
            if self.fs.stat(path).type != FILE:
                return SpecFile("invalid", path)
            data = parse_json(self.fs.read_file(path), MAX_DEPTH)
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
