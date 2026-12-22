import { locked, mkdirState, writeFileAtomic } from "./atomic.js";
import type { Planned } from "./atomic.js";
import { decodeUtf8 } from "./bytes.js";
import { Ctx, isObject, jsonDepth, MAX_DEPTH, parseRfc3339 } from "./ctx.js";
import { asJson, hasNonFinite } from "./json-values.js";
import type { Entry } from "./ctx.js";
import { settingsReplaceLogin } from "./env.js";
import { guarded, MultiAccountError } from "./errors.js";
import { fsCode } from "./fs.js";
import { loginKey, loginOf, sameLogin } from "./login.js";
import { osDirs } from "./osdirs.js";
import { mustPlace } from "./place.js";
import type { AccountArg, AccountPlace, Inputs, Login } from "./types.js";

/** One availability limit (B5). `model` is null (or absent) for a window covering all models. */
export interface LimitEntry {
  window: string;
  model?: string | null;
  until: string;
  reason?: string;
  updatedBy?: string;
  updatedAt?: string;
}

/** The entry passed to `markLimited`; `updatedAt` is stamped from the clock. */
export type LimitInput = Omit<LimitEntry, "updatedAt">;

/** Result of the B5 writes: the limits as written. Entries written by other tools are carried verbatim. */
export interface LimitsResult {
  limits: unknown[];
}

type StateDoc = Record<string, unknown> & { limits: unknown[] };

/** Where an account's limits are kept (B5). */
interface LimitsFile {
  path: string;
  login: Login | null;
  /** The global config that is there but cannot be understood, so who is signed in is not known. */
  unclear?: string;
}

const limitsDir = (ctx: Ctx): string => ctx.P.join(osDirs(ctx.inputs).state, "limits");

/** A file of the login, so that limits follow it and not the directory, or one in the account when it has none. */
async function limitsFile(ctx: Ctx, name: string): Promise<LimitsFile> {
  return limitsFileAt(ctx, await ctx.configHome(name), await ctx.globalConfigPath(name));
}

/** The limits file of a reference, which every home of an account shares, or that of the account given. */
async function fileFor(ctx: Ctx, ref: AccountArg): Promise<LimitsFile> {
  if (typeof ref === "object") {
    const p = mustPlace(ref);
    return limitsFileAt(ctx, p.configDir, p.globalConfig);
  }
  return limitsFile(ctx, ((await ctx.lookup(ref))[0] as Entry).name);
}

async function limitsFileAt(ctx: Ctx, configDir: string, globalConfig: string): Promise<LimitsFile> {
  const own: LimitsFile = { path: ctx.P.join(configDir, ".claude-code-multi-account-state.json"), login: null };
  if (await settingsReplaceLogin(ctx, configDir)) return own;
  const d = await ctx.readJson(globalConfig);
  if (!isObject(d)) return (await isMissing(ctx, globalConfig)) ? own : { ...own, unclear: globalConfig };
  const login = loginOf(d["oauthAccount"]);
  return login ? { path: ctx.P.join(limitsDir(ctx), `${loginKey(login)}.json`), login } : own;
}

async function isMissing(ctx: Ctx, path: string): Promise<boolean> {
  try {
    await ctx.fs.stat(path);
    return false;
  } catch (e) {
    const c = fsCode(e);
    return c === "ENOENT" || c === "ENOTDIR";
  }
}

/** Refuses when who is signed in is not known: the entry could end up where nobody looks. */
function checkClear({ unclear }: LimitsFile): void {
  if (unclear === undefined) return;
  throw new MultiAccountError("STATE_FILE_INVALID", `global config not understood, so whose limit this is is not known: ${unclear}`, unclear);
}

/**
 * Moves the candidates that share `current`'s login behind the others, keeping the order (B6). A limit belongs to
 * the login, so they are no way around one.
 */
export async function otherLoginsFirst(ctx: Ctx, candidates: readonly string[], current: string): Promise<readonly string[]> {
  if ((await ctx.tryGate(current)) === null) return candidates;
  const mine = (await limitsFile(ctx, await ctx.known(current))).login;
  if (!mine) return candidates;
  const [others, same]: [string[], string[]] = [[], []];
  for (const c of candidates) {
    const l = (await limitsFile(ctx, await ctx.known(c))).login;
    (l && sameLogin(l, mine) ? same : others).push(c);
  }
  return [...others, ...same];
}

function stateUnderstood(d: unknown, login: Login | null): d is Record<string, unknown> {
  return (
    isObject(d) &&
    d["version"] === 1 &&
    (login === null || (d["accountUuid"] === login.accountUuid && d["organizationUuid"] === login.organizationUuid)) &&
    (!("limits" in d) || Array.isArray(d["limits"])) &&
    jsonDepth(d) <= MAX_DEPTH
  );
}

