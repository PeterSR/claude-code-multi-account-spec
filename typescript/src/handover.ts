import { removeAll } from "./atomic.js";
import { byteCompare } from "./bytes.js";
import { Ctx } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { fsCode, identityKey, isAbsent, isLink } from "./fs.js";
import type { FsHandle, FsStat } from "./fs.js";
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

const KIND_DIRS = ["file-history", "session-env", "tasks"];

const ioError = (what: string, path: string, e: unknown): MultiAccountError =>
  new MultiAccountError("IO_ERROR", `cannot ${what} ${path}: ${e instanceof Error ? e.message : String(e)}`, path);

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

/** The parents of the session locations of one config home. */
interface Layout {
  root: string;
  blocked: Map<string, boolean>;
  slugs: string[];
  /** What is in `projects`, by name. */
  entries: Map<string, FsStat>;
}

async function layoutOf(ctx: Ctx, root: string): Promise<Layout> {
  const l: Layout = { root, blocked: new Map(), slugs: [], entries: new Map() };
  const plain = async (rel: string): Promise<FsStat | null> => {
    const st = await ctx.lookAt(at(ctx, root, rel));
    if (st !== null) l.blocked.set(rel, st.type !== "dir");
    return st;
  };
  if ((await plain("projects"))?.type === "dir") {
    const dir = at(ctx, root, "projects");
    let names: string[] = [];
    try {
      names = await ctx.fs.readdir(dir);
    } catch (e) {
      if (!isAbsent(e)) throw ioError("list", dir, e);
    }
    for (const n of [...names].sort(byteCompare)) {
      const st = await plain(`projects/${n}`);
      if (st !== null) l.entries.set(n, st);
      if (st?.type === "dir") l.slugs.push(n);
    }
  }
  for (const d of KIND_DIRS) await plain(d);
  return l;
}

const parentsOf = (rel: string): string[] => {
  const parts = rel.split("/");
  return parts[0] === "projects" ? ["projects", `projects/${parts[1]}`] : [parts[0] as string];
};

/** Whether the config homes have one and the same file at `rel`, whichever links lead to it. */
async function sameFile(ctx: Ctx, a: string, b: string, rel: string): Promise<boolean> {
  const identity = (root: string): Promise<string | null> => ctx.fs.stat(at(ctx, root, rel)).then(identityKey, () => null);
  const x = await identity(a);
  return x !== null && x === (await identity(b));
}

const sharedFolder = (path: string, to: string, id: string): string =>
  `${path} is a link, and ${JSON.stringify(to)} already has session ${JSON.stringify(id)}: both accounts use the same folder, so there is nothing to move`;

/** What is at each path, without those that are gone. */
export async function looksAt(ctx: Ctx, paths: readonly string[]): Promise<FsStat[]> {
  const found = await Promise.all(paths.map((p) => ctx.fs.lstat(p).catch(() => null)));
  return found.filter((st) => st !== null);
}

/** The paths of the transcripts that a survey has found. */
export const transcriptPaths = (ctx: Ctx, s: HomeSurvey, id: string): string[] => transcripts(s, id).map((slug) => at(ctx, s.root, transcriptRel(slug, id)));

/**
 * Fails when the newest transcript of a session in the config home `src` is behind a link: none of `have`, the
 * transcripts that are not, is as new, and it is none of them. When there are none and it cannot be seen whether there
 * is one behind a link, that is IO_ERROR. `dst` can be null.
 */
