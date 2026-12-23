import { foldersFirst } from "./project.js";
import { identityKey, isAbsent, isLink } from "./fs.js";
import { byteCompare, decodeUtf8 } from "./bytes.js";
import { Ctx, isObject } from "./ctx.js";
import { chosen, Describer } from "./detect.js";
import { mustPlace } from "./place.js";
import { guarded, MultiAccountError } from "./errors.js";
import { isLoginId } from "./login.js";
import { projectSlug } from "./project.js";
import { SESSION_ID } from "./sessionref.js";
import { scanSessions } from "./sessions.js";
import type { AccountArg, Detected, Inputs } from "./types.js";

const MAX_LINE_BYTES = 65536;

/** The last `session-owner` record of a transcript; a part is null when absent or not a string. */
export interface SessionOwner {
  accountUuid: string | null;
  organizationUuid: string | null;
}

/** One transcript of a session id (`locateSession`, B4). */
export interface SessionLocation {
  /** The name of the account, null for a directory without one: show `configDir` then. */
  account: string | null;
  /** The id of a managed home, null for another. */
  home: string | null;
  /** The directory of the account that the transcript is in. */
  configDir: string;
  /** The project folder name. */
  slug: string;
  transcriptPath: string;
  /** UTC with three fractional digits. */
  mtime: string;
  /** Where `claude --resume` must run: the first `cwd` in the transcript whose project slug is `slug`. */
  cwd: string | null;
  /** B3 for this session id in this account: `live`, else `unknown`, else `dead`, else `none`. */
  status: "live" | "unknown" | "dead" | "none";
  owner: SessionOwner | null;
  /** Organizations the conversation has been sent to, first seen first. Null when the transcript was not read. */
  orgsSeen: string[] | null;
}

const str = (x: unknown): string | null => (typeof x === "string" ? x : null);

/** What one pass over a transcript finds. */
export interface Transcript {
  cwd: string | null;
  owner: SessionOwner | null;
  orgsSeen: string[];
  /** A line about an organization does not say which, may not be finished, or is broken. Only what compares organizations asks (B8). */
  orgUnknown: boolean;
  /** The `sessions` of the first `derived-from` line, `[]` when that is no list, null without such a line (B8). */
  derived: unknown[] | null;
}

/**
 * Gives the lines of a transcript that are not too long, until `line` returns false. It reads in pieces. `ended` is false
 * for a last line without a newline, which may be half written. A failure is `IO_ERROR` naming the transcript. What
 * `line` gets is only good until it returns.
 */
async function transcriptLines(ctx: Ctx, path: string, line: (text: Uint8Array, ended: boolean) => boolean): Promise<void> {
  const failed = (e: unknown): never => {
    throw new MultiAccountError("IO_ERROR", `cannot read ${path}: ${e instanceof Error ? e.message : String(e)}`, path);
  };
  const h = await ctx.fs.open(path, ["RDONLY", "NOFOLLOW", "NONBLOCK"]).catch(failed);
  try {
    const held = new Uint8Array(MAX_LINE_BYTES);
    let length = 0;
    let long = false;
    for (;;) {
      const piece = await h.read(65536).catch(failed);
      if (piece.length === 0) break;
      for (let start = 0; start < piece.length; ) {
        const end = piece.indexOf(0x0a, start);
        const part = piece.subarray(start, end < 0 ? piece.length : end);
        start = end < 0 ? piece.length : end + 1;
        long ||= length + part.length > MAX_LINE_BYTES;
        if (!long) {
          held.set(part, length);
          length += part.length;
        }
        if (end < 0) continue;
        if (!long && length > 0 && !line(held.subarray(0, length), true)) return;
        [length, long] = [0, false];
      }
    }
    if (!long && length > 0) line(held.subarray(0, length), false);
  } finally {
    await h.close();
  }
}

