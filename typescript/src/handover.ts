import { removeAll } from "./atomic.js";
import { byteCompare } from "./bytes.js";
import { Ctx } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { isAbsent } from "./fs.js";
import { notInUse } from "./sessions.js";
import type { HandoverResult, Inputs } from "./types.js";

const SESSION_ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/;

/** Options of `handoverSession`. `force` overrides sessions of unknown state, never live ones. */
export interface HandoverOptions {
  overwrite?: boolean;
  force?: boolean;
  /**
   * For moving a session back to an account that still holds an older copy: when every destination transcript
   * that has a source counterpart is a byte prefix of it (equal counts), every destination location of the id
   * is replaced as with `overwrite`; otherwise `SESSION_DIVERGED`. Ignored with `overwrite`; with no pair of
   * transcripts the plain `SESSION_EXISTS` rule applies. Right after the source liveness check it also refuses
   * `SESSION_LIVE` for a session with this id in the target that B3 reports live (or unknown without `force`),
   * and `SESSION_EXISTS` for a target transcript under a project folder where the source has none.
   */
  fastForward?: boolean;
}

/**
 * `handoverSession(id, from, to, {overwrite, force})`: copies a conversation so `claude --resume <id>` works
 * under another account (B4). Copy, never move; `from` is never touched. Only regular files and directories
 * are copied (links, FIFOs and devices are listed in `skipped`). The copy is built under temporary names next
 * to each destination location and swapped in, so a failure leaves the destination as it was. Returns the
 * copied files and the skipped entries, relative to the config home with `/` separators, sorted bytewise.
 */
export function handoverSession(
  inputs: Inputs,
  id: string,
  from: string,
  to: string,
  opts: HandoverOptions = {},
): Promise<HandoverResult> {
  return guarded(() => handover(inputs, id, from, to, opts));
}

/** The read only view of the locations of one session id in a config home. */
export interface HomeSurvey {
  root: string;
  /** By relative path (`projects`, `projects/<slug>`, `tasks`, ...): whether it is there and not a plain directory. */
  blocked: Map<string, boolean>;
  /** Plain-dir slugs, sorted bytewise. */
  slugs: string[];
  locs: { rel: string; type: string }[];
  /** The project folders that cannot be looked into, sorted bytewise. */
  closed: string[];
}

export interface HandoverSurvey {
  src: HomeSurvey;
  dst: HomeSurvey;
}

const transcriptRel = (slug: string, id: string): string => `projects/${slug}/${id}.jsonl`;

function at(ctx: Ctx, root: string, rel: string): string {
  const { P } = ctx;
  const p = P.join(root, ...rel.split("/"));
  if (p !== root && !p.startsWith(root + P.sep)) throw new MultiAccountError("INVALID_SESSION_ID", `location escapes the config home: ${rel}`);
  return p;
}

const has = (s: HomeSurvey, rel: string, type: string): boolean => s.locs.some((l) => l.rel === rel && l.type === type);

/** The slugs with a transcript, in order. */
const transcripts = (s: HomeSurvey, id: string): string[] => s.slugs.filter((slug) => has(s, transcriptRel(slug, id), "file"));

/** Whether there is a location in that project folder. */
const under = (s: HomeSurvey, slug: string): boolean => s.locs.some((l) => l.rel.startsWith(`projects/${slug}/`));

/**
 * Finds the locations of a session in one config home, by `lstat`, under its own project folders and the `others`.
 * Nothing behind a parent that is a link or not a directory is one. What cannot be looked at is IO_ERROR, except
 * for a project folder, which then is in `closed`.
 */
async function surveyOf(ctx: Ctx, root: string, id: string, others: readonly string[]): Promise<HomeSurvey> {
  const s: HomeSurvey = { root, blocked: new Map(), slugs: [], locs: [], closed: [] };
  const plain = async (rel: string): Promise<boolean> => {
    const st = await ctx.lookAt(at(ctx, root, rel));
    if (st === null) return false;
    s.blocked.set(rel, st.type !== "dir");
    return st.type === "dir";
  };
  if (await plain("projects")) {
    const dir = at(ctx, root, "projects");
    let names: string[] = [];
    try {
      names = await ctx.fs.readdir(dir);
    } catch (e) {
      if (!isAbsent(e)) throw new MultiAccountError("IO_ERROR", `cannot list ${dir}: ${e instanceof Error ? e.message : String(e)}`, dir);
    }
    for (const n of [...names].sort(byteCompare)) if (await plain(`projects/${n}`)) s.slugs.push(n);
  }
  for (const d of ["file-history", "session-env", "tasks"]) await plain(d);
  const look = async (rel: string): Promise<{ rel: string; type: string } | null> => {
    const st = await ctx.lookAt(at(ctx, root, rel));
    return st === null ? null : { rel, type: st.type };
  };
  if (s.blocked.get("projects") !== true) {
    for (const slug of [...new Set([...s.slugs, ...others])].sort(byteCompare)) {
      let found: ({ rel: string; type: string } | null)[];
      try {
        // one of the others may be there under another spelling, on a file system that ignores case
        if (!s.slugs.includes(slug)) await plain(`projects/${slug}`);
        if (s.blocked.get(`projects/${slug}`) === true) continue;
        found = [await look(transcriptRel(slug, id)), await look(`projects/${slug}/${id}`)];
      } catch (e) {
        if (!(e instanceof MultiAccountError) || e.code !== "IO_ERROR") throw e;
        s.closed.push(slug);
        continue;
      }
      for (const l of found) if (l !== null) s.locs.push(l);
    }
  }
  for (const d of ["file-history", "session-env", "tasks"]) {
    if (s.blocked.get(d) === true) continue;
    const l = await look(`${d}/${id}`);
    if (l !== null) s.locs.push(l);
  }
  return s;
}