export async function sourceBlocked(
  ctx: Ctx,
  id: string,
  from: string,
  src: string,
  have: readonly FsStat[],
  to = "",
  dst: string | null = null,
): Promise<void> {
  const projects = at(ctx, src, "projects");
  const top = await ctx.fs.lstat(projects).catch(() => null);
  if (top === null) return;
  let closed: MultiAccountError | null = null;
  const cannot = (e: unknown, path: string, link: string): void => {
    const code = fsCode(e);
    if (closed !== null || code === "ENOENT" || code === "ENOTDIR") return;
    const why = e instanceof Error ? e.message : String(e);
    closed = new MultiAccountError("IO_ERROR", `it cannot be seen whether session ${id} is behind the link ${link}: ${why}`, path);
  };
  let names: string[] = [];
  try {
    names = await ctx.fs.readdir(projects);
  } catch (e) {
    if (isLink(top.type)) cannot(e, projects, projects);
  }
  // the same file can be newer too, when somebody has written to it since `have` was looked at
  const ms = (st: FsStat): number => Math.floor(st.mtimeMs);
  for (const n of [...names].sort(byteCompare)) {
    let link = projects;
    if (!isLink(top.type)) {
      link = ctx.P.join(projects, n);
      const folder = await ctx.fs.lstat(link).catch(() => null);
      if (folder === null || !isLink(folder.type)) continue;
    }
    const rel = transcriptRel(n, id);
    let st: FsStat;
    try {
      st = await ctx.fs.lstat(at(ctx, src, rel));
    } catch (e) {
      cannot(e, at(ctx, src, rel), link);
      continue;
    }
    if (st.type !== "file" || have.some((h) => identityKey(h) === identityKey(st) || ms(h) >= ms(st))) continue;
    if (dst !== null && (await sameFile(ctx, src, dst, rel))) {
      throw new MultiAccountError("SOURCE_BLOCKED", sharedFolder(link, to, id), link);
    }
    const what = have.length > 0 ? `a newer copy of session ${id}` : `session ${id}`;
    const why = `${what} of ${JSON.stringify(from)} is behind the link ${link}, and this library does not move sessions through links`;
    throw new MultiAccountError("SOURCE_BLOCKED", why, link);
  }
  if (have.length === 0 && closed !== null) throw closed;
}

export const sessionNotFound = (id: string, from: string): MultiAccountError =>
  new MultiAccountError("SESSION_NOT_FOUND", `session ${id} not found in ${from}`);

/** A project folder in which only the destination has a transcript. A fast-forward would delete it uncompared. */
export const unpaired = (id: string, sv: HandoverSurvey): string | undefined => {
  const ours = transcripts(sv.src, id);
  return transcripts(sv.dst, id).find((slug) => !ours.includes(slug));
};

/** Fails when a destination parent that would receive a location is a link or a file. */
export async function targetBlocked(ctx: Ctx, id: string, to: string, sv: HandoverSurvey): Promise<void> {
  const [src, dst] = [sv.src.root, sv.dst.root];
  for (const { rel } of sv.src.locs) {
    for (const p of parentsOf(rel)) {
      if (sv.dst.blocked.get(p) !== true) continue;
      const path = at(ctx, dst, p);
      for (const slug of transcripts(sv.src, id)) {
        if (await sameFile(ctx, src, dst, transcriptRel(slug, id))) {
          throw new MultiAccountError("DESTINATION_BLOCKED", sharedFolder(path, to, id), path);
        }
      }
      throw blockedParent(path);
    }
  }
}

const blockedParent = (path: string): MultiAccountError =>
  new MultiAccountError("DESTINATION_BLOCKED", `destination parent is not a plain directory: ${path}`, path);

/** Fails when a location in the destination cannot be taken away or replaced as a whole. */
export async function canReplace(ctx: Ctx, dst: HomeSurvey): Promise<void> {
  for (const { rel } of dst.locs) await requireRemovable(ctx, at(ctx, dst.root, rel));
}

/**
 * Finds the locations of a session in one config home, by `lstat`. Nothing behind a parent that is a link or not a
 * directory is one. What cannot be looked at is IO_ERROR, except for a project folder, which then is in `closed`.
 */