/** The object of a line, null for other JSON, and undefined for what is not strict UTF-8 JSON. */
function transcriptObject(text: Uint8Array): Record<string, unknown> | null | undefined {
  try {
    const value: unknown = JSON.parse(decodeUtf8(text));
    return isObject(value) ? value : null;
  } catch {
    return undefined;
  }
}

/** The `cwd` of a line when its project folder is `slug`. */
function cwdOf(obj: Record<string, unknown> | null | undefined, slug: string): string | null {
  const c = obj?.["cwd"];
  return typeof c === "string" && projectSlug(c) === slug ? c : null;
}

const asBuffer = (bytes: Uint8Array): Buffer => Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength);

/** The `cwd` that `scan` gives, read no further than it has to be. Null also when the transcript cannot be read. */
export async function transcriptCwd(ctx: Ctx, path: string, slug: string): Promise<string | null> {
  let cwd: string | null = null;
  try {
    await transcriptLines(ctx, path, (text, ended) => {
      const bytes = asBuffer(text);
      // only an escape can write that key in another way
      if (ended && (bytes.includes('"cwd"') || bytes.includes("\\u"))) cwd = cwdOf(transcriptObject(text), slug);
      return cwd === null;
    });
  } catch (e) {
    if (!(e instanceof MultiAccountError)) throw e;
  }
  return cwd;
}

/** Reads a whole transcript, in pieces. */
export async function scan(ctx: Ctx, path: string, slug: string): Promise<Transcript> {
  const found: Transcript = { cwd: null, owner: null, orgsSeen: [], orgUnknown: false, derived: null };
  await transcriptLines(ctx, path, (text, ended) => {
    const obj = transcriptObject(text);
    if (obj === undefined) {
      // a process that was killed can leave half a line, and the next one goes on in it
      const bytes = asBuffer(text);
      found.orgUnknown ||= bytes.includes("session-owner") || bytes.includes("credential_org");
    }
    if (!obj) return true;
    const kind = obj["type"];
    const aboutOrg = kind === "session-owner" || kind === "credential_org";
    if (!ended) {
      found.orgUnknown ||= aboutOrg;
      return true;
    }
    found.cwd ??= cwdOf(obj, slug);
    if (kind === "derived-from" && found.derived === null) found.derived = Array.isArray(obj["sessions"]) ? (obj["sessions"] as unknown[]) : [];
    if (!aboutOrg) return true;
    const org = str(obj["organizationUuid"]);
    if (org !== null && !found.orgsSeen.includes(org)) found.orgsSeen.push(org);
    found.orgUnknown ||= !isLoginId(org);
    if (kind === "session-owner") found.owner = { accountUuid: str(obj["accountUuid"]), organizationUuid: org };
    return true;
  });
  return found;
}

/** A directory to look for sessions in. */
export interface Searched {
  name: string | null;
  home: string | null;
  configDir: string;
}

/**
 * `locateSession(id, accounts?, {scan})` (B4): finds a session in every account in `accounts` of `detect`, or in the
 * given ones, which can be new. These are references and account objects, mixed; a directory is searched once. One entry
 * per project folder that holds `<id>.jsonl` as a regular file. Links to folders are followed, as Claude Code does, and a
 * transcript that is a link is skipped. A folder that two accounts share gives an entry for each, since each can resume it.
 * Newest transcript first, then account (one without a name last), then `configDir`, then folder. No match is an empty
 * list. `INVALID_SESSION_ID` for an id that fails the grammar; a transcript that cannot be read is `IO_ERROR`, and so,
 * without `accounts`, is a directory that has to be listed to know them and cannot be. With `scan: false` no transcript
 * is opened, and `cwd`, `owner` and `orgsSeen` are null, which means that they are not known.
 */
