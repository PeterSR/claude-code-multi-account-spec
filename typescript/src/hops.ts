import type { FsStat } from "./fs.js";
import { mkdirState } from "./atomic.js";
import { byteCompare, decodeUtf8, encodeUtf8 } from "./bytes.js";
import { Ctx, isObject, MAX_JSON_BYTES, validHomeId } from "./ctx.js";
import { Describer, staysHere } from "./detect.js";
import type { Entry } from "./ctx.js";
import { guarded, MultiAccountError } from "./errors.js";
import { fsCode } from "./fs.js";
import { canReplace, fastForwardState, handoverSession, looksAt, sessionNotFound, sourceBlocked, surveyHandover, targetBlocked, transcriptPaths, unpaired } from "./handover.js";
import type { TargetHolds } from "./handover.js";
import { statusFor } from "./sessions.js";
import { identityFor } from "./identity.js";
import { locateIn } from "./locate.js";
import type { LocatedSession, ScannedLocation } from "./locate.js";
import { crossing, loginsDiffer, mayBeElsewhere, resumeArgs } from "./organizations.js";
import type { Organizations } from "./organizations.js";
import { osDirs } from "./osdirs.js";
import { parseSessionRef, SESSION_ID } from "./sessionref.js";
import type { SessionRef } from "./sessionref.js";
import type { Identity, Inputs } from "./types.js";

/** Where and how to resume a session: run `claude` with `args` in `cwd` (null when unknown). */
export interface Resume {
  cwd: string | null;
  args: string[];
}

/** Result of {@link planMove} (B8). `loginsDiffer` and `crossesOrg` are `true`, `false` or `"unknown"`. */
export interface MovePlan {
  sourceStatus: "live" | "unknown" | "dead" | "none";
  targetStatus: "live" | "unknown" | "dead" | "none";
  targetHolds: TargetHolds;
  loginsDiffer: boolean | "unknown";
  crossesOrg: Organizations["crosses"];
  /** `reason`, `from` and `to` are those of {@link Organizations}, to ask the user with. */
  reason: Organizations["reason"];
  from: Organizations["from"];
  to: Organizations["to"];
  resume: Resume;
}

/** One side of a hop record; a uuid is null when unknown. */
export interface HopEnd {
  account: string;
  sessionId: string;
  accountUuid: string | null;
  organizationUuid: string | null;
  /** The id of a managed home, left out for another. */
  home?: string;
}

/** A hop record as written (B8). In `to` the ids are also null when something may replace that login. The property order is the key order of the file. */
export interface HopRecord {
  version: 1;
  via: "switch";
  at: string;
  from: HopEnd;
  to: HopEnd;
}

/** Result of {@link moveSession}. `hop` is the record as written. */
export interface MoveResult {
  hop: HopRecord;
  copied: string[];
  skipped: string[];
  /** That of `HandoverResult`: old transcripts in the target to tell the user about. */
  kept?: string[];
  resume: Resume;
}

/** Options of {@link moveSession}. `force` overrides sessions of unknown state, never live ones. */
export interface MoveOptions {
  force?: boolean;
}

/** A hop record as read from a file: every key it had, plus `file`. */
export type StoredHop = Record<string, unknown> & { file: string };

/** One step of a session's ancestry (B8). `via` is how it continued from the previous entry (null for the first). */
export interface Ancestor {
  account: string;
  sessionId: string;
  via: string | null;
  found: boolean;
}

const HOP_FILE = /^[0-9]{8}T[0-9]{6}Z-[1-9][0-9]*\.json$/;
const MAX_STEPS = 1000;

async function representative(ctx: Ctx, name: string): Promise<string> {
  const e = await ctx.entry(name);
  return e?.rep?.name ?? name;
}

/**
 * Turns the account of a session reference into a name. An account that is signed in at several homes means the one
 * that holds the session. With `move` it must not have a newer one behind a link in another home.
 */
async function homeOfSession(ctx: Ctx, r: SessionRef, move: boolean): Promise<SessionRef> {
  let homes = await ctx.lookup(r.account);
  if (homes.length > 1) {
    const holding: Entry[] = [];
    const have: string[] = [];
    for (const e of homes) {
      const found = await locateIn(ctx, r.sessionId, e.name);
      if (found.length > 0) holding.push(e);
      have.push(...found.map((l) => l.loc.transcriptPath));
    }
    if (holding.length > 1) {
      throw new MultiAccountError("REFERENCE_AMBIGUOUS", `session ${r.sessionId} is in several homes of ${r.account}: ${holding.map((e) => e.name).join(", ")}`);
    }
    if (move) await anyBlocked(ctx, r.sessionId, homes, await looksAt(ctx, have));
    if (holding.length === 0) throw sessionNotFound(r.sessionId, r.account);
    homes = holding;
  }
  return { account: (homes[0] as Entry).name, sessionId: r.sessionId };
}

