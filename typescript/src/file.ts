// Which account a file belongs to (SPEC A2). A port of go/file.go.
import { Ctx } from "./ctx.js";
import { Describer } from "./detect.js";
import { guarded, MultiAccountError } from "./errors.js";
import type { AccountOfDirectory, Detected, DetectedAccount, DetectOptions, Inputs } from "./types.js";

const SESSION_ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/;

/** Options of `accountOfFile`. */
export interface AccountOfFileOptions extends DetectOptions {
  /**
   * An earlier result of `detect` in the same environment. The answer is then about that moment, and the accounts are not
   * looked for again. Give it when there are many paths.
   */
  detected?: Detected;
}

/**
 * `accountOfFile(path, {logins, detected})` (A2): the account that a transcript belongs to, or any other file in a config
 * directory, as `accountAt` describes it, and null when there is none. The file need not exist. A transcript in a
 * directory that is not listed gives a custom account. `INVALID_ENTRY` for a path that is not absolute.
 *
 * The file of a session that two accounts share belongs to the one that the path leads through, else to the one this
 * process runs on, else to the first of them.
 *
 * Store paths below `projectsDir`, not below `~/.claude`: after a switch, an old path below `~/.claude` gives the account
 * that is there now.
 */
export function accountOfFile(inputs: Inputs, path: string, opts: AccountOfFileOptions = {}): Promise<AccountOfDirectory | null> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    if (typeof path !== "string" || !ctx.P.isAbsolute(path)) {
      throw new MultiAccountError("INVALID_ENTRY", `the path must be absolute, got ${JSON.stringify(path)}`);
    }
    const describer = new Describer(ctx, opts.logins !== false);
    const d = opts.detected ?? (await describer.detectQuick());
    const dir = await homeOfFile(ctx, path, d);
    return dir === null ? null : describer.stated(await describer.accountAt(dir, d));
  });
}

/** The config directory that a file belongs to. */
async function homeOfFile(ctx: Ctx, given: string, d: Detected): Promise<string | null> {
  const { P } = ctx;
  const path = P.normalize(given);
  const real = await ctx.key(path);
  const form = transcriptHome(ctx, path);
  for (const p of [path, real]) {
    const inside = await accountAbove(ctx, p, d);
    if (inside === null) continue;
    const t = transcriptHome(ctx, p);
    if (t === null || !below(ctx, t, inside)) return inside;
    break;
  }
  // as written too, since a folder below `projectsDir` can lead elsewhere
  for (const p of [real, path]) {
    const shared = accountSharing(ctx, p, d);
    if (shared === null) continue;
    const t = transcriptHome(ctx, p);
    if (t === null || !below(ctx, t, P.parent(shared.projectsDir) ?? shared.projectsDir)) return shared.configDir;
    break;
  }
  return form;
}

/** The nearest directory at or above `path` that is that of an account. */
async function accountAbove(ctx: Ctx, path: string, d: Detected): Promise<string | null> {
  const keys = new Set([...d.accounts, ...d.unavailable].map((a) => a.key));
  for (let p: string | null = path; p !== null; p = ctx.P.parent(p)) {
    if (keys.has(await ctx.key(p))) return p;
  }
  return null;
}

/** The account whose transcripts are where a real path leads: the deepest `projectsDir`, then the current one, then the first. */
function accountSharing(ctx: Ctx, real: string, d: Detected): DetectedAccount | null {
  let best: DetectedAccount | null = null;
  for (const a of d.accounts) {
    if (!below(ctx, real, a.projectsDir)) continue;
    if (best === null || below(ctx, a.projectsDir, best.projectsDir) || (a.projectsDir === best.projectsDir && d.current?.key === a.key)) best = a;
  }
  return best;
}

/** Whether a normalised path is below `dir`, by text. */
function below({ P }: Ctx, path: string, dir: string): boolean {
  const stem = dir.endsWith(P.sep) ? dir.slice(0, -P.sep.length) : dir;
  return path.length > dir.length && path.startsWith(stem + P.sep);
}

/** The config directory of a path that has the form of a transcript, also of a subagent. */
function transcriptHome({ P }: Ctx, path: string): string | null {
  const { root, parts } = P.split(path);
  const n = parts.length;
  if (!parts[n - 1]?.endsWith(".jsonl")) return null;
  for (let i = n - 3; i >= 0; i--) {
    if (parts[i] !== "projects" || !isSlug(parts[i + 1] as string)) continue;
    let id = parts[i + 2] as string;
    if (i + 3 === n) id = id.slice(0, -".jsonl".length);
    else if (parts[i + 3] !== "subagents") continue;
    if (SESSION_ID.test(id)) return (root ?? "") + parts.slice(0, i).join(P.sep);
  }
  return null;
}

/** Whether a folder has the name that Claude Code gives to that of an absolute path. */
const isSlug = (s: string): boolean => s.startsWith("-") || (s.length > 2 && /^[A-Za-z]--/.test(s));