export function locateSession(
  inputs: Inputs,
  id: string,
  accounts?: readonly AccountArg[] | null,
  opts: { scan?: boolean } = {},
): Promise<SessionLocation[]> {
  return guarded(async () => {
    if (typeof id !== "string" || !SESSION_ID.test(id)) {
      throw new MultiAccountError("INVALID_SESSION_ID", `invalid session id: ${JSON.stringify(id)}`);
    }
    const ctx = new Ctx(inputs);
    const search = accounts == null ? (await everywhere(ctx)).accounts : await searchedIn(ctx, accounts);
    return (await locateAmong(ctx, id, search, opts.scan !== false, true)).entries.map((l) => l.loc);
  });
}

/** What `detect` gives, without logins. It is an error when the accounts cannot all be known. */
export async function everywhere(ctx: Ctx): Promise<Detected> {
  await ctx.requireListed(ctx.accountDirs());
  return new Describer(ctx, false).detectQuick();
}

/** Whether a path is a directory or a link to one. Claude Code follows links to its project folders. */
const leadsToDir = (ctx: Ctx) => (path: string): Promise<boolean> => ctx.fs.stat(path).then((st) => st.type === "dir", () => false);

/** Whether a path itself is a directory, and no link to one: what moves sessions goes through no link. */
const isPlainDir = (ctx: Ctx) => (path: string): Promise<boolean> => ctx.fs.lstat(path).then((st) => st.type === "dir", () => false);

/** What `selectAccounts` gives for the references, and then the objects as they are. */
async function searchedIn(ctx: Ctx, accounts: readonly AccountArg[]): Promise<Searched[]> {
  const references = accounts.filter((a): a is string => typeof a === "string");
  const describer = new Describer(ctx, false);
  const out: Searched[] = [];
  for (const e of await chosen(ctx, references)) out.push(await describer.detected(e));
  for (const a of accounts) {
    if (typeof a === "string") continue;
    const p = mustPlace(a);
    const key = await ctx.key(p.configDir);
    let have = false;
    for (const s of out) have ||= (await ctx.sameDir(s.configDir, p.configDir)) || (await ctx.key(s.configDir)) === key;
    if (!have) out.push(p);
  }
  return out;
}

/** A location in an account that has a name, with its transcript read. */
export type ScannedLocation = SessionLocation & { account: string; orgsSeen: string[] };

/** A `SessionLocation` with its `mtime` in milliseconds and the rest of what its transcript says. */
export interface Located<L extends SessionLocation = SessionLocation> {
  loc: L;
  ms: number;
  /** Not every session record of the account could be read, so that `status` may be too low. */
  recordsUnread: boolean;
  orgUnknown: boolean;
  derived: unknown[] | null;
}

export type LocatedSession = Located<ScannedLocation>;

/**
 * `locateSession` in the account of that (representative) name, for a valid id. It finds nothing behind a link: this is
 * for what moves sessions and follows their moves (B4 step 4).
 */
export async function locateIn(ctx: Ctx, id: string, name: string): Promise<LocatedSession[]> {
  const found = [...(await ctx.primaries()), ...ctx.lookedUpHomes()].filter((e) => e.name === name);
  // it may be there
  if (found.length === 0) await ctx.requireListed(ctx.nameDirs());
  const configDir = found.length > 0 ? await ctx.configHome(name) : "";
  const search = found.map((e) => ({ name, home: e.home, configDir }));
  return (await locateAmong(ctx, id, search, true, false)).entries as LocatedSession[];
}

/** Bytewise, and no name last. */
export const compareNames = (a: string | null, b: string | null): number =>
  a === null || b === null ? (a === null ? 1 : 0) - (b === null ? 1 : 0) : byteCompare(a, b);

/**
 * The entries of a projects directory in which the transcript of a session can be seen, and the paths that may hold it
 * but cannot be looked into. It takes one look for each folder, since there can be thousands.
 */
