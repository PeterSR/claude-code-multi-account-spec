import { fold } from "./bytes.js";
import { Ctx, isValidName, validReference } from "./ctx.js";
import type { Entry } from "./ctx.js";
import { envDelta, keptDelta, overriddenBy } from "./env.js";
import { redirectWarnings } from "./detect.js";
import { guarded, MultiAccountError, sortWarnings } from "./errors.js";
import type { Warning } from "./errors.js";
import { fsCode, identityKey, isAbsent } from "./fs.js";
import { checkLogin } from "./homes.js";
import type { LoginCheck } from "./homes.js";
import { parseMarker } from "./marker.js";
import type {
  Inputs,
  LaunchEnv,
  MapConfigDirResult,
  MapReason,
  ResolveOptions,
  ResolveResult,
  ResolveSource,
} from "./types.js";

interface Mapping {
  account: string | null;
  canonical: boolean;
  reason: MapReason | null;
}

const warn = (code: Warning["code"], message: string, path?: string): Warning =>
  path === undefined ? { code, message } : { code, message, path };

/** The A4 mapping of a `CLAUDE_CONFIG_DIR` value (internal). */
export async function mapping(ctx: Ctx, v: string): Promise<Mapping> {
  const { P, fs } = ctx;
  const d = await ctx.accounts();
  const named = d.entries.filter((e) => e.name !== "default" && e.state === "ok");
  const found = (account: string | null, canonical: boolean, reason: MapReason | null): Mapping => ({ account, canonical, reason });
  for (const e of named) if (v === e.dir) return found(e.name, true, null);
  if (!P.isAbsolute(v)) return found(null, false, "foreign");
  const n = P.normalize(v).normalize("NFC");
  const ci = fs.caseInsensitive;
  // the path of an alias of a managed home, which is not where the home is
  for (const e of named) {
    if (e.home !== null && (n === ctx.canonical(e.name) || (ci && fold(n) === fold(ctx.canonical(e.name))))) {
      return found(e.name, false, "alias-path");
    }
  }
  for (const e of named) if (n === e.dir) return found(e.name, false, "not-normalized");
  if (ci) for (const e of named) if (fold(n) === fold(e.dir)) return found(e.name, false, "case-mismatch");
  if (n === (await ctx.configHome("default"))) return found("default", false, "default-via-config-dir");
  try {
    const rv = await fs.realpath(v);
    for (const e of [...named, ...d.entries.slice(0, 1).filter((x) => x.state === "ok")]) {
      try {
        if ((await fs.realpath(e.dir)) === rv) return found(e.name, false, "resolved-target");
      } catch {
        /* candidate has no real path */
      }
    }
  } catch {
    /* value has no real path */
  }
  // a managed home that no name leads to goes by its id
  const id = ctx.managedHome(n);
  if (id !== null && (await ctx.dirState(n)) === "ok") {
    await ctx.extra(id, n);
    return v === n ? found(id, true, null) : found(id, false, "not-normalized");
  }
  return found(null, false, "foreign");
}

/**
 * Whether a reference leads to the account of that name, null for none. IO_ERROR when the reference cannot be followed
 * because something cannot be listed.
 */
async function means(ctx: Ctx, ref: string, name: string | null): Promise<boolean> {
  if (ref === name) return true;
  try {
    const homes = await ctx.lookup(ref);
    if (name !== null) for (const e of homes) if (await ctx.sameAccount(e.name, name)) return true;
  } catch (e) {
    if (!(e instanceof MultiAccountError) || e.code === "IO_ERROR") throw e;
  }
  return false;
}

/** Maps a `CLAUDE_CONFIG_DIR` value to an account (the A4 step 1 table). */
export function mapConfigDir(inputs: Inputs, value: string): Promise<MapConfigDirResult> {
  return guarded(() => mapConfigDirImpl(inputs, value));
}

async function mapConfigDirImpl(inputs: Inputs, value: string): Promise<MapConfigDirResult> {
  const m = await mapping(new Ctx(inputs), value);
  return {
    ...m,
    warnings: m.canonical ? [] : [warn("NON_CANONICAL_CONFIG_DIR", `${value} is not the canonical path of an account`)],
  };
}

/** The path of a home's spec file, which is where the login it is meant for is recorded. */
const specPath = (ctx: Ctx, entry: Entry): string => ctx.P.join(entry.dir, ".claude-code-multi-account.json");