/**
 * Looks at the source and then at the destination (B4). What cannot be looked at is IO_ERROR when a handover could
 * then lose something or leave it out. Another closed project folder is passed over.
 */
export async function surveyHandover(ctx: Ctx, id: string, from: string, to: string): Promise<HandoverSurvey> {
  const unknown = (s: HomeSurvey, slug: string): MultiAccountError => {
    const p = at(ctx, s.root, transcriptRel(slug, id));
    return new MultiAccountError("IO_ERROR", `whether the session is in this folder cannot be looked at: ${p}`, p);
  };
  const [fromHome, toHome] = [await ctx.configHome(from), await ctx.configHome(to)];
  const src = await surveyOf(ctx, fromHome, id, []);
  const first = src.closed[0];
  if (first !== undefined && transcripts(src, id).length === 0) throw unknown(src, first); // it may be there
  const dst = await surveyOf(ctx, toHome, id, src.slugs);
  for (const slug of src.closed) if (under(dst, slug)) throw unknown(src, slug); // it would be taken away uncompared
  for (const slug of dst.closed) if (under(src, slug)) throw unknown(dst, slug); // it would be written there
  return { src, dst };
}

/** Fails when a directory in `path`, or `path` itself, cannot be listed, so that removing it would stop halfway. */
async function requireRemovable(ctx: Ctx, path: string): Promise<void> {
  const st = await ctx.lookAt(path);
  if (st === null || st.type !== "dir") return;
  let names: string[];
  try {
    names = await ctx.fs.readdir(path);
  } catch (e) {
    throw new MultiAccountError("IO_ERROR", `cannot list ${path}: ${e instanceof Error ? e.message : String(e)}`, path);
  }
  for (const n of names) await requireRemovable(ctx, ctx.P.join(path, n));
}

export type TargetHolds = "none" | "prefix" | "diverged" | "other";

/**
 * What a fast-forward would do (B4, B8): `none` when the destination holds no location, `diverged` (with the
 * first such destination transcript) when a destination transcript is not a byte prefix of its source
 * counterpart, `prefix` when every pair is, `other` when locations exist but no source slug has a transcript in both.
 */
export async function fastForwardState(ctx: Ctx, id: string, sv: HandoverSurvey): Promise<{ holds: TargetHolds; path: string | null }> {
  if (sv.dst.locs.length === 0) return { holds: "none", path: null };
  let pairs = 0;
  for (const slug of transcripts(sv.src, id)) {
    const rel = transcriptRel(slug, id);
    if (!has(sv.dst, rel, "file")) continue;
    pairs++;
    const [sp, dp] = [at(ctx, sv.src.root, rel), at(ctx, sv.dst.root, rel)];
    const [sb, db] = [await ctx.readBytes(sp, ["NOFOLLOW"]), await ctx.readBytes(dp, ["NOFOLLOW"])];
    if (db.length > sb.length || Buffer.compare(sb.subarray(0, db.length), db) !== 0) return { holds: "diverged", path: dp };
  }
  return { holds: pairs > 0 ? "prefix" : "other", path: null };
}