async function foldersWith(ctx: Ctx, projects: string, id: string): Promise<{ slugs: string[]; unread: string[] }> {
  const { P, fs } = ctx;
  // a link that leads to what cannot be looked at, and is not known to be gone
  const lost = async (path: string): Promise<boolean> =>
    (await fs.lstat(path).then((st) => isLink(st.type), () => false)) && (await ctx.directoryState(path)) === "unreadable";
  const slugs: string[] = [];
  const unread: string[] = [];
  let names: string[];
  try {
    names = await fs.readdir(projects);
  } catch (e) {
    if (!isAbsent(e) || (await lost(projects))) unread.push(projects);
    return { slugs, unread };
  }
  for (const slug of names) {
    const folder = P.join(projects, slug);
    try {
      await fs.lstat(P.join(folder, `${id}.jsonl`));
      slugs.push(slug);
    } catch (e) {
      if (!isAbsent(e) || (await lost(folder))) unread.push(folder);
    }
  }
  return { slugs, unread };
}

/**
 * Finds a session in directories, and says which paths may hold it too but cannot be looked at. With `links` a
 * `projects` and project folders that are links are gone through, and a folder that an account has under several names is
 * given once, as `allSessions` does.
 */
export async function locateAmong(
  ctx: Ctx,
  id: string,
  search: readonly Searched[],
  read: boolean,
  links: boolean,
): Promise<{ entries: Located[]; unread: string[] }> {
  const { P, fs } = ctx;
  const isFolder = links ? leadsToDir(ctx) : isPlainDir(ctx);
  const rows: Located[] = [];
  const unread: string[] = [];
  for (const acct of search) {
    const { name, home, configDir } = acct;
    const projects = P.join(configDir, "projects");
    const hits: { slug: string; path: string; ms: number }[] = [];
    const folders = await foldersWith(ctx, projects, id);
    unread.push(...folders.unread);
    if (folders.slugs.length === 0) continue;
    // it was there a moment ago: without links, one that is a link is passed over on purpose
    const gone = (slug: string): void => void unread.push(P.join(projects, slug));
    if (!(await isFolder(projects))) {
      if (links) folders.slugs.forEach(gone);
      continue;
    }
    const seen = new Set<string>();
    for (const slug of links ? await foldersFirst(ctx, projects, folders.slugs) : folders.slugs) {
      try {
        const folder = P.join(projects, slug);
        if (!(await isFolder(folder))) {
          if (links) gone(slug);
          continue;
        }
        if (links) {
          const ident = identityKey(await fs.stat(folder));
          if (seen.has(ident)) continue;
          seen.add(ident);
        }
        const path = P.join(folder, `${id}.jsonl`);
        const st = await fs.lstat(path);
        if (st.type === "file") hits.push({ slug, path, ms: Math.floor(st.mtimeMs) });
      } catch {
        gone(slug);
      }
    }
    if (hits.length === 0) continue;
    // records that cannot be read are no record for the status of an entry
    const records = await scanSessions(ctx, configDir).catch(() => null);
    const recordsUnread = records === null || records.unread.length > 0;
    const states = new Set((records?.sessions ?? []).filter((s) => s.sessionId === id).map((s) => s.status));
    const status = (["live", "unknown", "dead"] as const).find((x) => states.has(x)) ?? "none";
    for (const h of hits) {
      const found = read ? await scan(ctx, h.path, h.slug) : null;
      rows.push({
        loc: {
          account: name,
          home,
          configDir,
          slug: h.slug,
          transcriptPath: h.path,
          mtime: new Date(h.ms).toISOString(),
          cwd: found?.cwd ?? null,
          status,
          owner: found?.owner ?? null,
          orgsSeen: found?.orgsSeen ?? null,
        },
        ms: h.ms,
        recordsUnread,
        orgUnknown: found?.orgUnknown ?? false,
        derived: found?.derived ?? null,
      });
    }
  }
  rows.sort((a, b) => {
    const [x, y] = [a.loc, b.loc];
    return b.ms - a.ms || compareNames(x.account, y.account) || byteCompare(x.configDir, y.configDir) || byteCompare(x.slug, y.slug);
  });
  return { entries: rows, unread };
}