async function surveyOf(ctx: Ctx, l: Layout, id: string): Promise<HomeSurvey> {
  const s: HomeSurvey = { root: l.root, blocked: l.blocked, slugs: [...l.slugs].sort(byteCompare), locs: [], closed: [] };
  const look = async (rel: string): Promise<{ rel: string; type: string } | null> => {
    const st = await ctx.lookAt(at(ctx, l.root, rel));
    return st === null ? null : { rel, type: st.type };
  };
  for (const slug of s.slugs) {
    let found: ({ rel: string; type: string } | null)[];
    try {
      found = [await look(transcriptRel(slug, id)), await look(`projects/${slug}/${id}`)];
    } catch (e) {
      if (!(e instanceof MultiAccountError) || e.code !== "IO_ERROR") throw e;
      s.closed.push(slug);
      continue;
    }
    for (const x of found) if (x !== null) s.locs.push(x);
  }
  for (const d of KIND_DIRS) {
    if (s.blocked.get(d) === true) continue;
    const x = await look(`${d}/${id}`);
    if (x !== null) s.locs.push(x);
  }
  return s;
}

/**
 * Gives the project folders of a destination the names that the source has for them: where the file system ignores
 * case `-Dev` and `-dev` are one folder, and what is replaced under one name must not be taken away under the other.
 * Only the folders of the source that matter are looked for, those with a location and then the closed ones.
 * Returns, for each of them that is there, the name it goes by in `l`.
 */
async function spellAs(ctx: Ctx, l: Layout, src: HomeSurvey): Promise<Map<string, string>> {
  const names = new Map<string, string>();
  if (l.blocked.get("projects") !== false) return names; // not there, or not a directory
  const taken = new Map<string, string>(); // the listed names that have got another one
  for (const slug of [...src.slugs.filter((x) => under(src, x)), ...src.closed]) {
    if (l.entries.has(slug)) {
      names.set(slug, taken.get(slug) ?? slug);
      continue;
    }
    const st = await ctx.lookAt(at(ctx, l.root, `projects/${slug}`));
    if (st === null) continue;
    let name = slug;
    const ident = identityKey(st);
    for (const [n, e] of l.entries) {
      if (identityKey(e) !== ident) continue;
      const other = taken.get(n);
      if (other !== undefined) name = other;
      else if (names.get(n) === n) name = n; // an earlier one has this very name
      else {
        taken.set(n, slug);
        l.slugs = l.slugs.filter((x) => x !== n);
        continue;
      }
      break;
    }
    names.set(slug, name);
    if (name === slug) {
      l.blocked.set(`projects/${slug}`, st.type !== "dir");
      if (st.type === "dir") l.slugs.push(slug);
    }
  }
  return names;
}

/** Two project folders of the source are one in the destination, which cannot hold both. */
const oneFolder = (path: string, other: string): MultiAccountError =>
  new MultiAccountError("DESTINATION_BLOCKED", `${path} is the same folder as "${other}" there, and the source has the session in both: one of the two in the source has to be renamed or removed first`, path);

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
  const src = await surveyOf(ctx, await layoutOf(ctx, fromHome), id);
  const first = src.closed[0];
  if (first !== undefined && transcripts(src, id).length === 0) throw unknown(src, first); // it may be there
  const layout = await layoutOf(ctx, toHome);
  const names = await spellAs(ctx, layout, src);
  const dst = await surveyOf(ctx, layout, id);
  for (const slug of src.closed) {
    const n = names.get(slug);
    if (n !== undefined && under(dst, n)) throw unknown(src, slug); // it would be taken away uncompared
  }
  for (const slug of dst.closed) if (under(src, slug)) throw unknown(dst, slug); // it would be written there
  for (const slug of src.slugs) {
    const n = names.get(slug);
    if (n !== undefined && n !== slug && under(src, slug)) throw oneFolder(at(ctx, toHome, `projects/${slug}`), n);
  }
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

/** Gives the next bytes of a content, at most `max` of them, and none at its end. */
export type Reader = (max: number) => Promise<Uint8Array>;

