import { byteCompare, decodeUtf8 } from "./bytes.js";
import { Ctx, isObject } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { projectSlug } from "./project.js";
import { SESSION_ID } from "./sessionref.js";
import { readSessions } from "./sessions.js";
import type { Inputs } from "./types.js";

const MAX_LINE_BYTES = 65536;

/** The last `session-owner` record of a transcript; a part is null when absent or not a string. */
export interface SessionOwner {
  accountUuid: string | null;
  organizationUuid: string | null;
}

/** One transcript of a session id (`locateSession`, B4). */
export interface SessionLocation {
  /** The alias group's representative. */
  account: string;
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
  /** Organizations the conversation has been sent to, first seen first. */
  orgsSeen: string[];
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

async function scan(ctx: Ctx, path: string, slug: string): Promise<{ cwd: string | null; owner: SessionOwner | null; orgs: string[] }> {
  const data = await ctx.readBytes(path, ["NOFOLLOW"]);
  let cwd: string | null = null;
  let owner: SessionOwner | null = null;
  const orgs: string[] = [];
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
    if (kind !== "session-owner" && kind !== "credential_org") continue;
    const org = str(obj["organizationUuid"]);
    if (org !== null && !orgs.includes(org)) orgs.push(org);
    if (kind === "session-owner") owner = { accountUuid: str(obj["accountUuid"]), organizationUuid: org };
  }
  return { cwd, owner, orgs };
}

/**
 * `locateSession(id)` (B4): finds a session in every `ok` account (one per alias group, named after its
 * representative). One entry per project folder that holds `<id>.jsonl` as a regular file; folders and
 * transcripts that are links are skipped. Newest transcript first, then account, then folder. No match is an
 * empty list. `INVALID_SESSION_ID` for an id that fails the grammar; a transcript that cannot be read is
 * `IO_ERROR`.
 */
export function locateSession(inputs: Inputs, id: string): Promise<SessionLocation[]> {
  return guarded(async () => {
    if (typeof id !== "string" || !SESSION_ID.test(id)) {
      throw new MultiAccountError("INVALID_SESSION_ID", `invalid session id: ${JSON.stringify(id)}`);
    }
    const ctx = new Ctx(inputs);
    const { P, fs } = ctx;
    const rows: { ms: number; entry: SessionLocation }[] = [];
    for (const acct of await ctx.primaries()) {
      const name = acct.name;
      const projects = P.join(ctx.configHome(name), "projects");
      const hits: { slug: string; path: string; ms: number }[] = [];
      try {
        if ((await fs.lstat(projects)).type !== "dir") continue;
        for (const slug of await fs.readdir(projects)) {
          try {
            const folder = P.join(projects, slug);
            if ((await fs.lstat(folder)).type !== "dir") continue;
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
      const states = new Set((await readSessions(ctx, name)).filter((s) => s.sessionId === id).map((s) => s.status));
      const status = (["live", "unknown", "dead"] as const).find((x) => states.has(x)) ?? "none";
      for (const h of hits) {
        const { cwd, owner, orgs } = await scan(ctx, h.path, h.slug);
        rows.push({
          ms: h.ms,
          entry: { account: name, slug: h.slug, transcriptPath: h.path, mtime: new Date(h.ms).toISOString(), cwd, status, owner, orgsSeen: orgs },
        });
      }
    }
    rows.sort((a, b) => b.ms - a.ms || byteCompare(a.entry.account, b.entry.account) || byteCompare(a.entry.slug, b.entry.slug));
    return rows.map((r) => r.entry);
  });
}