/** `sourceBlocked` for several homes: a session behind a link comes before a home where that cannot be seen. */
async function anyBlocked(ctx: Ctx, id: string, homes: readonly Entry[], have: readonly FsStat[]): Promise<void> {
  let closed: { error: unknown } | null = null;
  for (const e of homes) {
    try {
      await sourceBlocked(ctx, id, e.name, e.dir, have);
    } catch (error) {
      if (error instanceof MultiAccountError && error.code === "SOURCE_BLOCKED") throw error;
      closed ??= { error };
    }
  }
  if (closed !== null) throw closed.error;
}

/** The name records of a managed home are compared by: its first one, since any of them may have been written. */
async function recordName(ctx: Ctx, name: string): Promise<string> {
  // what a name that follows ~/.claude meant when it was written is not known
  if (await ctx.follower(name)) return name;
  const e = await ctx.entry(name);
  return e && e.home !== null && e.name !== "default" ? representative(ctx, name) : name;
}

/** `homeOfSession` for reading records, whose accounts may be gone: then it is the reference as given. */
async function recordRef(ctx: Ctx, r: SessionRef): Promise<SessionRef> {
  try {
    return { account: await recordName(ctx, (await homeOfSession(ctx, r, false)).account), sessionId: r.sessionId };
  } catch (e) {
    if (e instanceof MultiAccountError && e.code !== "REFERENCE_AMBIGUOUS" && e.code !== "IO_ERROR") return r;
    throw e;
  }
}

interface Planned {
  plan: MovePlan;
  account: string;
  sessionId: string;
  source: ScannedLocation;
  toRep: string;
  ident: Identity | null;
}

async function checkMove(ctx: Ctx, inputs: Inputs, ref: string, to: string): Promise<Planned> {
  const { account, sessionId } = await homeOfSession(ctx, parseSessionRef(ref), true);
  const target = await ctx.gate(to);
  to = target.name;
  if (await ctx.sameAccount(account, to)) throw new MultiAccountError("SAME_ACCOUNT", `${account} and ${to} are the same account`);
  await staysHere(ctx, await new Describer(ctx, false).detected(target)); // `claude --resume` would not find it
  const sv = await surveyHandover(ctx, sessionId, account, to); // IO_ERROR as in a handover, before "not found"
  await sourceBlocked(ctx, sessionId, account, sv.src.root, await looksAt(ctx, transcriptPaths(ctx, sv.src, sessionId)), to, sv.dst.root);
  const entries = await locateIn(ctx, sessionId, await representative(ctx, account));
  const first = entries[0];
  if (first === undefined) throw sessionNotFound(sessionId, account);
  const source = first.loc;
  if (unpaired(sessionId, sv) === undefined) await targetBlocked(ctx, sessionId, to, sv); // else that comes first, in `targetHolds`
  const { holds } = await fastForwardState(ctx, sessionId, sv);
  if (holds === "prefix") await canReplace(ctx, sv.dst);
  const sourceStatus = await statusFor(ctx, await ctx.configHome(account), sessionId);
  const targetStatus = await statusFor(ctx, await ctx.configHome(to), sessionId);
  const globalConfig = await ctx.globalConfigPath(to);
  const ident = await identityFor(inputs, { globalConfig });
  const differ = loginsDiffer(source.owner, ident);
  const content = { ...source, orgUnknown: first.orgUnknown };
  const toDir = await ctx.configHome(to);
  const { crosses: crossesOrg, reason, from, to: toOrg } = (await crossing(ctx, content, source.configDir, globalConfig, toDir)).found;
  // nobody knows where the content goes when something may replace the login, so the hop record names none
  const recorded = (await mayBeElsewhere(ctx, toDir)) ? null : ident;
  const resume = resumeArgs(sessionId, source.cwd, differ !== false);
  return {
    plan: { sourceStatus, targetStatus, targetHolds: holds, loginsDiffer: differ, crossesOrg, reason, from, to: toOrg, resume },
    account,
    sessionId,
    source,
    toRep: await representative(ctx, to),
    ident: recorded,
  };
}

/**
 * `planMove(ref, to)`: describes a hop of `ref` (`<account>:<session-id>`) to the account `to` without changing
 * anything (B8). Errors in order: `INVALID_SESSION_REF`, the account gate for the ref's account then `to`,
 * `SAME_ACCOUNT`, `CONFIG_DIR_REDIRECTED` when the settings of `to` send its sessions elsewhere, then every error that `moveSession` would give before it writes. Only what the plan can say itself is
 * no error: `SESSION_LIVE` is in `sourceStatus` and `targetStatus`, `SESSION_DIVERGED` and `SESSION_EXISTS` in
 * `targetHolds`.
 */