/** What is wrong with the login of `entry`, which is read from `globalConfig`. */
export const loginWarnings = (ctx: Ctx, check: LoginCheck, entry: Entry, globalConfig: string): Warning[] =>
  check === "other"
    ? [warn("LOGIN_MISMATCH", "another account is signed in than the one this home is meant for", specPath(ctx, entry))]
    : check === "unclear"
      ? [warn("LOGIN_UNKNOWN", "who is signed in cannot be checked: the global config cannot be read", globalConfig)]
      : check === "spec-invalid"
        ? [warn("LOGIN_UNKNOWN", "whether the right account is signed in cannot be checked: the spec file of this home is invalid", specPath(ctx, entry))]
        : [];

/** Result for a bound account. `bindPath` is the ACCOUNT_NOT_FOUND path (marker file or claimed directory). */
async function bindAccount(
  ctx: Ctx,
  ref: string,
  source: ResolveSource,
  matchedPath: string | null,
  warnings: Warning[],
  ignored: string[],
  bindPath: string | null,
  candidates?: readonly string[],
): Promise<ResolveResult> {
  const entry = await ctx.gate(ref, bindPath);
  const { name } = entry;
  const w = [...warnings];
  if (name !== "default" && ctx.reserved.includes(name)) w.push(warn("RESERVED_NAME", `${name} is a reserved name`));
  if (source !== "config-dir") {
    const globalConfig = await ctx.globalConfigPath(name);
    // config-dir has its own global config, checked by the caller
    const check = await checkLogin(ctx, entry, globalConfig);
    if (source === "marker-file" || source === "claim") {
      const path = specPath(ctx, entry);
      if (check === "other") throw new MultiAccountError("LOGIN_MISMATCH", `another account is signed in to ${name} than the one it is meant for`, path);
      if (check === "spec-invalid") {
        throw new MultiAccountError("SPEC_FILE_INVALID", `invalid spec file, so whether the right account is signed in to ${name} cannot be checked`, path);
      }
    }
    w.push(...loginWarnings(ctx, check, entry, globalConfig));
  }
  w.push(...(await redirectWarnings(ctx, entry.dir)));
  const globalConfig = await ctx.globalConfigPath(name);
  return {
    account: name,
    home: entry.home,
    pool: null,
    configDir: entry.dir,
    canonical: true,
    reason: null,
    source,
    matchedPath,
    exists: true,
    aliasOf: entry.aliasOf,
    candidates: [...(candidates ?? [name])],
    applied: true,
    globalConfig,
    launchEnv: await envDelta(ctx, name),
    overriddenBy: await overriddenBy(ctx, entry.dir),
    ignoredMarkers: ignored,
    warnings: w,
  };
}

/** Binds a marker's entries: the first must exist, in list order; later ones that are not usable only warn. */
async function bindList(
  ctx: Ctx,
  names: readonly string[],
  source: ResolveSource,
  matchedPath: string,
  warnings: Warning[],
  ignored: string[],
  bindPath: string,
): Promise<ResolveResult> {
  await ctx.gate(names[0] as string, bindPath);
  const w = [...warnings];
  for (const n of names.slice(1)) {
    // a later entry stays a warning, also when it cannot be followed
    const e = await ctx.gate(n).catch((err: unknown) => {
      if (err instanceof MultiAccountError) return null;
      throw err;
    });
    if (e) {
      const globalConfig = await ctx.globalConfigPath(e.name);
      w.push(...loginWarnings(ctx, await checkLogin(ctx, e, globalConfig), e, globalConfig));
    } else w.push(warn("CANDIDATE_UNAVAILABLE", `${n} is not an available account`, isValidName(n) ? ctx.entryPath(n) : undefined));
  }
  return bindAccount(ctx, names[0] as string, source, matchedPath, w, ignored, bindPath, names);
}

/**
 * Decides which account applies (A4): env, then the nearest marker or claim above `cwd`, then default.
 * All inputs are explicit; nothing is read from the process.
 */
export function resolve(inputs: Inputs, opts: ResolveOptions = {}): Promise<ResolveResult> {
  return guarded(() => resolveIn(new Ctx(inputs), opts));
}

/** `resolve` on a context, which is left with the environment after step 0 (internal). */
export async function resolveIn(ctx: Ctx, opts: ResolveOptions): Promise<ResolveResult> {
  const r = await decide(ctx, opts);
  sortWarnings(r.warnings);
  return r;
}

