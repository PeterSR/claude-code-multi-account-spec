import { randomBytes } from "node:crypto";
import { byteCompare, decodeUtf8 } from "./bytes.js";
import { settingsReplaceLogin } from "./env.js";
import { MultiAccountError } from "./errors.js";
import { fsCode, identityKey, isLink } from "./fs.js";
import type { Fs } from "./fs.js";
import { loginAt, loginOf, sameLogin } from "./login.js";
import { osDirs } from "./osdirs.js";
import { pathOps } from "./paths.js";
import type { PathOps } from "./paths.js";
import { RESERVED_NAMES } from "./reserved-data.js";
import type { AccountState, Clock, Inputs, Login } from "./types.js";

const NAME_RE = /^[a-z0-9][a-z0-9_-]{0,31}$/;
const HOME_ID_RE = /^h\.[0-9a-f]{12}$/;
const UUID_RE = /^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$/;

/** Full match of the account (and pool) name grammar `[a-z0-9][a-z0-9_-]{0,31}`. */
export function isValidName(name: string): boolean {
  return NAME_RE.test(name);
}

/** Whether `s` has the form of a managed home's id: `h.` and 12 lower-case hex digits (A2). */
export function validHomeId(s: string): boolean {
  return HOME_ID_RE.test(s);
}

/** The two account forms of a reference, `<accountUuid>.<organizationUuid>` and `<accountUuid>`; null for any other. */
export function accountRef(s: string): { account: string; org: string | null } | null {
  const dot = s.indexOf(".");
  const account = dot < 0 ? s : s.slice(0, dot);
  const org = dot < 0 ? null : s.slice(dot + 1);
  return UUID_RE.test(account) && (org === null || UUID_RE.test(org)) ? { account, org } : null;
}

/** Whether `s` has one of the forms of a reference (A2): a name or `default`, a home id, or an account. Pure. */
export function validReference(s: string): boolean {
  return typeof s === "string" && (isValidName(s) || validHomeId(s) || accountRef(s) !== null);
}

/** Names that may not be created, from `spec/reserved.json` (embedded at build). */
export function reservedNames(): readonly string[] {
  return RESERVED_NAMES;
}

/** One account directory found by discovery, plus the facts every operation needs. */
export interface Entry {
  name: string;
  /** Config dir: canonical path, `$HOME/.claude` for default, the path of a managed home. */
  dir: string;
  state: AccountState;
  /** Id of a managed home. */
  home: string | null;
  /** The alias is a file (macOS). */
  file: boolean;
  /** `(dev, ino)` of the config home when state is ok. */
  ident: string | null;
  aliasOf: string | null;
  /** Alias group in order (default first, then names). Null when not ok or identity unknown. */
  group: Entry[] | null;
  /** Alias representative: the first named member, `default` only when alone. Null without a group. */
  rep: Entry | null;
}

export interface Discovery {
  /** `default` first, then named accounts bytewise. */
  entries: Entry[];
  notADirectory: string[];
}

export type SpecState =
  | { status: "none" }
  | { status: "invalid"; path: string }
  | { status: "ok"; data: Record<string, unknown> };

/** Internal per-call context: the inputs plus memoised discovery. */
export class Ctx {
  readonly P: PathOps;
  readonly fs: Fs;
  private discovery: Promise<Discovery> | undefined;
  private readonly specs = new Map<Entry, Promise<SpecState>>();
  /** Managed homes without a name, found by id. */
  private readonly extras: Entry[] = [];

  constructor(readonly inputs: Inputs) {
    this.P = pathOps(inputs.platform);
    this.fs = inputs.fs;
  }

  get home(): string {
    return this.inputs.home;
  }

  get reserved(): readonly string[] {
    return this.inputs.reserved ?? RESERVED_NAMES;
  }

  requireClock(): Clock {
    if (!this.inputs.clock) throw new Error("this operation needs inputs.clock");
    return this.inputs.clock;
  }

  /** `<pid>.<12 hex>` for temp file names. */
  tempId(): string {
    return this.inputs.tempId ? this.inputs.tempId() : `${process.pid}.${randomBytes(6).toString("hex")}`;
  }

  canonical(name: string): string {
    return this.P.join(this.home, `.claude-${name}`).normalize("NFC");
  }

