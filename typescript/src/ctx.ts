import { randomBytes } from "node:crypto";
import { byteCompare, decodeUtf8, fold } from "./bytes.js";
import { settingsReplaceLogin } from "./env.js";
import { MultiAccountError } from "./errors.js";
import type { Warning } from "./errors.js";
import { fsCode, identityKey, isAbsent, isLink } from "./fs.js";
import type { Fs, FsStat } from "./fs.js";
import { loginAt, loginOf, sameLogin } from "./login.js";
import { osDirs } from "./osdirs.js";
import { pathOps } from "./paths.js";
import type { PathOps } from "./paths.js";
import { slotState } from "./slot.js";
import { RESERVED_NAMES } from "./reserved-data.js";
import type { AccountKind, AccountState, Clock, DirectoryState, Env, Inputs, Login } from "./types.js";

const NAME_RE = /^[a-z0-9][a-z0-9_-]{0,31}$/;
const HOME_ID_RE = /^h\.[0-9a-f]{12}$/;
const UUID_RE = /^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$/;

/** The longest file that is read as JSON (A3). A longer one counts as one that is not valid JSON. */
/** How many links are followed before it counts as a loop. */
const MAX_LINKS = 40;
export const MAX_JSON_BYTES = 64 * 1024 * 1024;

/** The names a global config file can have (A1). As evidence they all count, whatever the caller's environment says. */
const CONFIG_FILE_NAMES = [".claude.json", ".claude-custom-oauth.json", ".config.json"];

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

/**
 * `dangling` is a link, or an alias file, that leads nowhere. The rules are about that, and what is reported is `gone` or
 * `unreadable` (`Ctx.shownState`).
 */
export type EntryState = "ok" | "dangling" | "unreadable" | "conflict";

/** One account directory found by discovery, plus the facts every operation needs. */
export interface Entry {
  name: string;
  /** Config dir: canonical path, `$HOME/.claude` for default, the path of a managed home. */
  dir: string;
  state: EntryState;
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
  /** The names that follow `~/.claude` (A2), on `default` and what represents its directory. */
  also?: string[];
}

export interface Discovery {
  /** `default` first, then named accounts bytewise. Every entry, also those that are not listed (A2). */
  entries: Entry[];
  /** The names that follow `~/.claude` (A2). They are not in `entries`, since nothing is decided by them. */
  followers: Map<string, Entry>;
  byName: Map<string, Entry>;
  notADirectory: string[];
}

/** What a directory held when it was first looked at. */
interface Listing {
  names: string[];
  error: unknown;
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
  private readonly extras = new Map<string, Entry>();
  private readonly listings = new Map<string, Promise<Listing>>();
  private managedSlot: Promise<boolean> | undefined;
  /** What each `settings.json` says, so that it is read once in a call. */
  readonly settings = new Map<string, Promise<{ settingsEnv: Record<string, unknown>; helper: boolean }>>();
  private homeNames: Map<string, string[]> | undefined;
  /** The environment, after A4 step 0 once something is resolved. */
  env: Env;
  /** `ignoreHookEnv` had something to drop. */
  hookDropped = false;
  /** Not knowing which accounts there are is an error when claims are searched or a pool is read (B1). */
  needNames = false;

