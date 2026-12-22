import { byteCompare } from "./bytes.js";
import { Ctx } from "./ctx.js";
import { Describer } from "./detect.js";
import { guarded, MultiAccountError } from "./errors.js";
import { fsCode, identityKey, isAbsent } from "./fs.js";
import { compareNames, everywhere } from "./locate.js";
import type { Searched } from "./locate.js";
import { mustPlace } from "./place.js";
import type { AccountArg, Detected, DetectedAccount, Inputs } from "./types.js";

const SESSION_ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/;

/**
 * `projectSlug(cwd)`: the folder name Claude Code uses under `projects/` for a working directory (B4). Every
 * UTF-16 code unit that is not `[A-Za-z0-9]` becomes `-`; a result longer than 200 characters is cut to 200
 * and gets `-` plus the base 36 text of the absolute 32-bit string hash (`h * 31 + c`) of the original.
 * Pure: no account, no filesystem.
 */
export function projectSlug(cwd: string): string {
  const slug = cwd.replace(/[^A-Za-z0-9]/g, "-");
  if (slug.length <= 200) return slug;
  let h = 0;
  for (let i = 0; i < cwd.length; i++) h = (h * 31 + cwd.charCodeAt(i)) | 0;
  return `${slug.slice(0, 200)}-${Math.abs(h).toString(36)}`;
}

/** One conversation of a project. */
export interface ProjectSession {
  id: string;
  /** The transcript's mtime, UTC with three fractional digits. */
  mtime: string;
}

/** How many `lstat` calls can be open at a time: one at a time is slow with many transcripts. */
const AT_ONCE = 32;

interface Found {
  id: string;
  ms: number;
}

const newestFirst = (a: Found, b: Found): number => b.ms - a.ms || byteCompare(a.id, b.id);

/**
 * The transcripts in each of the project folders, newest first then id bytewise. Links are not listed. `unread` has what
 * may hold more: a folder that cannot be listed, and files that cannot be looked at. Neither depends on which call ends
 * first.
 */
async function transcriptsIn(ctx: Ctx, folders: readonly string[]): Promise<{ found: Found[][]; unread: string[] }> {
  const { P, fs } = ctx;
  const found: Found[][] = folders.map(() => []);
  const unread: string[] = [];
  const files: { folder: number; id: string; path: string }[] = [];
  for (const [folder, dir] of folders.entries()) {
    let names: string[];
    try {
      names = await fs.readdir(dir);
    } catch (e) {
      if (!isAbsent(e)) unread.push(dir);
      continue;
    }
    for (const n of names) {
      const id = n.slice(0, -".jsonl".length);
      if (n.endsWith(".jsonl") && SESSION_ID.test(id)) files.push({ folder, id, path: P.join(dir, n) });
    }
  }
  let next = 0;
  const look = async (): Promise<void> => {
    for (let f = files[next++]; f !== undefined; f = files[next++]) {
      try {
        const st = await fs.lstat(f.path);
        if (st.type === "file") found[f.folder]?.push({ id: f.id, ms: Math.floor(st.mtimeMs) });
      } catch (e) {
        if (fsCode(e) !== "ENOENT") unread.push(f.path);
      }
    }
  };
  await Promise.all(Array.from({ length: Math.min(AT_ONCE, files.length) }, look));
  for (const list of found) list.sort(newestFirst);
  return { found, unread };
}

/** The name of the project folder for a working directory, which is that of its real path. */
async function slugOf(ctx: Ctx, cwd: string): Promise<string> {
  if (typeof cwd !== "string" || !ctx.P.isAbsolute(cwd)) {
    const path = typeof cwd === "string" && cwd !== "" ? cwd : null;
    throw new MultiAccountError("INVALID_ENTRY", `the working directory must be an absolute path, got ${JSON.stringify(cwd)}`, path);
  }
  return projectSlug(await ctx.key(cwd));
}

const time = (ms: number): string => new Date(ms).toISOString();

/**
 * `sessionsFor(account, cwd)`: the transcripts of the project of a working directory, newest first (B4): the regular
 * `<id>.jsonl` files (never links) with a valid id in the folder of the real path of `cwd`. Links to the folder are
 * followed, as Claude Code does. A `cwd` that is not absolute is `INVALID_ENTRY`.
 */
export function sessionsFor(inputs: Inputs, account: AccountArg, cwd: string): Promise<{ sessions: ProjectSession[] }> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const slug = await slugOf(ctx, cwd);
    const dir = typeof account === "object" ? mustPlace(account).configDir : await ctx.configHome((await ctx.gate(account)).name);
    const { found } = await transcriptsIn(ctx, [ctx.P.join(dir, "projects", slug)]);
    return { sessions: (found[0] ?? []).map((s) => ({ id: s.id, mtime: time(s.ms) })) };
  });
}

/** One transcript of a project in one account (`sessionsForAll`, `allSessions`). */
export interface AccountSession {
  /** Null for a directory without a name: show `configDir` then. */
  account: string | null;
  /** The id of a managed home, null for another. */
  home: string | null;
  /** The directory of the account the transcript is in. */
  configDir: string;
  /** The project folder name. */
  slug: string;
  id: string;
  transcriptPath: string;
  /** UTC with three fractional digits. */
  mtime: string;
}