  /** The (not NFC) path of an account entry under home, used in error paths. */
  entryPath(name: string): string {
    return this.P.join(this.home, `.claude-${name}`);
  }

  private defaultHome(): string {
    return this.P.join(this.home, ".claude").normalize("NFC");
  }

  /** `$HOME/.claude` for default, the path of a managed home, else the canonical path. */
  async configHome(name: string): Promise<string> {
    if (name === "default") return this.defaultHome();
    const e = await this.entry(name);
    if (e) return e.dir;
    return validHomeId(name) ? this.P.join(this.homesDir(), name) : this.canonical(name);
  }

  // ---- managed homes (A2)

  /** The id when `path` is that of a managed home: absolute, ending in `claude-code-multi-account/homes/<id>`. */
  managedHome(path: string): string | null {
    const { root, parts } = this.P.split(path);
    const n = parts.length;
    const id = parts[n - 1] ?? "";
    return root !== null && parts[n - 3] === "claude-code-multi-account" && parts[n - 2] === "homes" && validHomeId(id) ? id : null;
  }

  /** The id of the managed home that `~/.claude` links straight to. */
  private async slotHome(): Promise<string | null> {
    const target = await this.fs.readlink(this.P.join(this.home, ".claude")).catch(() => null);
    return target !== null && this.P.isAbsolute(target) ? this.managedHome(this.P.normalize(target)) : null;
  }

  homesDir(): string {
    return this.P.join(osDirs(this.inputs).data, "homes");
  }

  /** Where macOS keeps an alias, since a link in the home directory would be another login there. */
  aliasFile(name: string): string {
    return this.P.join(osDirs(this.inputs).data, "aliases", name);
  }

  usesAliasFiles(): boolean {
    return this.inputs.platform === "darwin";
  }

  async dirState(dir: string): Promise<AccountState> {
    try {
      return (await this.fs.stat(dir)).type === "dir" ? "ok" : "dangling";
    } catch (e) {
      return fsCode(e) === "EACCES" ? "unreadable" : "dangling";
    }
  }

  /** A new entry, before groups are known. */
  private newEntry(name: string, dir: string, state: AccountState, home: string | null = null): Entry {
    return { name, dir, state, home, file: false, ident: null, aliasOf: null, group: null, rep: null };
  }

  /** The names of a managed home, in the order of `accounts()`; never `default`. */
  async namesOfHome(id: string): Promise<string[]> {
    return (await this.accounts()).entries.filter((e) => e.home === id && e.name !== "default").map((e) => e.name);
  }

  /** The first alias of a managed home, else its id: what a record or the slot calls it. */
  async firstName(id: string): Promise<string> {
    return (await this.namesOfHome(id))[0] ?? id;
  }

  /** The path of a managed home, also when the account is `default` because the slot holds it. */
  async realDir(e: Entry): Promise<string> {
    if (e.name !== "default" || e.home === null) return e.dir;
    const named = e.group?.find((m) => m.name !== "default");
    if (named) return named.dir;
    try {
      return this.linkTarget(await this.fs.readlink(this.P.join(this.home, ".claude")));
    } catch {
      return e.dir;
    }
  }

  /** A link's stored target: absolute as is, relative against home. */
  linkTarget(target: string): string {
    return this.P.isAbsolute(target) ? this.P.normalize(target) : this.P.join(this.home, target);
  }

  /** `-custom-oauth` when `CLAUDE_CODE_CUSTOM_OAUTH_URL` is set and non-empty, else empty. */
  oauthSuffix(): string {
    return this.inputs.env["CLAUDE_CODE_CUSTOM_OAUTH_URL"] ? "-custom-oauth" : "";
  }

  /** Whether `p` exists and is a regular file after following links. */
  async isRegular(p: string): Promise<boolean> {
    try {
      return (await this.fs.stat(p)).type === "file";
    } catch {
      return false;
    }
  }

  /** The whole file as bytes, through `open`. Throws filesystem errors. */
  async readBytes(p: string, flags: readonly "NOFOLLOW"[] = []): Promise<Uint8Array> {
    const h = await this.fs.open(p, ["RDONLY", "NONBLOCK", ...flags]);
    try {
      const chunks: Uint8Array[] = [];
      let total = 0;
      for (;;) {
        const c = await h.read(65536);
        if (c.length === 0) break;
        chunks.push(c);
        total += c.length;
      }
      const out = new Uint8Array(total);
      let off = 0;
      for (const c of chunks) {
        out.set(c, off);
        off += c.length;
      }
      return out;
    } finally {
      await h.close();
    }
  }