async function decide(ctx: Ctx, opts: ResolveOptions): Promise<ResolveResult> {
  const { P, fs } = ctx;
  const warnings: Warning[] = [];
  const env: Record<string, string | undefined> = { ...ctx.inputs.env };
  for (const k of ["CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MULTI_ACCOUNT", "CLAUDE_CODE_MULTI_ACCOUNT_SOURCE"]) {
    if (env[k] === "") {
      delete env[k];
      warnings.push(warn("EMPTY_ENV", `${k} is set but empty; treated as unset`));
    }
  }
  if (opts.ignoreHookEnv && env["CLAUDE_CODE_MULTI_ACCOUNT_SOURCE"] === "hook") {
    delete env["CLAUDE_CODE_MULTI_ACCOUNT"];
    delete env["CLAUDE_CONFIG_DIR"];
    ctx.hookDropped = true;
  }
  ctx.env = env;
  const M = env["CLAUDE_CODE_MULTI_ACCOUNT"];
  const V = env["CLAUDE_CONFIG_DIR"];
  if (M !== undefined && !validReference(M)) {
    throw new MultiAccountError("INVALID_NAME", `invalid CLAUDE_CODE_MULTI_ACCOUNT: ${JSON.stringify(M)}`);
  }

  if (V !== undefined) {
    const m = await mapping(ctx, V);
    if (M !== undefined && !(await means(ctx, M, m.account))) {
      if (M !== "default" && P.isAbsolute(V) && P.normalize(V).normalize("NFC") === (await ctx.configHome(M))) await ctx.gate(M);
      throw new MultiAccountError("ENV_CONFLICT", `CLAUDE_CODE_MULTI_ACCOUNT=${M} disagrees with CLAUDE_CONFIG_DIR=${V}`);
    }
    const w = [...warnings];
    if (!m.canonical) w.push(warn("NON_CANONICAL_CONFIG_DIR", `${V} is not the canonical path of an account`));
    let exists = false;
    try {
      exists = P.isAbsolute(V) && (await fs.stat(V)).type === "dir";
    } catch {
      exists = false;
    }
    const globalConfig = P.isAbsolute(V) ? await ctx.globalConfigForHome(V) : null;
    if (m.account === null) {
      return {
        account: null,
        home: null,
        pool: null,
        configDir: V,
        canonical: false,
        reason: "foreign",
        source: "config-dir",
        matchedPath: null,
        exists,
        aliasOf: null,
        candidates: [],
        applied: true,
        globalConfig,
        launchEnv: null,
        overriddenBy: await overriddenBy(ctx, V),
        ignoredMarkers: [],
        warnings: [...w, ...(await redirectWarnings(ctx, V))],
      };
    }
    const r = await bindAccount(ctx, m.account, "config-dir", null, [], [], null);
    const entry = (await ctx.entry(m.account)) as Entry;
    const login = globalConfig === null ? [] : loginWarnings(ctx, await checkLogin(ctx, entry, globalConfig), entry, globalConfig);
    // the change has to lead to the global config that the value leads to (A4 Result)
    let launchEnv = r.launchEnv as LaunchEnv;
    if (globalConfig !== null && (await ctx.key(await configAfter(ctx, launchEnv))) !== (await ctx.key(globalConfig))) {
      launchEnv = await keptDelta(ctx, m.account, V);
    }
    return {
      ...r,
      launchEnv,
      configDir: V,
      canonical: m.canonical,
      reason: m.reason,
      exists,
      globalConfig,
      overriddenBy: await overriddenBy(ctx, V),
      warnings: [...w, ...r.warnings, ...login],
    };
  }
  if (M !== undefined) {
    const r = await bindAccount(ctx, M, "env", null, warnings, [], null);
    if (await ctx.sameAccount(r.account as string, "default")) return r;
    if (env["CLAUDECODE"] === "1") {
      throw new MultiAccountError("ENV_CONFLICT", `CLAUDE_CODE_MULTI_ACCOUNT=${M} was never applied: claude ignores it`);
    }
    return {
      ...r,
      applied: false,
      warnings: [...r.warnings, warn("ENV_NOT_APPLIED", `CLAUDE_CODE_MULTI_ACCOUNT=${M} is ignored by claude; apply launchEnv`)],
    };
  }
  return walk(ctx, opts, warnings);
}

/** The global config that Claude Code reads once a change to start an account is made. */
async function configAfter(ctx: Ctx, d: LaunchEnv): Promise<string> {
  const dir = d.set["CLAUDE_CONFIG_DIR"];
  return dir === undefined ? ctx.ownGlobalConfigPath("default") : ctx.globalConfigForHome(dir);
}

const CWD_MESSAGE = "the working directory is gone or cannot be looked into, so which account it belongs to is not known";

const cwdUnavailable = (): Warning => ({ code: "CWD_UNAVAILABLE", message: CWD_MESSAGE });

/** Fails when more than one account could apply in a working directory that cannot be looked at. */
async function oneAccount(ctx: Ctx): Promise<void> {
  await ctx.claimsKnown();
  if ((await ctx.counted()).length > 1) throw new MultiAccountError("CWD_UNAVAILABLE", CWD_MESSAGE);
}

