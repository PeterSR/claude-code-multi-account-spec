import { foldersFirst } from "./project.js";
import { identityKey } from "./fs.js";
import { byteCompare, decodeUtf8 } from "./bytes.js";
import { Ctx, isObject } from "./ctx.js";
import { chosen, Describer } from "./detect.js";
import { mustPlace } from "./place.js";
import { guarded, MultiAccountError } from "./errors.js";
import { projectSlug } from "./project.js";
import { SESSION_ID } from "./sessionref.js";
import { readSessionsIn } from "./sessions.js";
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

/** Lines of a transcript: split on `\n`, the last segment (no trailing newline) is dropped. */
function* lines(data: Uint8Array): Generator<Uint8Array> {
  let start = 0;
  for (let i = 0; i < data.length; i++) {
    if (data[i] === 0x0a) {
      yield data.subarray(start, i);
      start = i + 1;
    }
  }
}

/** What one pass over a transcript finds. `derived` is the `sessions` of the first `derived-from` line (B8). */
interface Scan {
  cwd: string | null;
  owner: SessionOwner | null;
  orgs: string[];
  /** `null` without a derived-from line; `[]` when its `sessions` is not a list. */
  derived: unknown[] | null;
}

async function scan(ctx: Ctx, path: string, slug: string): Promise<Scan> {
  const data = await ctx.readBytes(path, ["NOFOLLOW"]);
  let cwd: string | null = null;
  let owner: SessionOwner | null = null;
  const orgs: string[] = [];
  let derived: unknown[] | null = null;
  for (const raw of lines(data)) {
    if (raw.length > MAX_LINE_BYTES) continue;
    let obj: unknown;
    try {
      obj = JSON.parse(decodeUtf8(raw));
    } catch {
      continue;
    }
    if (!isObject(obj)) continue;
    const c = obj["cwd"];
    if (cwd === null && typeof c === "string" && projectSlug(c) === slug) cwd = c;
    const kind = obj["type"];
    if (kind === "derived-from" && derived === null) derived = Array.isArray(obj["sessions"]) ? (obj["sessions"] as unknown[]) : [];
    if (kind !== "session-owner" && kind !== "credential_org") continue;
    const org = str(obj["organizationUuid"]);
    if (org !== null && !orgs.includes(org)) orgs.push(org);
    if (kind === "session-owner") owner = { accountUuid: str(obj["accountUuid"]), organizationUuid: org };
  }
  return { cwd, owner, orgs, derived };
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
    return (await locateAmong(ctx, id, search, opts.scan !== false, true)).map((l) => l.loc);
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

/** A `SessionLocation` of one account with the first `derived-from` sessions of its transcript (B8). */
export interface LocatedSession {
  loc: ScannedLocation;
  derived: unknown[] | null;
}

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
  return (await locateAmong(ctx, id, search, true, false)) as LocatedSession[];
}

/** Bytewise, and no name last. */
export const compareNames = (a: string | null, b: string | null): number =>
  a === null || b === null ? (a === null ? 1 : 0) - (b === null ? 1 : 0) : byteCompare(a, b);

async function locateAmong(
  ctx: Ctx,
  id: string,
  search: readonly Searched[],
  read: boolean,
  links: boolean,
): Promise<{ loc: SessionLocation; derived: unknown[] | null }[]> {
  const { P, fs } = ctx;
  // with `links` a `projects` and project folders that are links are gone through, and a folder that an account has
  // under several names is given once, as `allSessions` does
  const isFolder = links ? leadsToDir(ctx) : isPlainDir(ctx);
  const rows: { ms: number; entry: { loc: SessionLocation; derived: unknown[] | null } }[] = [];
  for (const acct of search) {
    const { name, home, configDir } = acct;
    const projects = P.join(configDir, "projects");
    const hits: { slug: string; path: string; ms: number }[] = [];
    try {
      if (!(await isFolder(projects))) continue;
      const slugs = await fs.readdir(projects);
      const seen = new Set<string>();
      for (const slug of links ? await foldersFirst(ctx, projects, slugs) : slugs) {
        try {
          const folder = P.join(projects, slug);
          if (!(await isFolder(folder))) continue;
          if (links) {
            const ident = identityKey(await fs.stat(folder));
            if (seen.has(ident)) continue;
            seen.add(ident);
          }
          const path = P.join(folder, `${id}.jsonl`);
          const st = await fs.lstat(path);
          if (st.type === "file") hits.push({ slug, path, ms: Math.floor(st.mtimeMs) });
        } catch {
          /* absent or unreadable: not a location */
        }
      }
    } catch {
      continue;
    }
    if (hits.length === 0) continue;
    const states = new Set((await readSessionsIn(ctx, configDir)).filter((s) => s.sessionId === id).map((s) => s.status));
    const status = (["live", "unknown", "dead"] as const).find((x) => states.has(x)) ?? "none";
    for (const h of hits) {
      const found = read ? await scan(ctx, h.path, h.slug) : null;
      rows.push({
        ms: h.ms,
        entry: {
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
            orgsSeen: found?.orgs ?? null,
          },
          derived: found?.derived ?? null,
        },
      });
    }
  }
  rows.sort((a, b) => {
    const [x, y] = [a.entry.loc, b.entry.loc];
    return b.ms - a.ms || compareNames(x.account, y.account) || byteCompare(x.configDir, y.configDir) || byteCompare(x.slug, y.slug);
  });
  return rows.map((r) => r.entry);
}