  /** Parsed JSON of a regular file, or undefined for "no data" (missing, not a file, unreadable, invalid). */
  async readJson(p: string): Promise<unknown> {
    try {
      if ((await this.fs.stat(p)).type !== "file") return undefined;
      return JSON.parse(decodeUtf8(await this.readBytes(p)));
    } catch {
      return undefined;
    }
  }

  /** Effective global config file of an account (A1): legacy `.config.json`, else `.claude<suffix>.json`. */
  async globalConfigPath(name: string): Promise<string> {
    const home = await this.configHome(name);
    const legacy = this.P.join(home, ".config.json");
    if (await this.isRegular(legacy)) return legacy;
    const file = `.claude${this.oauthSuffix()}.json`;
    return this.P.join(name === "default" ? this.home : home, file);
  }

  /** Global config file when the config home is `home` (a CLAUDE_CONFIG_DIR value): legacy first, then the suffixed name. */
  async globalConfigForHome(home: string): Promise<string> {
    const legacy = this.P.join(home, ".config.json");
    if (await this.isRegular(legacy)) return legacy;
    return this.P.join(home, `.claude${this.oauthSuffix()}.json`);
  }

  /** Whether Credential Manager is in use on Windows: forced by env or cached in the global config at `configPath`. */
  async credentialManagerInUse(configPath: string): Promise<boolean> {
    if (this.inputs.env["CLAUDE_CODE_FORCE_WINDOWS_CREDMAN"] === "1") return true;
    const d = await this.readJson(configPath);
    if (isObject(d)) {
      const g = d["cachedGrowthBookFeatures"];
      if (isObject(g) && g["tengu_windows_credman"] === true) return true;
    }
    return false;
  }

  // ---- discovery

  accounts(): Promise<Discovery> {
    this.discovery ??= this.discover();
    return this.discovery;
  }

  private async discover(): Promise<Discovery> {
    const { P, fs } = this;
    const entries: Entry[] = [this.newEntry("default", this.defaultHome(), "ok")];
    const notADirectory: string[] = [];
    let names: string[] = [];
    try {
      names = await fs.readdir(this.home);
    } catch {
      names = [];
    }
    for (const n of names) {
      if (!n.startsWith(".claude-")) continue;
      const name = n.slice(".claude-".length);
      if (!isValidName(name)) continue;
      const path = P.join(this.home, n);
      let linkish = false;
      try {
        linkish = isLink((await fs.lstat(path)).type);
      } catch {
        entries.push(this.newEntry(name, this.canonical(name), "unreadable"));
        continue;
      }
      // a link straight to a managed home is an alias of it (A2)
      let home: string | null = null;
      let dir = this.canonical(name);
      if (linkish) {
        const target = await fs.readlink(path).catch(() => "");
        const id = P.isAbsolute(target) ? this.managedHome(P.normalize(target)) : null;
        if (id !== null) [home, dir] = [id, P.normalize(target)];
      }
      try {
        const st = await fs.stat(path);
        if (st.type !== "dir") {
          notADirectory.push(path);
          continue;
        }
        entries.push(this.newEntry(name, dir, "ok", home));
      } catch (e) {
        if (linkish) entries.push(this.newEntry(name, dir, fsCode(e) === "EACCES" ? "unreadable" : "dangling", home));
      }
    }
    await this.mergeAliasFiles(entries);
    const groups = new Map<string, Entry[]>();
    for (const e of entries) {
      if (e.state !== "ok") continue;
      try {
        e.ident = identityKey(await fs.stat(e.dir));
      } catch {
        continue;
      }
      const g = groups.get(e.ident) ?? [];
      g.push(e);
      groups.set(e.ident, g);
    }
    for (const g of groups.values()) {
      const rep = g.find((m) => m.name !== "default") ?? (g[0] as Entry);
      if (rep.name === "default") rep.home = await this.slotHome(); // the slot can hold a home that has no name
      // one link to a managed home makes the group managed, whatever the others go through
      const managed = g.find((m) => m.home !== null);
      for (const m of g) {
        m.group = g;
        m.rep = rep;
        if (m !== rep) m.aliasOf = rep.name;
        if (managed) {
          m.home = managed.home;
          if (m.name !== "default") m.dir = managed.dir;
        }
      }
    }
    return { entries, notADirectory };
  }