/** Whether one content begins the other. Both are read in pieces, since transcripts can be large. */
export async function isPrefix(old: Reader, longer: Reader): Promise<boolean> {
  for (;;) {
    let left = await old(65536);
    if (left.length === 0) return true;
    while (left.length > 0) {
      const piece = await longer(left.length);
      if (piece.length === 0 || Buffer.compare(piece, left.subarray(0, piece.length)) !== 0) return false;
      left = left.subarray(piece.length);
    }
  }
}

/** `isPrefix` of two files. A failure is IO_ERROR naming the file. */
async function isPrefixFile(ctx: Ctx, old: string, longer: string): Promise<boolean> {
  const open = async (p: string): Promise<{ read: Reader; close: () => Promise<void> }> => {
    let h: FsHandle;
    try {
      h = await ctx.fs.open(p, ["RDONLY", "NONBLOCK", "NOFOLLOW"]);
    } catch (e) {
      throw ioError("open", p, e);
    }
    return {
      read: (max) =>
        h.read(max).catch((e: unknown) => {
          throw ioError("read", p, e);
        }),
      close: () => h.close(),
    };
  };
  const b = await open(longer);
  try {
    const a = await open(old);
    try {
      return await isPrefix(a.read, b.read);
    } finally {
      await a.close();
    }
  } finally {
    await b.close();
  }
}

export type TargetHolds = "none" | "prefix" | "diverged" | "other";

/**
 * What a fast-forward would do (B4, B8): `none` when the destination holds no location, `diverged` (with the
 * first such destination transcript) when a destination transcript is not a byte prefix of its source
 * counterpart, `prefix` when every pair is, `other` when locations exist but no source slug has a transcript in both.
 */
export async function fastForwardState(ctx: Ctx, id: string, sv: HandoverSurvey): Promise<{ holds: TargetHolds; path: string | null }> {
  if (sv.dst.locs.length === 0) return { holds: "none", path: null };
  if (unpaired(id, sv) !== undefined) return { holds: "other", path: null };
  let pairs = 0;
  for (const slug of transcripts(sv.src, id)) {
    const rel = transcriptRel(slug, id);
    if (!has(sv.dst, rel, "file")) continue;
    pairs++;
    const [sp, dp] = [at(ctx, sv.src.root, rel), at(ctx, sv.dst.root, rel)];
    if (!(await isPrefixFile(ctx, dp, sp))) return { holds: "diverged", path: dp };
  }
  return { holds: pairs > 0 ? "prefix" : "other", path: null };
}

const isTranscript = (rel: string): boolean => rel.startsWith("projects/") && rel.endsWith(".jsonl");

/**
 * The swap (B4): the old locations step aside as `<location>.old.<suffix>`, the copies are renamed in and the old
 * ones are removed. A failure leaves the destination as it was. Transcripts step aside last and come in first, so
 * that whenever this process stops, the destination has a transcript that a fast-forward can go on from, or nothing
 * of the session. Nothing is renamed over, neither on the way in nor on the way back. With `compare`, the old
 * transcripts that have stepped aside must still be prefixes of their copies. Returns the old transcripts that stay
 * because somebody has added to them meanwhile.
 */