  constructor(readonly inputs: Inputs) {
    this.P = pathOps(inputs.platform);
    this.fs = inputs.fs;
    this.env = inputs.env;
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

  /** `$HOME/.claude`. */
  defaultHome(): string {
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

  /** The state of an entry that exists, and whether it leads to a directory (A2 Discovery). */
  async entryState(path: string): Promise<{ state: EntryState; isDir: boolean }> {
    let type;
    try {
      type = (await this.fs.stat(path)).type;
    } catch (e) {
      const c = fsCode(e);
      return { state: c === "ENOENT" || c === "ENOTDIR" || c === "ELOOP" ? "dangling" : "unreadable", isDir: false };
    }
    if (type !== "dir") return { state: "ok", isDir: false };
    return { state: (await this.closed(path)) ? "unreadable" : "ok", isDir: true };
  }

  /** The state of a directory that may or may not be there (A2 Gone, or not to be read now). */
  async directoryState(path: string): Promise<DirectoryState> {
    const { state, isDir } = await this.entryState(path);
    if (state === "dangling" || (state === "ok" && !isDir)) return this.lostState(path);
    return state === "ok" ? "ok" : "unreadable";
  }

  /** The state of an entry as it is reported. */
  async shownState(e: Entry): Promise<AccountState> {
    return e.state === "dangling" ? this.lostState(e.dir) : e.state;
  }

  /**
   * Of a path that leads to no directory: whether what it leads to is gone, or may be somewhere that cannot be looked
   * at now. With nothing there it is gone only when the directory that would hold it can be listed and is not one for
   * drives. Links are followed as far as they lead. A loop is not gone: nobody deleted anything. Nor is it gone when a
   * link on the way has `..` after a name in its target: where that leads depends on a directory that is not there.
   */
  async lostState(path: string): Promise<"gone" | "unreadable"> {
    try {
      return (await this.fs.stat(path)).type === "dir" ? "unreadable" : "gone";
    } catch (e) {
      if (!isAbsent(e)) return "unreadable";
    }
    const { at, sure } = await this.follow(path);
    const holder = this.P.parent(at);
    if (!sure || holder === null || (await this.holdsDrives(holder))) return "unreadable";
    try {
      await this.fs.lstat(at);
      return "unreadable"; // it has just come back
    } catch (e) {
      if (fsCode(e) !== "ENOENT") return "unreadable";
    }
    return this.fs.readdir(holder).then(
      () => "gone" as const,
      () => "unreadable" as const,
    );
  }

  /**
   * Whether drives are mounted right in a directory, given by its key. Their mount points can be removed with them. Each of
   * the directories for drives can be a link, such as `/mnt` to `/var/mnt`, so their keys are compared.
   */
  private async holdsDrives(dir: string): Promise<boolean> {
    if (this.inputs.platform === "win32") return false;
    const is = async (path: string, of: string | null = dir): Promise<boolean> => of !== null && this.samePath(of, await this.key(path));
    for (const p of ["/Volumes", "/mnt", "/media"]) if (await is(p)) return true;
    for (const users of ["/media", "/run/media"]) {
      // these have a directory for each user
      if (await is(users, this.P.parent(dir))) return true;
      for (const name of await this.fs.readdir(users).catch(() => [])) if (await is(this.P.join(users, name))) return true;
    }
    return false;
  }

  /** Whether a path leads over the entry `~/.claude` while that is a link, so that it can lead to another account tomorrow. */
  async canMove(path: string): Promise<boolean> {
    let def: FsStat;
    try {
      def = await this.fs.lstat(this.P.join(this.home, ".claude"));
    } catch {
      return false;
    }
    if (!isLink(def.type)) return false;
    const ident = identityKey(def);
    for (let p: string | null = this.P.normalize(path); p !== null; p = this.P.parent(p)) {
      try {
        const st = await this.fs.lstat(p);
        if (identityKey(st) === ident || (isLink(st.type) && (await this.arrivesAt(p, ident)))) return true;
      } catch {
        /* nothing to see at this level */
      }
    }
    return false;
  }

  /** Whether a directory cannot be looked into: looking for a file in it fails, and not because it is missing. */
  async closed(dir: string): Promise<boolean> {
    try {
      await this.fs.lstat(this.P.join(dir, ".claude-code-multi-account.json"));
      return false;
    } catch (e) {
      const c = fsCode(e);
      return c !== "ENOENT" && c !== "ENOTDIR";
    }
  }

  /**
   * `lstat` for an operation that writes: null only for what is not there (ENOENT, ENOTDIR). Anything else that
   * keeps it from being looked at is IO_ERROR with the path (A3).
   */
  async lookAt(path: string): Promise<FsStat | null> {
    try {
      return await this.fs.lstat(path);
    } catch (e) {
      if (isAbsent(e)) return null;
      const why = e instanceof Error ? e.message : String(e);
      throw new MultiAccountError("IO_ERROR", `cannot look at ${path}: ${why}`, path);
    }
  }

  /** `entryState` of a managed home, which has to be a directory. */
  async dirState(dir: string): Promise<EntryState> {
    const { state, isDir } = await this.entryState(dir);
    return !isDir && state === "ok" ? "dangling" : state;
  }

  // ---- directory listings

  private listing(dir: string): Promise<Listing> {
    let l = this.listings.get(dir);
    if (!l) {
      l = this.readListing(dir);
      this.listings.set(dir, l);
    }
    return l;
  }

  private async readListing(dir: string): Promise<Listing> {
    let names: string[] = [];
    try {
      names = await this.fs.readdir(dir);
    } catch (error) {
      const c = fsCode(error);
      if (c !== "ENOENT" && (c !== "ENOTDIR" || dir === this.home)) return { names, error };
      const at = await this.deadLink(dir);
      if (at === null) return { names, error: null };
      return { names, error: new MultiAccountError("IO_ERROR", `cannot list ${dir}: the link ${at} on the way leads nowhere`, dir) };
    }
    // alias files that are listed and cannot be reached must not be passed over
    if (names.length > 0 && this.usesAliasFiles() && dir === this.aliasesDir() && (await this.closed(dir))) {
      return { names: [], error: new Error(`cannot search ${dir}`) };
    }
    return { names, error: null };
  }

  /** The first part of `path` that is a link that leads nowhere, or null. What is behind one may well be there. */
  private async deadLink(path: string): Promise<string | null> {
    const { root, parts } = this.P.split(path);
    let at = root ?? "";
    for (const part of parts) {
      at = this.P.join(at, part);
      let link: boolean;
      try {
        link = isLink((await this.fs.lstat(at)).type);
      } catch {
        return null;
      }
      if (link && !(await this.fs.stat(at).then(() => true, () => false))) return at;
    }
    return null;
  }

  /** The entries of a directory that says which accounts there are, read once so that every part sees the same. */
  async listDir(dir: string): Promise<string[]> {
    return (await this.listing(dir)).names;
  }

  /** The directories that hold the names of accounts. */
  nameDirs(): string[] {
    return this.usesAliasFiles() ? [this.home, this.aliasesDir()] : [this.home];
  }

  private aliasesDir(): string {
    return this.P.join(osDirs(this.inputs).data, "aliases");
  }

  /** The directories that have to be listed to know every account. */
  accountDirs(): string[] {
    return [...this.nameDirs(), this.homesDir()];
  }

  /** Those of `dirs` that are there and cannot be listed. */
  async unlisted(dirs: readonly string[]): Promise<string[]> {
    const out: string[] = [];
    for (const d of dirs) if ((await this.listing(d)).error !== null) out.push(d);
    return out;
  }

  async listingWarnings(dirs: readonly string[]): Promise<Warning[]> {
    return (await this.unlisted(dirs)).map((path) => ({
      code: "LISTING_FAILED" as const,
      message: "this directory cannot be listed, so accounts may be missing",
      path,
    }));
  }

  /** IO_ERROR when one of `dirs` cannot be listed. */
  async requireListed(dirs: readonly string[]): Promise<void> {
    const [d] = await this.unlisted(dirs);
    if (d === undefined) return;
    const { error } = await this.listing(d);
    // ours says more than that: it names the link that leads nowhere
    if (error instanceof MultiAccountError) throw error;
    const why = error instanceof Error ? error.message : String(error);
    throw new MultiAccountError("IO_ERROR", `cannot list ${d}: ${why}`, d);
  }

  /** `requireListed` of the name directories, when the caller must not take that for a machine without claims. */
  async claimsKnown(): Promise<void> {
    if (this.needNames) await this.requireListed(this.nameDirs());
  }

  // ---- evidence (A2)

  /** A regular file, or a link that cannot be followed: Claude Code writes its global config through one. */
  async hasFile(path: string): Promise<boolean> {
    let link: boolean;
    try {
      link = isLink((await this.fs.lstat(path)).type);
    } catch {
      return false;
    }
    try {
      return (await this.fs.stat(path)).type === "file";
    } catch {
      return link;
    }
  }

  /** Whether a directory has a global config file of its own. */
  async hasOwnConfig(dir: string): Promise<boolean> {
    for (const n of CONFIG_FILE_NAMES) if (await this.hasFile(this.P.join(dir, n))) return true;
    return false;
  }

  /** Whether Claude Code or a tool of this spec has used a directory. */
  async hasEvidence(dir: string): Promise<boolean> {
    try {
      await this.fs.lstat(this.P.join(dir, ".claude-code-multi-account.json"));
      return true;
    } catch {
      return this.hasOwnConfig(dir);
    }
  }

  /** Whether plain claude has a global config file. */
  async hasHomeConfig(): Promise<boolean> {
    return (
      (await this.hasFile(this.P.join(this.home, ".claude.json"))) ||
      (await this.hasFile(this.P.join(this.home, ".claude-custom-oauth.json")))
    );
  }

  /** Whether `~/.claude` leads to the directory of `e`. `default` is always the first of its group. */
  leadsToDefault(e: Entry): boolean {
    return e.group?.[0]?.name === "default";
  }

  /** Whether an account belongs in a list (A2). The rule is about the directory, not about one of its names. */
  async counts(e: Entry): Promise<boolean> {
    if (e.home !== null || e.state !== "ok") return true;
    if (e.name !== "default") return this.leadsToDefault(e) || this.hasEvidence(e.dir);
    try {
      if ((await this.fs.stat(e.dir)).type === "dir") return true;
    } catch {
      /* not there */
    }
    return this.hasHomeConfig();
  }

  /** The `primaries` that belong in a list. */
  async counted(): Promise<Entry[]> {
    const out: Entry[] = [];
    for (const e of await this.primaries()) if (await this.counts(e)) out.push(e);
    return out;
  }

  slotManaged(): Promise<boolean> {
    this.managedSlot ??= slotState(this).then((s) => s.state === "managed");
    return this.managedSlot;
  }

  /**
   * Whether `e` is a directory that `~/.claude` leads to and that has no global config of its own: what is signed in
   * there is in `~/.claude.json`, and only plain claude finds it (A2). In a managed slot it is a link into `e`.
   */
  async usesDefaultConfig(e: Entry): Promise<boolean> {
    return this.leadsToDefault(e) && !(await this.hasOwnConfig(e.dir)) && !(await this.slotManaged());
  }

  kindOf(e: Entry): AccountKind {
    return e.home !== null ? "managed" : e.name === "default" ? "default" : "plain";
  }

  /** All names of the directory of `e`, sorted bytewise. */
  aliasesOf(e: Entry): string[] {
    const names = (e.group ?? [e]).filter((m) => m.name !== m.home).map((m) => m.name);
    return [...names, ...(e.also ?? [])].sort(byteCompare);
  }

  /** Whether two paths are one directory: by identity when both exist, else by normalised path. */
  async sameDir(a: string, b: string): Promise<boolean> {
    try {
      return identityKey(await this.fs.stat(a)) === identityKey(await this.fs.stat(b));
    } catch {
      return this.samePath(a, b);
    }
  }

  /** Whether two paths are one directory now. A key that is not sure proves nothing: only device and inode do then. */
  async oneDir(a: string, b: string): Promise<boolean> {
    const [x, y] = [await this.follow(a), await this.follow(b)];
    return (x.sure && y.sure && x.at === y.at) || this.sameDir(a, b);
  }

  /** Whether two paths are the same as texts, normalised, and folded on a case-insensitive file system. */
  samePath(a: string, b: string): boolean {
    const f = (s: string): string => (this.fs.caseInsensitive ? fold(this.P.normalize(s)) : this.P.normalize(s));
    return f(a) === f(b);
  }

  /**
   * The real path of `dir` (A2 Keys). Links are followed as far as they lead, so that a directory on a drive that is
   * not there now keeps its key.
   */
  async key(dir: string): Promise<string> {
    return (await this.follow(dir)).at;
  }

  /**
   * `key`, and whether that is sure: a target with `..` after a name is folded as text when nothing is there, and that
   * name can be a link on a drive that is not mounted.
   */
  async follow(dir: string): Promise<{ at: string; sure: boolean }> {
    let hops = 0;
    let sure = true;
    const real = async (p: string): Promise<string> => {
      let failure: string | undefined;
      try {
        return await this.fs.realpath(p);
      } catch (e) {
        failure = fsCode(e);
      }
      const parent = this.P.parent(p);
      if (parent === null) return p;
      const up = await real(parent);
      const q = this.P.join(up, this.P.split(p).parts.at(-1) as string);
      if ((failure === "ENOENT" || failure === "ENOTDIR") && hops < MAX_LINKS) {
        const t = await this.fs.readlink(q).catch(() => null);
        if (t !== null) {
          hops++;
          sure &&= !this.goesUpAfterName(t);
          return real(this.P.isAbsolute(t) ? this.P.normalize(t) : this.P.join(up, t));
        }
      }
      return q;
    };
    return { at: await real(this.P.normalize(dir)), sure };
  }

  /** Whether a path goes up again after it went into a directory. */
  private goesUpAfterName(path: string): boolean {
    let named = false;
    for (const c of path.split(this.inputs.platform === "win32" ? /[\\/]+/ : /\/+/)) {
      if (c === ".." && named) return true;
      named ||= c !== "" && c !== ".." && c !== ".";
    }
    return false;
  }

  /** A new entry, before groups are known. */
  private newEntry(name: string, dir: string, state: EntryState, home: string | null = null): Entry {
    return { name, dir, state, home, file: false, ident: null, aliasOf: null, group: null, rep: null };
  }

  /** The names of a managed home, in the order of `accounts()`; never `default`. */
  async namesOfHome(id: string): Promise<string[]> {
    const { entries } = await this.accounts();
    if (!this.homeNames) {
      this.homeNames = new Map();
      for (const e of entries) {
        if (e.home === null || e.name === "default") continue;
        const names = this.homeNames.get(e.home);
        if (names) names.push(e.name);
        else this.homeNames.set(e.home, [e.name]);
      }
    }
    return this.homeNames.get(id) ?? [];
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
    return this.env["CLAUDE_CODE_CUSTOM_OAUTH_URL"] ? "-custom-oauth" : "";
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
  async readBytes(p: string, flags: readonly "NOFOLLOW"[] = [], stopAfter = Infinity): Promise<Uint8Array> {
    const h = await this.fs.open(p, ["RDONLY", "NONBLOCK", ...flags]);
    try {
      const chunks: Uint8Array[] = [];
      let total = 0;
      for (;;) {
        const c = await h.read(65536);
        if (c.length === 0) break;
        chunks.push(c);
        total += c.length;
        if (total >= stopAfter) break;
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

  /** The whole of a file that is read as JSON; throws when it is longer than `MAX_JSON_BYTES`, or on a filesystem error. */
  async readJsonBytes(p: string): Promise<Uint8Array> {
    const tooLong = (): Error => new Error(`longer than ${MAX_JSON_BYTES} bytes: ${p}`);
    if ((await this.fs.stat(p)).size > MAX_JSON_BYTES) throw tooLong();
    const data = await this.readBytes(p, [], MAX_JSON_BYTES + 1);
    if (data.length > MAX_JSON_BYTES) throw tooLong();
    return data;
  }

  /** Parsed JSON of a regular file, or undefined for "no data" (missing, not a file, unreadable, too long, invalid). */
  async readJson(p: string): Promise<unknown> {
    try {
      if ((await this.fs.stat(p)).type !== "file") return undefined;
      return JSON.parse(decodeUtf8(await this.readJsonBytes(p)));
    } catch {
      return undefined;
    }
  }

  /** The global config file of an account (A1), which for one that only plain claude has used is that of `default` (A2). */
  async globalConfigPath(name: string): Promise<string> {
    if (name !== "default") {
      const e = await this.entry(name);
      if (e && (await this.usesDefaultConfig(e))) name = "default";
    }
    return this.ownGlobalConfigPath(name);
  }

  /** Where Claude Code started as that account looks: legacy `.config.json`, else `.claude<suffix>.json`. */
  async ownGlobalConfigPath(name: string): Promise<string> {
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
    if (this.env["CLAUDE_CODE_FORCE_WINDOWS_CREDMAN"] === "1") return true;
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

  /** `~/.claude`, which discovery always has. It is `ok` when it does not exist yet. */
  private async defaultEntry(notADirectory: string[]): Promise<Entry> {
    const e = this.newEntry("default", this.defaultHome(), "ok");
    let link: boolean;
    try {
      link = isLink((await this.fs.lstat(e.dir)).type);
    } catch (err) {
      const c = fsCode(err);
      if (c !== "ENOENT" && c !== "ENOTDIR") e.state = "unreadable";
      return e;
    }
    const { state, isDir } = await this.entryState(e.dir);
    if (isDir || state === "unreadable" || link) e.state = state;
    if (!isDir && state === "ok") notADirectory.push(e.dir);
    return e;
  }

  private async discover(): Promise<Discovery> {
    const { P, fs } = this;
    const notADirectory: string[] = [];
    const entries: Entry[] = [await this.defaultEntry(notADirectory)];
    for (const n of await this.listDir(this.home)) {
      if (!n.startsWith(".claude-")) continue;
      const name = n.slice(".claude-".length);
      // ~/.claude-default is not default
      if (!isValidName(name) || name === "default") continue;
      const path = P.join(this.home, n);
      let linkish: boolean;
      try {
        linkish = isLink((await fs.lstat(path)).type);
      } catch {
        // the marker file of the home directory is no account, whatever keeps it from being looked at
        if (n !== ".claude-code-multi-account") entries.push(this.newEntry(name, this.canonical(name), "unreadable"));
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
      const { state, isDir } = await this.entryState(path);
      // the marker file of the home directory, and not known to be a directory
      if (n === ".claude-code-multi-account" && !isDir && state !== "ok") continue;
      if (!isDir) {
        // the marker file of the home directory is not an entry someone meant as an account
        if (state === "ok" && n !== ".claude-code-multi-account") notADirectory.push(path);
        if (state === "unreadable" || (state === "dangling" && linkish)) entries.push(this.newEntry(name, dir, state, home));
        continue;
      }
      entries.push(this.newEntry(name, dir, state, home));
    }
    await this.mergeAliasFiles(entries);
    const { followers, noDefault } = await this.takeFollowers(entries);
    const groups = new Map<string, Entry[]>();
    for (const e of entries) {
      if (e.state !== "ok") continue;
      try {
        const st = await fs.stat(e.dir);
        if (st.type !== "dir") continue;
        e.ident = identityKey(st);
      } catch {
        continue;
      }
      const g = groups.get(e.ident);
      if (g) g.push(e);
      else groups.set(e.ident, [e]);
    }
    for (const g of groups.values()) {
      const rep = g.find((m) => m.name !== "default") ?? (g[0] as Entry);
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
    const def = entries[0] as Entry;
    if ((def.group?.length ?? 0) < 2) def.home = await this.slotHome(); // the slot can hold a home that has no name
    this.nameFollowers(def, followers, noDefault);
    const byName = new Map(entries.map((e) => [e.name, e]));
    // as a reference such a name means the account it leads to now
    for (const f of followers) byName.set(f.name, f.rep ?? f);
    return { entries, followers: new Map(followers.map((f) => [f.name, f])), byName, notADirectory };
  }

  /** Takes the names that follow `~/.claude` out of `entries`. */
  private async takeFollowers(entries: Entry[]): Promise<{ followers: Entry[]; noDefault: boolean }> {
    let def: FsStat | null = null;
    try {
      def = await this.fs.lstat(this.P.join(this.home, ".claude"));
    } catch (e) {
      // not there for a moment during a switch on Windows: the names are then known by where they point
      if (!isAbsent(e)) return { followers: [], noDefault: false };
    }
    if (def !== null && !isLink(def.type)) return { followers: [], noDefault: false };
    const ident = def === null ? null : identityKey(def);
    const out: Entry[] = [];
    for (let i = entries.length - 1; i > 0; i--) {
      const e = entries[i] as Entry;
      // an alias file holds an id, so it follows nothing
      if (e.file || !(await this.arrivesAt(this.entryPath(e.name), ident))) continue;
      entries.splice(i, 1);
      out.unshift(e);
    }
    return { followers: out, noDefault: def === null };
  }

  /**
   * Whether following a link, one at a time, leads over the entry `~/.claude`, which `lstat` identifies as `def`
   * (null when it is not there).
   */
  private async arrivesAt(path: string, def: string | null): Promise<boolean> {
    for (let hops = 0; hops < MAX_LINKS; hops++) {
      let t: string;
      try {
        t = await this.fs.readlink(path);
      } catch {
        return false;
      }
      // not normalised: `..` behind a link leads where the system takes it
      if (!this.P.isAbsolute(t)) t = (this.P.parent(path) ?? path) + this.P.sep + t;
      const [dir, last] = this.splitLast(t);
      if (last === "..") return false; // a directory above, which is not the entry
      try {
        const real = await this.fs.realpath(dir);
        path = this.P.join(real, last);
        // by its name too, since a switch replaces the link and with it device and inode
        if ((this.fs.caseInsensitive ? fold(last) : last) === ".claude" && (await this.isHomeDir(real))) return true;
        const at = identityKey(await this.fs.lstat(path));
        if (at === def) return true;
      } catch {
        return false;
      }
    }
    return false;
  }

  private async isHomeDir(dir: string): Promise<boolean> {
    return identityKey(await this.fs.stat(dir)) === identityKey(await this.fs.stat(this.home));
  }

  /** Splits a path that is not normalised before its last component. Separators and `.` at the end say nothing. */
  private splitLast(s: string): [dir: string, last: string] {
    const isSep = (c: string | undefined): boolean => c === "/" || (this.inputs.platform === "win32" && c === "\\");
    for (;;) {
      let end = s.length;
      while (end > 0 && isSep(s[end - 1])) end--;
      let i = end;
      while (i > 0 && !isSep(s[i - 1])) i--;
      const last = s.slice(i, end);
      if (last !== "." || i === 0) return [s.slice(0, i), last];
      s = s.slice(0, i);
    }
  }

  /** Describes the names that follow `~/.claude` by the account they mean now, and adds them to its names. */
  private nameFollowers(def: Entry, followers: readonly Entry[], noDefault: boolean): void {
    if (followers.length === 0) return;
    if (noDefault) {
      // they lead nowhere, so no account has them as a name
      for (const f of followers) f.state = "dangling";
      return;
    }
    const rep = def.rep ?? def;
    const also = followers.map((f) => f.name);
    for (const f of followers) {
      f.state = def.state;
      if (f.state === "ok") Object.assign(f, { home: rep.home, dir: rep.dir, rep, group: def.group, aliasOf: rep.name });
    }
    for (const m of def.group ?? [def]) m.also = also;
  }

  /** The entry of a name that follows `~/.claude`. */
  async follower(name: string): Promise<Entry | undefined> {
    return (await this.accounts()).followers.get(name);
  }

  /** The accounts and the names that follow `~/.claude`, `default` first and then by name. */
  async allEntries(): Promise<Entry[]> {
    const { entries, followers } = await this.accounts();
    if (followers.size === 0) return entries;
    const [def, ...rest] = entries;
    return [def as Entry, ...[...rest, ...followers.values()].sort((a, b) => byteCompare(a.name, b.name))];
  }

  /** The aliases kept as files (macOS), each with the state of the home it names. */
  private async aliasFiles(): Promise<Entry[]> {
    if (!this.usesAliasFiles()) return [];
    const names = await this.listDir(this.aliasesDir());
    const out: Entry[] = [];
    for (const n of names) {
      const path = this.aliasFile(n);
      const st = await this.fs.lstat(path).catch(() => null);
      if (!isValidName(n) || n === "default" || st?.type !== "file") continue;
      const e = this.newEntry(n, this.canonical(n), "unreadable");
      e.file = true;
      // ASCII space around the id is ignored; anything else makes the file unreadable
      const id = decodeUtf8(await this.readJsonBytes(path).catch(() => new Uint8Array())).replace(/^[ \t\n\v\f\r]+|[ \t\n\v\f\r]+$/g, "");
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
    const byName = new Map(entries.map((e) => [e.name, e]));
    for (const f of files) {
      const e = byName.get(f.name);
      if (!e) {
        entries.push(f);
        continue;
      }
      e.file = true;
      if (e.home === null || e.home !== f.home) Object.assign(e, { home: null, dir: this.canonical(e.name), state: "conflict" });
    }
    entries.push(...entries.splice(1).sort((a, b) => byteCompare(a.name, b.name)));
  }

  async entry(name: string): Promise<Entry | undefined> {
    return (await this.accounts()).byName.get(name) ?? this.extras.get(name);
  }

  /** Accounts that count once: ok ones, with only the representative of each alias group. */
  async primaries(): Promise<Entry[]> {
    return (await this.accounts()).entries.filter((e) => e.state === "ok" && (e.rep === null || e.rep === e));
  }

  /** The managed homes that no name leads to, as far as they have been looked up. */
  lookedUpHomes(): Entry[] {
    return [...this.extras.values()];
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
    const have = this.extras.get(id);
    if (have) return have;
    const e = this.newEntry(id, dir, await this.dirState(dir), id);
    e.rep = e;
    e.group = [e];
    const d = (await this.accounts()).entries[0] as Entry;
    if (d.home === id && d.rep && d.group) {
      e.rep = d.rep;
      e.group = [...d.group, e];
      e.aliasOf = d.rep.name;
      if (d.also) e.also = d.also;
    }
    this.extras.set(id, e);
    return e;
  }

  /** Finds a managed home by id: through its names, else in the homes directory. */
  private async byHome(id: string, bindPath: string | null): Promise<Entry> {
    const have = this.extras.get(id);
    if (have?.state === "ok") return have;
    for (const a of (await this.accounts()).entries) {
      if (a.home !== id || a.name === "default") continue;
      if (a.state !== "ok") throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `home ${id} is ${await this.shownState(a)}: ${a.dir}`, a.dir);
      return a.rep ?? a;
    }
    const dir = this.P.join(this.homesDir(), id);
    const { state, isDir } = await this.entryState(dir);
    if (state === "ok" && isDir) return this.extra(id, dir);
    if (state === "unreadable" || (state === "dangling" && (await this.isLinkAt(dir)))) {
      throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `home ${id} is ${await this.directoryState(dir)}: ${dir}`, dir);
    }
    await this.requireListed(this.accountDirs());
    throw new MultiAccountError("ACCOUNT_NOT_FOUND", `home ${id} not found`, bindPath ?? dir);
  }

  private async byName(name: string, bindPath: string | null): Promise<Entry> {
    // default can always be addressed, whatever its state
    if (name === "default") return (await this.accounts()).entries[0] as Entry;
    const p = this.entryPath(name);
    const a = await this.entry(name);
    if (!a) await this.requireListed(this.nameDirs());
    if (!a) throw new MultiAccountError("ACCOUNT_NOT_FOUND", `account not found: ${name}`, bindPath ?? p);
    if (a.state === "conflict") throw new MultiAccountError("ALIAS_CONFLICT", `${name} is both an alias and another entry in the home directory`, p);
    if (a.state !== "ok") throw new MultiAccountError("ACCOUNT_UNAVAILABLE", `account ${name} is ${await this.shownState(a)}: ${p}`, p);
    return a;
  }

  /**
   * The managed homes that no name leads to, by id, also those that cannot be read. A directory is given once: one
   * that is listed by a name, or under an earlier id, is left out.
   */
  async unnamedHomes(): Promise<Entry[]> {
    const known = new Set<string>();
    const seen = new Set<string>();
    const identity = (dir: string): Promise<string | null> => this.fs.stat(dir).then(identityKey, () => null);
    for (const e of (await this.accounts()).entries) {
      if (e.home !== null) known.add(e.home);
      if ((e.state === "ok" || e.state === "unreadable") && (await this.counts(e))) {
        const i = await identity(e.dir);
        if (i !== null) seen.add(i);
      }
    }
    const out: Entry[] = [];
    for (const id of await this.listDir(this.homesDir())) {
      const dir = this.P.join(this.homesDir(), id);
      if (!validHomeId(id) || known.has(id) || !(await this.isHomeEntry(dir))) continue;
      const i = await identity(dir);
      if (i !== null && seen.has(i)) continue;
      if (i !== null) seen.add(i);
      out.push(await this.extra(id, dir));
    }
    return out;
  }

  private async isLinkAt(path: string): Promise<boolean> {
    return this.fs.lstat(path).then((s) => isLink(s.type), () => false);
  }

  /**
   * Whether an entry of the homes directory is a home: a directory, one that cannot be looked at, or a link that leads
   * nowhere. A file there is not.
   */
  private async isHomeEntry(dir: string): Promise<boolean> {
    const { state, isDir } = await this.entryState(dir);
    if (state === "ok") return isDir;
    return state !== "dangling" || this.isLinkAt(dir);
  }

  /** Every home that can be read, once: those with a name first, then the managed homes that no name leads to. */
  async allHomes(): Promise<Entry[]> {
    return [...(await this.primaries()), ...(await this.unnamedHomes()).filter((e) => e.state === "ok")];
  }

  /**
   * The homes a reference means (A2): one for a name or a home id, and every home signed in to it for an account.
   * A home whose settings replace the login is not found by account.
   */
  async lookup(
    ref: string,
    bindPath: string | null = null,
    loginFor: (e: Entry) => Promise<Login | null> = async (e) => loginAt(this, await this.globalConfigPath(e.name)),
  ): Promise<Entry[]> {
    if (typeof ref !== "string") throw new MultiAccountError("INVALID_NAME", `invalid account reference: ${JSON.stringify(ref)}`);
    if (isValidName(ref)) return [await this.byName(ref, bindPath)];
    if (validHomeId(ref)) return [await this.byHome(ref, bindPath)];
    const want = accountRef(ref);
    if (want === null) throw new MultiAccountError("INVALID_NAME", `invalid account reference: ${JSON.stringify(ref)}`);
    const out: Entry[] = [];
    let found: Login | null = null;
    // also when one is found: there may be another
    await this.requireListed(this.accountDirs());
    for (const e of await this.allHomes()) {
      const l = await loginFor(e);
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

  /**
   * `gate`, or null when the reference leads to no single usable home. A reference that cannot be followed because
   * something cannot be listed is still IO_ERROR (A2).
   */
  async tryGate(ref: string): Promise<Entry | null> {
    try {
      return await this.gate(ref);
    } catch (e) {
      if (e instanceof MultiAccountError && e.code !== "IO_ERROR") return null;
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
      if (await this.follower(ref)) {
        const def = (await this.accounts()).entries[0] as Entry;
        return (def.rep ?? def).name;
      }
      const e = await this.entry(ref);
      // it may be there
      if (!e) await this.requireListed(this.nameDirs());
      if (e?.state === "conflict") await this.byName(ref, null);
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
      data = JSON.parse(decodeUtf8(await this.readJsonBytes(p)));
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