  /** The aliases kept as files (macOS), each with the state of the home it names. */
  private async aliasFiles(): Promise<Entry[]> {
    if (!this.usesAliasFiles()) return [];
    const names = await this.fs.readdir(this.P.join(osDirs(this.inputs).data, "aliases")).catch(() => []);
    const out: Entry[] = [];
    for (const n of names) {
      const path = this.aliasFile(n);
      const st = await this.fs.lstat(path).catch(() => null);
      if (!isValidName(n) || n === "default" || st?.type !== "file") continue;
      const e = this.newEntry(n, this.canonical(n), "unreadable");
      e.file = true;
      // ASCII space around the id is ignored; anything else makes the file unreadable
      const id = decodeUtf8(await this.readBytes(path).catch(() => new Uint8Array())).replace(/^[ \t\n\v\f\r]+|[ \t\n\v\f\r]+$/g, "");
      if (validHomeId(id)) {
        e.home = id;
        e.dir = this.P.join(this.homesDir(), id);
        e.state = await this.dirState(e.dir);
      }
      out.push(e);
    }
    return out;
  }

  /** Adds the alias files to the entries of the home directory. One name for two different directories is a conflict. */
  private async mergeAliasFiles(entries: Entry[]): Promise<void> {
    const files = await this.aliasFiles();
    if (files.length === 0) return;
    for (const f of files) {
      const same = entries.filter((e) => e.name === f.name);
      for (const e of same) {
        e.file = true;
        if (e.home === null || e.home !== f.home) Object.assign(e, { home: null, dir: this.canonical(e.name), state: "conflict" });
      }
      if (same.length === 0) entries.push(f);
    }
    entries.push(...entries.splice(1).sort((a, b) => byteCompare(a.name, b.name)));
  }

  async entry(name: string): Promise<Entry | undefined> {
    return (await this.accounts()).entries.find((e) => e.name === name) ?? this.extras.find((e) => e.name === name);
  }

  /** Accounts that count once: ok ones, with only the representative of each alias group. */
  async primaries(): Promise<Entry[]> {
    return (await this.accounts()).entries.filter((e) => e.state === "ok" && (e.rep === null || e.rep === e));
  }

  /** The managed homes that no name leads to, as far as they have been looked up. */
  unnamedHomes(): readonly Entry[] {
    return this.extras;
  }

  /** True for the same name, or two members of one alias group. */
  async sameAccount(a: string, b: string): Promise<boolean> {
    if (a === b) return true;
    const x = await this.entry(a);
    const y = await this.entry(b);
    return x !== undefined && y !== undefined && x.group !== null && y.group !== null && x.rep === y.rep;
  }

  // ---- references (A2)

  /** Gives the managed home at `dir` an entry for when no name leads to it. It goes by its id. */
  async extra(id: string, dir: string): Promise<Entry> {
    const have = this.extras.find((e) => e.name === id);
    if (have) return have;
    const e = this.newEntry(id, dir, "ok", id);
    e.rep = e;
    e.group = [e];
    const d = (await this.accounts()).entries[0] as Entry;
    if (d.home === id && d.rep && d.group) {
      e.rep = d.rep;
      e.group = [...d.group, e];
      e.aliasOf = d.rep.name;
    }
    this.extras.push(e);
    return e;
  }