export function planMove(inputs: Inputs, ref: string, to: string): Promise<MovePlan> {
  return guarded(async () => (await checkMove(new Ctx(inputs), inputs, ref, to)).plan);
}

async function writeHop(ctx: Ctx, inputs: Inputs, hop: HopRecord): Promise<void> {
  const { P, fs } = ctx;
  const state = osDirs(inputs).state;
  const hops = P.join(state, "hops");
  await mkdirState(ctx, hops, state, hops);
  const data = encodeUtf8(`${JSON.stringify(hop)}\n`);
  const stamp = hop.at.replace(/[-:]/g, "");
  for (let n = 1; ; n++) {
    let h;
    try {
      h = await fs.open(P.join(hops, `${stamp}-${n}.json`), ["CREAT_EXCL_WRONLY"], 0o600);
    } catch (e) {
      if (fsCode(e) === "EEXIST") continue;
      throw e;
    }
    try {
      await h.write(data);
      await h.sync();
    } finally {
      await h.close();
    }
    return;
  }
}

/**
 * `moveSession(ref, to, {force})`: hops `ref` to the account `to` (B8): the checks of {@link planMove}, then
 * `handoverSession` with `fastForward` and `force` (so `SESSION_LIVE` and `SESSION_DIVERGED` apply), then a hop
 * record in `<state>/hops/`. `hop` in the result is the record as written.
 */
export function moveSession(inputs: Inputs, ref: string, to: string, opts: MoveOptions = {}): Promise<MoveResult> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const p = await checkMove(ctx, inputs, ref, to);
    const at = ctx.requireClock().now().toISOString().slice(0, 19) + "Z";
    const moved = await handoverSession(inputs, p.sessionId, p.account, p.toRep, { fastForward: true, force: opts.force === true });
    const owner = p.source.owner;
    const hop: HopRecord = {
      version: 1,
      via: "switch",
      at,
      from: {
        account: p.source.account,
        sessionId: p.sessionId,
        accountUuid: owner?.accountUuid ?? null,
        organizationUuid: owner?.organizationUuid ?? null,
        ...homeKey(p.source.home),
      },
      to: {
        account: p.toRep,
        sessionId: p.sessionId,
        accountUuid: p.ident?.accountUuid ?? null,
        organizationUuid: p.ident?.organizationUuid ?? null,
        ...homeKey((await ctx.entry(p.toRep))?.home ?? null),
      },
    };
    await writeHop(ctx, inputs, hop);
    const { copied, skipped, kept } = moved;
    return { hop, copied, skipped, ...(kept ? { kept } : {}), resume: p.plan.resume };
  });
}

/** The `home` key of a hop end: only for a managed home, and last. */
const homeKey = (home: string | null): { home?: string } => (home === null ? {} : { home });

const isEnd = (x: unknown): boolean => isObject(x) && typeof x["account"] === "string" && typeof x["sessionId"] === "string";

/** Every valid hop record with `file` added, sorted by file name bytewise. */
export async function allHops(ctx: Ctx, inputs: Inputs): Promise<StoredHop[]> {
  const dir = ctx.P.join(osDirs(inputs).state, "hops");
  let names: string[];
  try {
    names = await ctx.fs.readdir(dir);
  } catch (e) {
    const code = fsCode(e);
    if (code === "ENOENT" || code === "ENOTDIR") return [];
    throw e;
  }
  const out: StoredHop[] = [];
  for (const name of names.filter((n) => HOP_FILE.test(n)).sort(byteCompare)) {
    let data: Uint8Array;
    try {
      data = await ctx.readBytes(ctx.P.join(dir, name), [], MAX_JSON_BYTES + 1);
    } catch (e) {
      if (fsCode(e) === "ENOENT") continue;
      throw e;
    }
    if (data.length > MAX_JSON_BYTES) continue;
    let rec: unknown;
    try {
      rec = JSON.parse(decodeUtf8(data));
    } catch {
      continue;
    }
    if (!isObject(rec) || rec["version"] !== 1 || !isEnd(rec["from"]) || !isEnd(rec["to"])) continue;
    out.push({ ...rec, file: name });
  }
  return out;
}

/**
 * One side of a record. A recorded home finds the account under its present name, so that a rename loses nothing;
 * without one it goes by its name, and for a managed home every present alias matches.
 */
async function end(ctx: Ctx, h: StoredHop, side: "from" | "to"): Promise<{ account: string; sessionId: string }> {
  const e = h[side] as { account: string; sessionId: string; home?: unknown };
  const { sessionId } = e;
  if (typeof e.home === "string" && validHomeId(e.home)) return { account: await ctx.firstName(e.home), sessionId };
  return { account: await recordName(ctx, e.account), sessionId };
}

