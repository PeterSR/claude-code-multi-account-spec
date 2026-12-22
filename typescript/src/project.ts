import { byteCompare } from "./bytes.js";
import { Ctx } from "./ctx.js";
import { guarded } from "./errors.js";
import { mustPlace } from "./place.js";
import type { AccountArg, Inputs } from "./types.js";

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

/** `(id, mtime ms)` of the transcripts of `cwd` in an account, newest first then id bytewise (no account gate). */
async function sessionsIn(ctx: Ctx, configDir: string, cwd: string): Promise<{ id: string; ms: number }[]> {
  const { P, fs } = ctx;
  const projects = P.join(configDir, "projects");
  const dir = P.join(projects, projectSlug(cwd));
  const out: { id: string; ms: number }[] = [];
  try {
    if ((await fs.lstat(projects)).type !== "dir" || (await fs.lstat(dir)).type !== "dir") return [];
    for (const n of await fs.readdir(dir)) {
      if (!n.endsWith(".jsonl")) continue;
      const id = n.slice(0, -".jsonl".length);
      if (!SESSION_ID.test(id)) continue;
      try {
        const st = await fs.lstat(P.join(dir, n));
        if (st.type === "file") out.push({ id, ms: Math.floor(st.mtimeMs) });
      } catch {
        /* vanished */
      }
    }
  } catch {
    return [];
  }
  return out.sort((a, b) => b.ms - a.ms || byteCompare(a.id, b.id));
}

/**
 * `sessionsFor(account, cwd)`: the transcripts of a project, newest first (B4). `projects` and the project folder
 * must be plain directories; only regular `<id>.jsonl` files (never links) with a valid id are listed.
 */
export function sessionsFor(inputs: Inputs, account: AccountArg, cwd: string): Promise<{ sessions: ProjectSession[] }> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const dir = typeof account === "object" ? mustPlace(account).configDir : await ctx.configHome((await ctx.gate(account)).name);
    return { sessions: (await sessionsIn(ctx, dir, cwd)).map((s) => ({ id: s.id, mtime: new Date(s.ms).toISOString() })) };
  });
}

/** One transcript of a project in one account (`sessionsForAll`). */
export interface AccountSession {
  account: string;
  /** The id of a managed home, null for another. */
  home: string | null;
  id: string;
  mtime: string;
}

/**
 * `sessionsForAll(cwd)`: `sessionsFor` of every `ok` account that is in use, one per alias group (named after its representative),
 * newest first, then account, then id (bytewise). The same id in two accounts is listed twice. A home directory that
 * cannot be listed is `IO_ERROR`.
 */
export function sessionsForAll(inputs: Inputs, cwd: string): Promise<AccountSession[]> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const rows: { account: string; home: string | null; id: string; ms: number }[] = [];
    await ctx.requireListed(ctx.nameDirs());
    for (const e of await ctx.counted()) {
      for (const s of await sessionsIn(ctx, await ctx.configHome(e.name), cwd)) rows.push({ account: e.name, home: e.home, id: s.id, ms: s.ms });
    }
    rows.sort((a, b) => b.ms - a.ms || byteCompare(a.account, b.account) || byteCompare(a.id, b.id));
    return rows.map((r) => ({ account: r.account, home: r.home, id: r.id, mtime: new Date(r.ms).toISOString() }));
  });
}