  /** Finds a managed home by id: through its names, else in the homes directory. */
  private async byHome(id: string, bindPath: string | null): Promise<Entry> {
    const have = this.extras.find((e) => e.name === id);
    if (have) return have;
    for (const a of (await this.accounts()).entries) {
      if (a.home !== id || a.name === "default") continue;
      if (a.state !== "ok") throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `home ${id} is ${a.state}`, a.dir);
      return a.rep ?? a;
    }
    const dir = this.P.join(this.homesDir(), id);
    const state = await this.dirState(dir);
    if (state === "ok") return this.extra(id, dir);
    if (state === "unreadable") throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `home ${id} is unreadable`, dir);
    throw new MultiAccountError("ACCOUNT_NOT_FOUND", `home ${id} not found`, bindPath ?? dir);
  }

  private async byName(name: string, bindPath: string | null): Promise<Entry> {
    const p = this.entryPath(name);
    const a = await this.entry(name);
    if (!a) throw new MultiAccountError("ACCOUNT_NOT_FOUND", `account not found: ${name}`, bindPath ?? p);
    if (a.state === "conflict") throw new MultiAccountError("ALIAS_CONFLICT", `${name} is both an alias and another entry in the home directory`, p);
    if (a.state !== "ok") throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `account is ${a.state}: ${name}`, p);
    return a;
  }

  /** Every home once: those with a name first, then the managed homes that no name leads to. */
  async allHomes(): Promise<Entry[]> {
    const out = await this.primaries();
    const known = new Set((await this.accounts()).entries.map((e) => e.home));
    for (const id of await this.fs.readdir(this.homesDir()).catch(() => [])) {
      const dir = this.P.join(this.homesDir(), id);
      if (validHomeId(id) && !known.has(id) && (await this.dirState(dir)) === "ok") out.push(await this.extra(id, dir));
    }
    return out;
  }

  /**
   * The homes a reference means (A2): one for a name or a home id, and every home signed in to it for an account.
   * A home whose settings replace the login is not found by account.
   */
  async lookup(ref: string, bindPath: string | null = null): Promise<Entry[]> {
    if (typeof ref !== "string") throw new MultiAccountError("INVALID_NAME", `invalid account reference: ${JSON.stringify(ref)}`);
    if (isValidName(ref)) return [await this.byName(ref, bindPath)];
    if (validHomeId(ref)) return [await this.byHome(ref, bindPath)];
    const want = accountRef(ref);
    if (want === null) throw new MultiAccountError("INVALID_NAME", `invalid account reference: ${JSON.stringify(ref)}`);
    const out: Entry[] = [];
    let found: Login | null = null;
    for (const e of await this.allHomes()) {
      const l = await loginAt(this, await this.globalConfigPath(e.name));
      if (l === null || l.accountUuid !== want.account || (want.org !== null && l.organizationUuid !== want.org)) continue;
      if (await settingsReplaceLogin(this, e.dir)) continue;
      if (found !== null && !sameLogin(l, found)) {
        throw new MultiAccountError("REFERENCE_AMBIGUOUS", `account ${want.account} is signed in to several organizations here: add the organization`, bindPath);
      }
      found = l;
      out.push(e);
    }
    if (out.length === 0) throw new MultiAccountError("ACCOUNT_NOT_FOUND", `nothing is signed in to account ${ref} here`, bindPath);
    return out;
  }

  /**
   * Account gate (FORMAT.md section 4): finds the one home a reference means, for operations that read or write
   * inside it. Callers go on with the name of the result, not with the reference. `bindPath` is the path of
   * ACCOUNT_NOT_FOUND (a marker file or claimed directory).
   */
  async gate(ref: string, bindPath: string | null = null): Promise<Entry> {
    const homes = await this.lookup(ref, bindPath);
    if (homes.length > 1) {
      throw new MultiAccountError("REFERENCE_AMBIGUOUS", `account ${ref} is signed in at several homes: ${homes.map((e) => e.name).join(", ")}`, bindPath);
    }
    return homes[0] as Entry;
  }

  /** `gate`, or null when the reference leads to no single usable home. */
  async tryGate(ref: string): Promise<Entry | null> {
    try {
      return await this.gate(ref);
    } catch (e) {
      if (e instanceof MultiAccountError) return null;
      throw e;
    }
  }

  /** The name a reference stands for, or the reference itself when it leads to no single home. */
  async known(ref: string): Promise<string> {
    return (await this.tryGate(ref))?.name ?? ref;
  }

  /** Turns a reference into a name for an operation that does not need the account to exist. */
  async nameFor(ref: string): Promise<string> {
    if (typeof ref === "string" && isValidName(ref)) {
      if ((await this.entry(ref))?.state === "conflict") await this.byName(ref, null);
      return ref;
    }
    try {
      return (await this.gate(ref)).name;
    } catch (e) {
      if (e instanceof MultiAccountError && e.code === "ACCOUNT_NOT_FOUND" && validHomeId(ref)) return ref;
      throw e;
    }
  }

  // ---- spec file (A3)

  /** A valid claim is an absolute path or `~/...`; returns the normalised path, or null if invalid. */
  expandClaim(x: unknown): string | null {
    if (typeof x !== "string") return null;
    if (this.P.isAbsolute(x)) return this.P.normalize(x);
    if (x.startsWith("~/") || (this.inputs.platform === "win32" && x.startsWith("~\\"))) {
      return this.P.join(this.home, x.slice(2));
    }
    return null;
  }

  specFor(e: Entry): Promise<SpecState> {
    let s = this.specs.get(e);
    if (!s) {
      s = this.loadSpec(e);
      this.specs.set(e, s);
    }
    return s;
  }

  /** Reads and validates the spec file afresh (no cache). */
  async loadSpec(e: Entry): Promise<SpecState> {
    const p = this.P.join(e.dir, ".claude-code-multi-account.json");
    try {
      await this.fs.lstat(p);
    } catch (err) {
      const c = fsCode(err);
      return c === "ENOENT" || c === "ENOTDIR" ? { status: "none" } : { status: "invalid", path: p };
    }
    let data: unknown;
    try {
      if ((await this.fs.stat(p)).type !== "file") return { status: "invalid", path: p };
      data = JSON.parse(decodeUtf8(await this.readBytes(p)));
    } catch {
      return { status: "invalid", path: p };
    }
    return this.validateSpec(data, p);
  }

  /** Applies the A3 validity rules to parsed spec file content. */
  validateSpec(data: unknown, p: string): SpecState {
    if (!isObject(data) || jsonDepth(data) > MAX_DEPTH || data["version"] !== 1) return { status: "invalid", path: p };
    if ("login" in data && loginOf(data["login"]) === null) return { status: "invalid", path: p };
    if ("priority" in data) {
      const pr = data["priority"];
      if (typeof pr !== "number" || !Number.isInteger(pr) || Math.abs(pr) > Number.MAX_SAFE_INTEGER) {
        return { status: "invalid", path: p };
      }
    }
    if ("directories" in data) {
      const ds = data["directories"];
      if (!Array.isArray(ds) || ds.some((x) => this.expandClaim(x) === null)) return { status: "invalid", path: p };
    }
    return { status: "ok", data };
  }
}