/** For reads: anything not understood is an empty state. */
async function readState(ctx: Ctx, f: LimitsFile): Promise<unknown[]> {
  const d = await ctx.readJson(f.path);
  if (!stateUnderstood(d, f.login)) return [];
  return (d["limits"] as unknown[] | undefined) ?? [];
}

/** For writes: a missing file is empty, any other problem is STATE_FILE_INVALID and nothing is written. */
async function readStateForWrite(ctx: Ctx, { path, login }: LimitsFile): Promise<StateDoc> {
  const invalid = (): MultiAccountError => new MultiAccountError("STATE_FILE_INVALID", `state file not understood: ${path}`, path);
  let type: string;
  try {
    type = (await ctx.fs.stat(path)).type;
  } catch (e) {
    const c = fsCode(e);
    if (c === "ENOENT" || c === "ENOTDIR") return { version: 1, ...login, limits: [] };
    throw invalid();
  }
  if (type !== "file") throw invalid();
  let d: unknown;
  try {
    d = JSON.parse(decodeUtf8(await ctx.readJsonBytes(path)));
  } catch {
    throw invalid();
  }
  if (!stateUnderstood(d, login)) throw invalid();
  return { ...d, limits: (d["limits"] as unknown[] | undefined) ?? [] };
}

function entryKey(x: unknown): string | null {
  if (!isObject(x) || typeof x["window"] !== "string") return null;
  const m = x["model"];
  return JSON.stringify([x["window"], m === undefined ? null : m]);
}

const untilOf = (x: unknown): number | null => (isObject(x) ? parseRfc3339(x["until"]) : null);

function dropPast(limits: unknown[], nowUs: number): unknown[] {
  return limits.filter((x) => {
    const u = untilOf(x);
    return u === null || u > nowUs;
  });
}

function validEntry(e: unknown): e is LimitInput {
  if (!isObject(e)) return false;
  if (typeof e["window"] !== "string" || e["window"] === "") return false;
  const m = e["model"];
  if (m !== undefined && m !== null && (typeof m !== "string" || m === "")) return false;
  if (parseRfc3339(e["until"]) === null) return false;
  for (const k of ["reason", "updatedBy"]) if (k in e && typeof e[k] !== "string") return false;
  return true;
}

const nowUs = (now: Date): number => now.getTime() * 1000;

/**
 * `markLimited(account, entry)`: merge under the lock, keeping the new entry when its `until` is equal or later,
 * dropping past entries (B5). Entries and keys written by other tools are preserved verbatim. Fails with
 * INVALID_ENTRY for a bad entry and STATE_FILE_INVALID for a state file it does not understand.
 */
export function markLimited(inputs: Inputs, account: AccountArg, entry: LimitInput): Promise<LimitsResult> {
  return guarded(() => locked(inputs, async (ctx) => mark(ctx, await fileFor(ctx, account), entry)));
}

/**
 * `markLimitedFor(resolution, entry)`: as `markLimited` with an account object, for a program that runs inside a session,
 * such as a status line or a hook. A limit seen while a variable of the session's environment replaces the login is not
 * the account's and must not be recorded. When the account's own `settings.json` replaces it, record it: the limit is
 * then kept in the account's directory. Without a directory (a pool) it is `ACCOUNT_NOT_FOUND`.
 */
export function markLimitedFor(inputs: Inputs, res: AccountPlace | null, entry: LimitInput): Promise<LimitsResult> {
  return markLimited(inputs, res, entry);
}

async function mark(ctx: Ctx, file: LimitsFile, given: LimitInput): Promise<Planned<LimitsResult>> {
  const entry = asJson(given);
  if (!validEntry(entry)) throw new MultiAccountError("INVALID_ENTRY", "invalid limit entry");
  checkClear(file);
  const now = ctx.requireClock().now();
  if (file.login) await mkdirState(ctx, limitsDir(ctx), osDirs(ctx.inputs).state, limitsDir(ctx)); // the lock is in there
  return {
    lock: `${file.path}.lock`,
    run: () => stateWrite(ctx, file, (limits) => dropPast(mergeLimit(limits, entry, now), nowUs(now))),
  };
}

/** Puts a valid entry in the place of the one with its key, unless that one lasts longer. */
function mergeLimit(limits: unknown[], entry: LimitInput, now: Date): unknown[] {
  const e: Record<string, unknown> = {
    ...entry,
    model: entry.model ?? null,
    updatedAt: now.toISOString().replace(/\.\d{3}Z$/, "Z"),
  };
  const key = entryKey(e);
  const i = limits.findIndex((o) => entryKey(o) === key);
  if (i < 0) limits.push(e);
  else {
    const ou = untilOf(limits[i]);
    if (ou === null || (parseRfc3339(e["until"]) as number) >= ou) limits[i] = e;
  }
  return limits;
}