/** The result of `allSessions`. */
export interface AllSessions {
  sessions: AccountSession[];
  /**
   * The paths that may hold more sessions but cannot be read: directories, links that lead nowhere, and transcripts.
   * When it is empty, everything that can hold sessions of an account was read. Two things are not in it: a transcript
   * that is a link itself, which is never listed, and an account whose settings send its sessions to another directory,
   * which `detect` has the warning CONFIG_DIR_REDIRECTED for.
   */
  unread: string[];
}

/** A project folder whose sessions are listed for one account. */
interface Folder {
  account: Searched;
  slug: string;
  path: string;
}

/** Collects project folders, each directory once, and gives their sessions. */
class Lister {
  private readonly seen = new Set<string>();
  private readonly folders: Folder[] = [];
  readonly unread: string[] = [];

  constructor(private readonly ctx: Ctx) {}

  /** True for a directory that has not been seen under any path. What cannot be looked at is unread. */
  async first(dir: string): Promise<boolean> {
    let st;
    try {
      st = await this.ctx.fs.stat(dir);
    } catch {
      // it is there, or that cannot be told
      if (!(await this.ctx.fs.lstat(dir).then(() => false, isAbsent))) this.unread.push(dir);
      return false;
    }
    const id = identityKey(st);
    if (st.type !== "dir" || this.seen.has(id)) return false;
    this.seen.add(id);
    return true;
  }

  async add(account: Searched, slug: string): Promise<void> {
    const path = this.ctx.P.join(account.configDir, "projects", slug);
    if (await this.first(path)) this.folders.push({ account, slug, path });
  }

  /** Newest first, then account (one without a name last), then `configDir`, folder and id. */
  async sessions(): Promise<AccountSession[]> {
    const { found, unread } = await transcriptsIn(this.ctx, this.folders.map((f) => f.path));
    this.unread.push(...unread);
    const rows = this.folders.flatMap(({ account: a, slug, path }, i) =>
      (found[i] ?? []).map(({ id, ms }) => ({ ms, name: a.name, home: a.home, configDir: a.configDir, slug, id, transcriptPath: this.ctx.P.join(path, `${id}.jsonl`) })),
    );
    rows.sort(
      (a, b) => b.ms - a.ms || compareNames(a.name, b.name) || byteCompare(a.configDir, b.configDir) || byteCompare(a.slug, b.slug) || byteCompare(a.id, b.id),
    );
    return rows.map(({ ms, name: account, ...r }) => ({ account, ...r, mtime: time(ms) }));
  }
}

/** Sorts the entries of a `projects` directory: a folder goes by its own name before that of a link to it. */
export async function foldersFirst(ctx: Ctx, projects: string, slugs: readonly string[]): Promise<string[]> {
  const own: string[] = [];
  const links: string[] = [];
  for (const s of [...slugs].sort(byteCompare)) {
    const plain = await ctx.fs.lstat(ctx.P.join(projects, s)).then((st) => st.type === "dir", () => false);
    (plain ? own : links).push(s);
  }
  return [...own, ...links];
}

/** The accounts to list sessions of. A folder that several share is listed for the current one. */
function currentFirst(d: Detected): DetectedAccount[] {
  const current = (a: DetectedAccount): number => Number(d.current?.key !== a.key);
  return [...d.accounts].sort((a, b) => current(a) - current(b));
}

/**
 * `sessionsForAll(cwd)`: `sessionsFor` of every account in `accounts` of `detect`, newest first, then account (one without
 * a name last), then `configDir`, then id (bytewise). The same id in two accounts is listed twice, and a folder that
 * accounts share by a link once, for the account this process runs on or else the first. When a directory that has to be
 * listed to know the accounts cannot be, that is `IO_ERROR`.
 */
export function sessionsForAll(inputs: Inputs, cwd: string): Promise<AccountSession[]> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const slug = await slugOf(ctx, cwd);
    const lister = new Lister(ctx);
    for (const a of currentFirst(await everywhere(ctx))) await lister.add(a, slug);
    return lister.sessions();
  });
}

/**
 * `allSessions()`: the sessions of every project in every account in `accounts` of `detect`, in the order of
 * `sessionsForAll` (B4). No transcript is opened, and those of subagents are not listed. A session that was copied to
 * another account is listed for both. What cannot be read is in `unread` and is no error, and a machine where Claude Code
 * has not been used gives two empty lists.
 */
export function allSessions(inputs: Inputs): Promise<AllSessions> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const d = await new Describer(ctx, false).detectQuick();
    const lister = new Lister(ctx);
    for (const w of d.warnings) {
      if ((w.code === "LISTING_FAILED" || w.code === "CONFIG_DIR_MISSING") && w.path !== undefined) lister.unread.push(w.path);
    }
    lister.unread.push(...d.unavailable.map((a) => a.configDir));
    // apart from the folders: a link to the `projects` of another account must not make that account count as listed
    const roots = new Lister(ctx);
    for (const account of currentFirst(d)) {
      const projects = ctx.P.join(account.configDir, "projects");
      if (!(await roots.first(projects))) continue;
      let slugs: string[];
      try {
        slugs = await ctx.fs.readdir(projects);
      } catch (e) {
        if (!isAbsent(e)) lister.unread.push(projects);
        continue;
      }
      for (const s of await foldersFirst(ctx, projects, slugs)) await lister.add(account, s);
    }
    const sessions = await lister.sessions();
    return { sessions, unread: [...new Set([...lister.unread, ...roots.unread])].sort(byteCompare) };
  });
}