async function walk(ctx: Ctx, opts: ResolveOptions, warnings: Warning[]): Promise<ResolveResult> {
  const { P, fs } = ctx;
  const cwd = ctx.inputs.cwd;
  if (cwd === null) {
    // a deleted working directory: markers and claims cannot be looked up
    await oneAccount(ctx);
    return bindAccount(ctx, "default", "default", null, [...warnings, cwdUnavailable()], [], null);
  }
  const levels: string[] = [];
  const ceilings = (opts.ceilingDirs ?? []).map((c) => P.normalize(c));
  const same = (a: string, b: string): boolean => (fs.caseInsensitive ? fold(a) === fold(b) : a === b);
  for (let cur: string | null = P.normalize(cwd); cur !== null; cur = P.parent(cur)) {
    levels.push(cur);
    if (ceilings.some((c) => same(cur as string, c))) break;
  }
  const git: boolean[] = [];
  for (const d of levels) {
    try {
      await fs.lstat(P.join(d, ".git"));
      git.push(true);
    } catch {
      git.push(false);
    }
  }
  const trust = opts.trustRepoMarkers === true;
  const ignored: string[] = [];
  const w = [...warnings];
  let claims: { entry: Entry; idents: Set<string> }[] | undefined;

  for (const [i, dir] of levels.entries()) {
    const mp = P.join(dir, ".claude-code-multi-account");
    let candidate = false;
    try {
      await fs.lstat(mp);
      try {
        candidate = (await fs.stat(mp)).type !== "dir";
      } catch (e) {
        candidate = !isAbsent(e) && fsCode(e) !== "ELOOP";
      }
    } catch (e) {
      if (isAbsent(e)) {
        /* no entry */
      } else if (i === 0) {
        await oneAccount(ctx);
        w.push(cwdUnavailable());
      } else if (!w.some((x) => x.code === "MARKER_UNKNOWN") && (await ctx.counted()).length > 1) {
        w.push(warn("MARKER_UNKNOWN", `cannot look for a marker above the working directory: ${mp}`, mp));
      }
    }
    if (candidate && !trust && git.slice(i).some(Boolean)) {
      ignored.push(mp);
      w.push(warn("MARKER_IGNORED_IN_REPO", `ignored marker inside a git working tree: ${mp}`, mp));
    } else {
      const m = await parseMarker(fs, mp);
      if (m.kind === "account" || m.kind === "default" || m.kind === "list") {
        return bindList(ctx, m.candidates, "marker-file", mp, w, ignored, mp);
      }
      if (m.kind === "pool") {
        return {
          account: null,
          home: null,
          pool: m.pool,
          configDir: null,
          canonical: false,
          reason: null,
          source: "marker-file",
          matchedPath: mp,
          exists: false,
          aliasOf: null,
          candidates: [],
          applied: true,
          globalConfig: null,
          launchEnv: null,
          overriddenBy: await overriddenBy(ctx, null),
          ignoredMarkers: ignored,
          warnings: w,
        };
      }
    }

    if (claims === undefined) {
      await ctx.claimsKnown();
      const okEntries = (await ctx.accounts()).entries.filter((e) => e.state === "ok");
      for (const e of okEntries) {
        const s = await ctx.specFor(e);
        if (s.status === "invalid") {
          throw new MultiAccountError("SPEC_FILE_INVALID", `invalid spec file: ${s.path}`, s.path);
        }
      }
      claims = [];
      for (const e of await ctx.primaries()) {
        const s = await ctx.specFor(e);
        const idents = new Set<string>();
        if (s.status === "ok") {
          const ds = s.data["directories"];
          for (const x of Array.isArray(ds) ? ds : []) {
            const p = ctx.expandClaim(x);
            if (p === null) continue;
            try {
              idents.add(identityKey(await fs.stat(p)));
            } catch {
              /* claim does not exist: ignored */
            }
          }
        }
        claims.push({ entry: e, idents });
      }
    }
    let here: string;
    try {
      here = identityKey(await fs.stat(dir));
    } catch {
      continue;
    }
    const claimants = claims.filter((c) => c.idents.has(here)).map((c) => c.entry.name);
    if (claimants.length > 1) {
      throw new MultiAccountError("CLAIM_CONFLICT", `${claimants.join(", ")} all claim ${dir}`, dir);
    }
    if (claimants.length === 1) return bindAccount(ctx, claimants[0] as string, "claim", dir, w, ignored, dir);
  }
  return bindAccount(ctx, "default", "default", null, w, ignored, null);
}