async function handover(inputs: Inputs, id: string, source: string, target: string, opts: HandoverOptions): Promise<HandoverResult> {
  const ctx = new Ctx(inputs);
  const { P, fs } = ctx;
  if (typeof id !== "string" || !SESSION_ID.test(id)) {
    throw new MultiAccountError("INVALID_SESSION_ID", `invalid session id: ${JSON.stringify(id)}`);
  }
  const from = (await ctx.gate(source)).name;
  const to = (await ctx.gate(target)).name;
  if (await ctx.sameAccount(from, to)) throw new MultiAccountError("SAME_ACCOUNT", `${from} and ${to} are the same account`);
  const sv = await surveyHandover(ctx, id, from, to);
  const [src, dst] = [sv.src.root, sv.dst.root];
  const [srcLocs, dstLocs] = [sv.src.locs, sv.dst.locs];
  if (!srcLocs.some((l) => l.type === "file" || l.type === "dir")) {
    throw new MultiAccountError("SESSION_NOT_FOUND", `session ${id} not found in ${from}`);
  }
  await notInUse(ctx, src, opts.force === true, [], id);
  if (opts.fastForward === true && opts.overwrite !== true) {
    // the target's copy is about to be replaced: refuse while it is in use, and refuse a transcript under a slug
    // where the source has none (it would be deleted without being compared)
    await notInUse(ctx, dst, opts.force === true, [], id);
    const ours = transcripts(sv.src, id);
    for (const slug of transcripts(sv.dst, id)) {
      if (!ours.includes(slug)) {
        throw new MultiAccountError("SESSION_EXISTS", `${to} holds ${transcriptRel(slug, id)} and ${from} has no such transcript`);
      }
    }
  }
  for (const { rel } of srcLocs) {
    const parts = rel.split("/");
    const needed = parts[0] === "projects" ? ["projects", `projects/${parts[1]}`] : [parts[0] as string];
    for (const p of needed) {
      if (sv.dst.blocked.get(p) === true) {
        throw new MultiAccountError("DESTINATION_BLOCKED", `destination parent is not a plain directory: ${p}`, at(ctx, dst, p));
      }
    }
  }
  let overwrite = opts.overwrite === true;
  if (dstLocs.length > 0 && !overwrite && opts.fastForward === true) {
    const ff = await fastForwardState(ctx, id, sv);
    if (ff.holds === "diverged") {
      throw new MultiAccountError("SESSION_DIVERGED", `${ff.path} is not a prefix of the source transcript`, ff.path);
    }
    overwrite = ff.holds === "prefix";
  }
  if (dstLocs.length > 0 && !overwrite) {
    throw new MultiAccountError("SESSION_EXISTS", `session ${id} exists in ${to}`);
  }
  // each is taken away or replaced: all of it or nothing
  for (const { rel } of dstLocs) await requireRemovable(ctx, at(ctx, dst, rel));

  const exists = async (p: string): Promise<boolean> => fs.lstat(p).then(() => true, () => false);
  const madeDirs: string[] = [];
  const mkdirs = async (p: string): Promise<void> => {
    if (await exists(p)) return;
    const parent = P.parent(p);
    if (parent !== null) await mkdirs(parent);
    await fs.mkdir(p, 0o700);
    madeDirs.push(p);
  };

  const copied: string[] = [];
  const skipped: string[] = [
    ...[...sv.src.blocked].filter(([, is]) => is).map(([rel]) => rel),
    ...sv.src.closed.map((slug) => `projects/${slug}`),
  ];
  const failed = (p: string, e: unknown): MultiAccountError =>
    new MultiAccountError("IO_ERROR", `cannot copy ${p}: ${e instanceof Error ? e.message : String(e)}`, p);

  // Copies one source entry (lstat decides) to `to`, recording the relative path `rel`. Returns whether anything
  // was created at `to`.
  const copyEntry = async (rel: string, sp: string, to: string): Promise<boolean> => {
    let st;
    try {
      st = await fs.lstat(sp);
    } catch (e) {
      throw failed(sp, e);
    }
    if (st.type === "dir") {
      try {
        await fs.mkdir(to, 0o700);
        for (const c of await fs.readdir(sp)) await copyEntry(`${rel}/${c}`, P.join(sp, c), P.join(to, c));
      } catch (e) {
        if (e instanceof MultiAccountError) throw e;
        throw failed(sp, e);
      }
      return true;
    }
    if (st.type !== "file") {
      skipped.push(rel);
      return false;
    }
    try {
      const data = await ctx.readBytes(sp, ["NOFOLLOW"]);
      const h = await fs.open(to, ["CREAT_EXCL_WRONLY"], st.mode);
      try {
        await h.write(data);
        await h.sync();
      } finally {
        await h.close();
      }
    } catch (e) {
      throw failed(sp, e);
    }
    copied.push(rel);
    return true;
  };

  // Build every location under a temporary sibling name first.
  const built: { rel: string; tmp: string; final: string }[] = [];
  const cleanup = async (): Promise<void> => {
    for (const b of built) await removeAll(ctx, b.tmp).catch(() => undefined);
    for (const d of madeDirs.reverse()) await fs.rmdir(d).catch(() => undefined);
  };
  try {
    for (const { rel, type } of srcLocs) {
      if (type !== "file" && type !== "dir") {
        skipped.push(rel);
        continue;
      }
      const final = at(ctx, dst, rel);
      const parent = P.parent(final);
      if (parent !== null) await mkdirs(parent);
      const tmp = `${final}.tmp.${ctx.tempId()}`;
      const item = { rel, tmp, final };
      built.push(item);
      if (!(await copyEntry(rel, at(ctx, src, rel), tmp))) built.pop();
    }
  } catch (e) {
    await cleanup();
    throw e;
  }

  // Swap in: the old destination is removed only now that every replacement is complete.
  try {
    for (const d of dstLocs) await removeAll(ctx, at(ctx, dst, d.rel));
    for (const b of built) {
      await ctx.lookAt(b.final); // what cannot be looked at is not written over
      await fs.rename(b.tmp, b.final);
    }
  } catch (e) {
    await cleanup();
    throw e;
  }
  return { copied: copied.sort(byteCompare), skipped: [...new Set(skipped)].sort(byteCompare) };
}