async function swap(
  ctx: Ctx,
  dst: string,
  old: readonly { rel: string; type: string }[],
  built: readonly { rel: string; tmp: string; final: string }[],
  cleanup: () => Promise<void>,
  compare: boolean,
): Promise<string[]> {
  const { fs } = ctx;
  const steps: { from: string; to: string; aside: boolean }[] = [];
  const undo = async (cause: MultiAccountError): Promise<MultiAccountError> => {
    const kept: string[] = [];
    for (const s of [...steps].reverse()) {
      try {
        // never over something: what is there by now was made by somebody else
        if ((await ctx.lookAt(s.from)) !== null) throw new Error("something is there");
        await fs.rename(s.to, s.from);
      } catch {
        if (s.aside) kept.push(s.to);
      }
    }
    await cleanup();
    const [first] = kept;
    if (first === undefined) return cause;
    return new MultiAccountError("IO_ERROR", `the old copy could not be put back and is in ${kept.join(", ")}: ${cause.message}`, first);
  };
  const last = (a: boolean, b: boolean): number => Number(a) - Number(b);
  for (const { rel } of [...old].sort((a, b) => last(isTranscript(a.rel), isTranscript(b.rel)))) {
    const p = at(ctx, dst, rel);
    const aside = `${p}.old.${ctx.tempId()}`;
    try {
      await fs.rename(p, aside); // a link itself, never what it leads to
    } catch (e) {
      throw await undo(ioError("rename", p, e));
    }
    steps.push({ from: p, to: aside, aside: true });
  }
  // what was added to an old transcript since it was compared is not to be lost
  const paired = new Set<string>(); // where the old transcripts are that have a copy
  for (const s of compare ? steps : []) {
    const b = built.find((x) => x.final === s.from);
    if (b === undefined || !isTranscript(b.rel) || !old.some((l) => l.rel === b.rel && l.type === "file")) continue;
    paired.add(s.to);
    let prefix: boolean;
    try {
      prefix = await isPrefixFile(ctx, s.to, b.tmp);
    } catch (e) {
      throw await undo(ioError("compare", s.from, e));
    }
    if (!prefix) {
      throw await undo(new MultiAccountError("SESSION_DIVERGED", `${s.from} is not a prefix of the source transcript`, s.from));
    }
  }
  for (const b of [...built].sort((a, b) => last(!isTranscript(a.rel), !isTranscript(b.rel)))) {
    try {
      if ((await ctx.lookAt(b.final)) !== null) {
        throw new MultiAccountError("SESSION_EXISTS", `${b.final} was made while the session was copied`);
      }
      await fs.rename(b.tmp, b.final);
    } catch (e) {
      throw await undo(e instanceof MultiAccountError ? e : ioError("rename", b.final, e));
    }
    steps.push({ from: b.tmp, to: b.final, aside: false });
  }
  const kept: string[] = [];
  for (const s of steps) {
    if (!s.aside) continue;
    // somebody who has it open can still have added to it
    if (paired.has(s.to) && !(await isPrefixFile(ctx, s.to, s.from).catch(() => false))) kept.push(s.to);
    // it is out of the way, so what cannot be removed does no harm
    else await removeAll(ctx, s.to).catch(() => undefined);
  }
  return kept.sort(byteCompare);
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
  await sourceBlocked(ctx, id, from, src, await looksAt(ctx, transcriptPaths(ctx, sv.src, id)), to, dst);
  if (!srcLocs.some((l) => l.type === "file" || l.type === "dir")) throw sessionNotFound(id, from);
  await notInUse(ctx, src, opts.force === true, [], id);
  if (opts.fastForward === true && opts.overwrite !== true) {
    // the target's copy is about to be replaced: refuse while it is in use, and refuse a transcript under a slug
    // where the source has none (it would be deleted without being compared)
    await notInUse(ctx, dst, opts.force === true, [], id);
    const slug = unpaired(id, sv);
    if (slug !== undefined) {
      throw new MultiAccountError("SESSION_EXISTS", `${to} holds ${transcriptRel(slug, id)} and ${from} has no such transcript`);
    }
  }
  await targetBlocked(ctx, id, to, sv);
  let overwrite = opts.overwrite === true;
  if (dstLocs.length > 0 && !overwrite && opts.fastForward === true) {
    const ff = await fastForwardState(ctx, id, sv);
    if (ff.holds === "diverged") {
      throw new MultiAccountError("SESSION_DIVERGED", `${ff.path} is not a prefix of the source transcript`, ff.path);
    }
    overwrite = ff.holds === "prefix";
  }
  if (dstLocs.length > 0 && !overwrite) {
    throw new MultiAccountError(
      "SESSION_EXISTS",
      `session ${id} already exists in ${to}: fastForward goes on when the source continues it, also after an interrupted handover, and overwrite replaces it`,
    );
  }
  await canReplace(ctx, sv.dst);

  const exists = async (p: string): Promise<boolean> => fs.lstat(p).then(() => true, () => false);
  const madeDirs: string[] = [];
  const mkdirs = async (p: string): Promise<void> => {
    if (await exists(p)) return;
    const parent = P.parent(p);
    if (parent !== null) await mkdirs(parent);
    try {
      await fs.mkdir(p, 0o700);
    } catch (e) {
      if (fsCode(e) === "EEXIST") return; // what it is, is looked at next
      throw e;
    }
    madeDirs.push(p);
  };

  const copied: string[] = [];
  const skipped: string[] = [
    ...[...sv.src.blocked].filter(([, is]) => is).map(([rel]) => rel),
    ...sv.src.closed.map((slug) => `projects/${slug}`),
  ];
  // Copies one source entry (lstat decides) to `to`, recording the relative path `rel`.
  const copyEntry = async (rel: string, sp: string, to: string): Promise<void> => {
    const on = async <T>(what: string, path: string, run: () => Promise<T>): Promise<T> => {
      try {
        return await run();
      } catch (e) {
        if (e instanceof MultiAccountError) throw e;
        throw ioError(what, path, e);
      }
    };
    const st = await on("look at", sp, () => fs.lstat(sp));
    if (st.type === "dir") {
      await on("make", to, () => fs.mkdir(to, 0o700));
      for (const c of await on("list", sp, () => fs.readdir(sp))) await copyEntry(`${rel}/${c}`, P.join(sp, c), P.join(to, c));
      return;
    }
    if (st.type !== "file") {
      skipped.push(rel);
      return;
    }
    const data = await on("read", sp, () => ctx.readBytes(sp, ["NOFOLLOW"]));
    await on("write", to, async () => {
      const h = await fs.open(to, ["CREAT_EXCL_WRONLY"], st.mode);
      try {
        await h.write(data);
        await h.sync();
      } finally {
        await h.close();
      }
    });
    copied.push(rel);
  };

  // Build every location under a temporary sibling name first.
  const built: { rel: string; tmp: string; final: string }[] = [];
  const cleanup = async (): Promise<void> => {
    for (const b of built) await removeAll(ctx, b.tmp).catch(() => undefined);
    for (const d of [...madeDirs].reverse()) await fs.rmdir(d).catch(() => undefined);
  };
  const folders = new Map<string, string>(); // the identity of each project folder that is written to
  try {
    for (const { rel, type } of srcLocs) {
      if (type !== "file" && type !== "dir") {
        skipped.push(rel);
        continue;
      }
      const final = at(ctx, dst, rel);
      const tmp = `${final}.tmp.${ctx.tempId()}`;
      for (const parentRel of parentsOf(rel)) {
        const parent = at(ctx, dst, parentRel);
        try {
          await mkdirs(parent);
          const st = await fs.lstat(parent); // it can be another one than was looked at before
          if (st.type !== "dir") throw blockedParent(parent);
          // two that were not there before can turn out to be one, now that the first is made
          const [top, slug] = parentRel.split("/");
          if (top === "projects" && slug !== undefined) {
            const ident = identityKey(st);
            for (const [other, o] of folders) if (other !== slug && o === ident) throw oneFolder(parent, other);
            folders.set(slug, ident);
          }
        } catch (e) {
          if (e instanceof MultiAccountError) throw e;
          throw ioError("make", parent, e);
        }
      }
      built.push({ rel, tmp, final });
      await copyEntry(rel, at(ctx, src, rel), tmp);
    }
  } catch (e) {
    await cleanup();
    throw e;
  }

  const kept = await swap(ctx, dst, dstLocs, built, cleanup, opts.fastForward === true && opts.overwrite !== true);
  return { copied: copied.sort(byteCompare), skipped: [...new Set(skipped)].sort(byteCompare), ...(kept.length > 0 ? { kept } : {}) };
}