/** Writes a limits file, whose lock is held: `change` gives the limits to write. */
async function stateWrite(ctx: Ctx, file: LimitsFile, change: (limits: unknown[]) => unknown[]): Promise<LimitsResult> {
  const st = await readStateForWrite(ctx, file);
  st.limits = change(st.limits);
  st["version"] = 1;
  // the entry of the caller has been checked, so it came from the file, and writing null would lose it
  if (hasNonFinite(st)) {
    throw new MultiAccountError("STATE_FILE_INVALID", `state file has a number that cannot be written: ${file.path}`, file.path);
  }
  await writeFileAtomic(ctx, file.path, JSON.stringify(st));
  return { limits: st.limits };
}

/** `clearLimited(account, window, model)`: removes one entry and drops past ones; writes nothing if there is no state file. */
export function clearLimited(inputs: Inputs, account: AccountArg, window: string, model: string | null = null): Promise<LimitsResult> {
  return guarded(() =>
    locked<LimitsResult>(inputs, async (ctx) => {
      const file = await fileFor(ctx, account);
      checkClear(file);
      if ((await ctx.lookAt(file.path)) === null) return { lock: null, run: async () => ({ limits: [] }) };
      const now = ctx.requireClock().now();
      const key = JSON.stringify([window, model]);
      const run = (): Promise<LimitsResult> =>
        stateWrite(ctx, file, (limits) => dropPast(limits.filter((x) => entryKey(x) !== key), nowUs(now)));
      return { lock: `${file.path}.lock`, run };
    }),
  );
}

/** Availability of an already gated account (internal). */
export async function isAvailable(ctx: Ctx, name: string, now: Date, model: string | null): Promise<boolean> {
  return availableIn(await readState(ctx, await limitsFile(ctx, name)), now, model);
}

function availableIn(limits: readonly unknown[], now: Date, model: string | null): boolean {
  for (const x of limits) {
    if (!isObject(x)) continue;
    const m = x["model"];
    if (m === undefined || m === null || (model !== null && m === model)) {
      const u = untilOf(x);
      if (u !== null && u > nowUs(now)) return false;
    }
  }
  return true;
}

/** `available(account, now, {model})`: true when no entry applying to `model` has `until > now` (B5). */
export function available(
  inputs: Inputs,
  account: AccountArg,
  now: Date,
  opts: { model?: string | null } = {},
): Promise<boolean> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    return availableIn(await readState(ctx, await fileFor(ctx, account)), now, opts.model ?? null);
  });
}

/** An entry as `limits` reports it. */
export interface LimitView {
  window: string;
  model: string | null;
  until: string;
  reason: string | null;
  updatedBy: string | null;
  updatedAt: string | null;
}

/**
 * `limits(account)`: the entries of the state file, in file order, past ones included (B5). Read only; a file
 * that is missing or not understood has none, and entries without a string `window` or a readable `until`
 * are left out.
 */
export function limits(inputs: Inputs, account: AccountArg): Promise<{ limits: LimitView[] }> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const out: LimitView[] = [];
    const s = (x: unknown): string | null => (typeof x === "string" ? x : null);
    for (const x of await readState(ctx, await fileFor(ctx, account))) {
      if (!isObject(x) || typeof x["window"] !== "string" || untilOf(x) === null) continue;
      out.push({
        window: x["window"],
        model: s(x["model"]),
        until: x["until"] as string,
        reason: s(x["reason"]),
        updatedBy: s(x["updatedBy"]),
        updatedAt: s(x["updatedAt"]),
      });
    }
    return { limits: out };
  });
}

function formatInstant(us: number): string {
  const ms = Math.floor(us / 1000);
  const iso = new Date(ms).toISOString();
  return ms % 1000 === 0 ? iso.replace(/\.000Z$/, "Z") : iso;
}

/**
 * `availableAt(account, now, {model})`: null when the account is available now, else the latest `until` among the
 * entries that apply to `model`, as UTC (milliseconds only when non-zero) (B5).
 */
export function availableAt(
  inputs: Inputs,
  account: AccountArg,
  now: Date,
  opts: { model?: string | null } = {},
): Promise<string | null> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const model = opts.model ?? null;
    let latest: number | null = null;
    for (const x of await readState(ctx, await fileFor(ctx, account))) {
      if (!isObject(x)) continue;
      const m = x["model"];
      if (!(m === undefined || m === null || (model !== null && m === model))) continue;
      const u = untilOf(x);
      if (u !== null && u > nowUs(now) && (latest === null || u > latest)) latest = u;
    }
    return latest === null ? null : formatInstant(latest);
  });
}