/**
 * `hopsOf(ref)`: the hop records that start or end at `ref`, sorted by file name, each with `file` added (B8).
 * A record is returned as written, with its unknown keys. Files that are not valid records are skipped.
 */
export function hopsOf(inputs: Inputs, ref: string): Promise<StoredHop[]> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const r = await recordRef(ctx, parseSessionRef(ref));
    const matches = (e: { account: string; sessionId: string }): boolean => e.account === r.account && e.sessionId === r.sessionId;
    const out: StoredHop[] = [];
    for (const h of await allHops(ctx, inputs)) {
      if (matches(await end(ctx, h, "from")) || matches(await end(ctx, h, "to"))) out.push(h);
    }
    return out;
  });
}

/**
 * `ancestors(ref)`: walks back from a session, oldest first (B8). The parent of a session is the `from` of the last
 * hop record (by file name) that ends at it and sorts before the hop the walk arrived through, with `via: "switch"`; else the first other session id in the first
 * `derived-from` line of its account's newest transcript, with that entry's `via`. The walk stops at a session
 * without a parent, at a parent already visited, after 1000 steps, or at a parent whose transcript is not found.
 * The last entry is `ref`.
 */
export function ancestors(inputs: Inputs, ref: string): Promise<Ancestor[]> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const r = await recordRef(ctx, parseSessionRef(ref));
    const id = (a: string, s: string): string => JSON.stringify([a, s]);
    // per session, the from of every hop that ends at it with the hop's file name, in file name order
    const hopsInto = new Map<string, { file: string; from: { account: string; sessionId: string } }[]>();
    for (const h of await allHops(ctx, inputs)) {
      const t = await end(ctx, h, "to");
      const k = id(t.account, t.sessionId);
      const list = hopsInto.get(k) ?? [];
      list.push({ file: h.file, from: await end(ctx, h, "from") });
      hopsInto.set(k, list);
    }
    const cache = new Map<string, LocatedSession[]>();
    const lookup = async (account: string, sessionId: string): Promise<LocatedSession[]> => {
      const k = id(account, sessionId);
      let v = cache.get(k);
      if (v === undefined) {
        v = SESSION_ID.test(sessionId) ? await locateIn(ctx, sessionId, account) : [];
        cache.set(k, v);
      }
      return v;
    };
    const derivedParent = async (account: string, sessionId: string): Promise<{ sessionId: string; via: string | null } | null> => {
      for (const item of (await lookup(account, sessionId))[0]?.derived ?? []) {
        if (!isObject(item)) continue;
        const sid = item["id"];
        if (typeof sid !== "string" || sid === sessionId || !SESSION_ID.test(sid)) continue;
        return { sessionId: sid, via: typeof item["via"] === "string" ? item["via"] : null };
      }
      return null;
    };
    // a step is bounded by the hop it arrived through ("" for the start and for derived-from steps)
    let cur = { account: r.account, sessionId: r.sessionId };
    let bound = "";
    const chain = [cur];
    const vias: (string | null)[] = [null];
    const seen = new Set([JSON.stringify([cur.account, cur.sessionId, bound])]);
    for (let step = 0; step < MAX_STEPS; step++) {
      let parent: { account: string; sessionId: string };
      let via: string | null;
      let pbound = "";
      const list = hopsInto.get(id(cur.account, cur.sessionId)) ?? [];
      let hop: (typeof list)[number] | undefined;
      for (let i = list.length - 1; i >= 0; i--) {
        const cand = list[i] as (typeof list)[number];
        if (bound === "" || cand.file < bound) {
          hop = cand;
          break;
        }
      }
      if (hop !== undefined) {
        parent = hop.from;
        via = "switch";
        pbound = hop.file;
      } else {
        const d = await derivedParent(cur.account, cur.sessionId);
        if (d === null) break;
        parent = { account: cur.account, sessionId: d.sessionId };
        via = d.via;
      }
      const key = JSON.stringify([parent.account, parent.sessionId, pbound]);
      if (seen.has(key)) break;
      seen.add(key);
      vias[vias.length - 1] = via;
      chain.push(parent);
      vias.push(null);
      cur = parent;
      bound = pbound;
      if ((await lookup(cur.account, cur.sessionId)).length === 0) break;
    }
    const out: Ancestor[] = [];
    for (let i = chain.length - 1; i >= 0; i--) {
      const c = chain[i] as { account: string; sessionId: string };
      const found = i === chain.length - 1 ? (await lookup(c.account, c.sessionId)).length > 0 : true;
      out.push({ account: c.account, sessionId: c.sessionId, via: vias[i] ?? null, found });
    }
    return out;
  });
}