/** Deepest nesting of arrays and objects (top-level object is level 1), iteratively. */
export function jsonDepth(x: unknown): number {
  let best = 0;
  const stack: [unknown, number][] = [[x, 1]];
  while (stack.length > 0) {
    const [v, d] = stack.pop() as [unknown, number];
    if (Array.isArray(v)) {
      best = Math.max(best, d);
      for (const c of v) stack.push([c, d + 1]);
    } else if (typeof v === "object" && v !== null) {
      best = Math.max(best, d);
      for (const c of Object.values(v)) stack.push([c, d + 1]);
    }
  }
  return best;
}

/** Maximum nesting of spec and state files. */
export const MAX_DEPTH = 100;

/**
 * Parses an RFC 3339 instant (upper-case T and Z, or a numeric offset, optional fraction) to microseconds
 * since the epoch, or null when it is not a valid one.
 */
export function parseRfc3339(s: unknown): number | null {
  if (typeof s !== "string") return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$/.exec(s);
  if (!m) return null;
  const [y, mo, d, h, mi, se] = [1, 2, 3, 4, 5, 6].map((i) => Number(m[i]));
  if ((se as number) > 59 || (h as number) > 23 || (mi as number) > 59) return null;
  const t = Date.UTC(y as number, (mo as number) - 1, d as number, h as number, mi as number, se as number);
  const check = new Date(t);
  if (check.getUTCFullYear() !== y || check.getUTCMonth() !== (mo as number) - 1 || check.getUTCDate() !== d) return null;
  const frac = m[7] ? Number((m[7].slice(1) + "000000").slice(0, 6)) : 0;
  let offMin = 0;
  const z = m[8] as string;
  if (z !== "Z") {
    const oh = Number(z.slice(1, 3));
    const om = Number(z.slice(4, 6));
    if (oh > 23 || om > 59) return null;
    offMin = (oh * 60 + om) * (z[0] === "-" ? -1 : 1);
  }
  return (t - offMin * 60_000) * 1000 + frac;
}

export function isObject(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}
