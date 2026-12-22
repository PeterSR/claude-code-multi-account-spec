import { createHash } from "node:crypto";
import { byteCompare } from "./bytes.js";
import { Ctx, isObject } from "./ctx.js";
import { mustPlace } from "./place.js";
import { guarded } from "./errors.js";
import type { AccountArg, CredentialLocation, EnvOptions, EnvResult, Inputs, LaunchEnv } from "./types.js";

/** Variables that replace the login and that `clearAuthOverrides` unsets. */
const AUTH_CLEARABLE = [
  "CLAUDE_CODE_OAUTH_TOKEN",
  "ANTHROPIC_API_KEY",
  "ANTHROPIC_AUTH_TOKEN",
  "CLAUDE_CODE_USE_BEDROCK",
  "CLAUDE_CODE_USE_VERTEX",
  "CLAUDE_CODE_USE_FOUNDRY",
  "ANTHROPIC_PROFILE",
] as const;
const TRUTHY_VARS = new Set(["CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"]);
const TRUTHY = new Set(["1", "true", "yes", "on"]);

const sorted = (unset: Iterable<string>): string[] => [...new Set(unset)].sort(byteCompare);

/**
 * Starts Claude Code on a directory by its path. The path of a managed home already says which home it is, and an alias
 * would be wrong after a rename, so its name is left out, and a custom directory has none (internal).
 */
export function launchDelta(ctx: Ctx, name: string | null, dir: string): LaunchEnv {
  const set: Record<string, string> = { CLAUDE_CONFIG_DIR: dir };
  const unset = ["CLAUDE_CODE_MULTI_ACCOUNT_SOURCE", "CLAUDE_SECURESTORAGE_CONFIG_DIR"];
  if (name === null || name === "" || ctx.managedHome(dir) !== null) unset.push("CLAUDE_CODE_MULTI_ACCOUNT");
  else set["CLAUDE_CODE_MULTI_ACCOUNT"] = name;
  return { set, unset: sorted(unset) };
}

/** The name Claude Code is started on for `name`: one that only plain claude has used is started as `default` (A2). */
export async function startedAs(ctx: Ctx, name: string): Promise<string> {
  const e = name === "default" ? undefined : await ctx.entry(name);
  return e && (await ctx.usesDefaultConfig(e)) ? "default" : name;
}

/** The B1 launch delta of a name (internal). */
export async function envDelta(ctx: Ctx, name: string, clearAuthOverrides = false): Promise<LaunchEnv> {
  name = await startedAs(ctx, name);
  const d: LaunchEnv =
    name === "default"
      ? {
          set: { CLAUDE_CODE_MULTI_ACCOUNT: "default" },
          unset: ["CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MULTI_ACCOUNT_SOURCE", "CLAUDE_SECURESTORAGE_CONFIG_DIR"],
        }
      : launchDelta(ctx, name, await ctx.configHome(name));
  return { set: d.set, unset: sorted(clearAuthOverrides ? [...d.unset, ...AUTH_CLEARABLE] : d.unset) };
}

/** Starts Claude Code with the `CLAUDE_CONFIG_DIR` value `v`, which means the account `mapped` (internal). */
export async function keptDelta(ctx: Ctx, mapped: string, v: string): Promise<LaunchEnv> {
  let e = await ctx.entry(mapped);
  if (mapped === "default") e = e?.rep ?? e;
  return launchDelta(ctx, e && e.home === null ? e.name : null, v);
}

function counts(src: Readonly<Record<string, string | undefined>>, k: string): boolean {
  const v = src[k];
  if (v === undefined) return false;
  return TRUTHY_VARS.has(k) ? TRUTHY.has(v.trim().toLowerCase()) : v !== "";
}

/** The string values of the `env` block of an account's `settings.json`, and whether it has an `apiKeyHelper`. */
export function readSettings(ctx: Ctx, configDir: string | null): Promise<{ settingsEnv: Record<string, string>; helper: boolean }> {
  let s = ctx.settings.get(configDir ?? "");
  if (s === undefined) ctx.settings.set(configDir ?? "", (s = parseSettings(ctx, configDir)));
  return s;
}

async function parseSettings(ctx: Ctx, configDir: string | null): Promise<{ settingsEnv: Record<string, string>; helper: boolean }> {
  // a relative directory would be read against the working directory of the process
  const settings =
    configDir === null || !ctx.P.isAbsolute(configDir) ? undefined : await ctx.readJson(ctx.P.join(configDir, "settings.json"));
  if (!isObject(settings)) return { settingsEnv: {}, helper: false };
  const e = isObject(settings["env"]) ? settings["env"] : {};
  const h = settings["apiKeyHelper"];
  return {
    settingsEnv: Object.fromEntries(Object.entries(e).filter((kv): kv is [string, string] => typeof kv[1] === "string")),
    helper: typeof h === "string" && h !== "",
  };
}

/**
 * Whether the account's own `settings.json` makes Claude Code use something else than the login. Unlike a variable,
 * that holds for every program that asks.
 */
export async function settingsReplaceLogin(ctx: Ctx, configDir: string): Promise<boolean> {
  const { settingsEnv, helper } = await readSettings(ctx, configDir);
  return helper || AUTH_CLEARABLE.some((k) => counts(settingsEnv, k));
}

/**
 * Variables and settings that replace the login (A4 `overriddenBy`), in fixed order. `configDir` is
 * where `settings.json` is looked up (its `env` block and `apiKeyHelper`); null skips that.
 */
export async function overriddenBy(ctx: Ctx, configDir: string | null, clearAuthOverrides = false): Promise<string[]> {
  const env = ctx.env;
  const { settingsEnv, helper } = await readSettings(ctx, configDir);
  const out: string[] = [];
  for (const k of AUTH_CLEARABLE) if ((!clearAuthOverrides && counts(env, k)) || counts(settingsEnv, k)) out.push(k);
  if (env["CLAUDE_SECURESTORAGE_CONFIG_DIR"] !== undefined) out.push("CLAUDE_SECURESTORAGE_CONFIG_DIR");
  if (env["CLAUDE_CODE_CUSTOM_OAUTH_URL"]) out.push("CLAUDE_CODE_CUSTOM_OAUTH_URL");
  if (helper) out.push("apiKeyHelper");
  return out;
}

/**
 * `env(name)`: the environment delta to launch as an account (B1). Launch with this, never with
 * `CLAUDE_CONFIG_DIR=$HOME/.claude` for default. Also reports `overriddenBy`. It does not check that the account
 * exists: with a mistyped name Claude Code starts signed out in a new directory. To start an account that exists, use
 * `selectAccounts` and the `launchEnv` of what it returns.
 */
export function env(inputs: Inputs, name: string, opts: EnvOptions = {}): Promise<EnvResult> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    const account = await ctx.nameFor(name);
    const clear = opts.clearAuthOverrides === true;
    return { ...(await envDelta(ctx, account, clear)), overriddenBy: await overriddenBy(ctx, await ctx.configHome(account), clear) };
  });
}

/**
 * `credentialLocations(account)`: the ordered places Claude Code looks for a login on this platform (B1). For an account
 * object it is where Claude Code looks when started with its `launchEnv`. On macOS that is another keychain item for
 * every spelling of the directory. A name that is not found while the home directory cannot be listed is `IO_ERROR`.
 */
export function credentialLocations(inputs: Inputs, account: AccountArg): Promise<CredentialLocation[]> {
  return guarded(async () => {
    const ctx = new Ctx(inputs);
    if (typeof account === "object") {
      const p = mustPlace(account);
      const set = p.launchEnv === null ? p.configDir : (p.launchEnv.set["CLAUDE_CONFIG_DIR"] ?? "");
      return locationsFor(ctx, set.normalize("NFC"), async () => p.globalConfig);
    }
    const name = await startedAs(ctx, await ctx.nameFor(account));
    const set = name === "default" ? "" : await ctx.configHome(name);
    return locationsFor(ctx, set, () => ctx.globalConfigPath(name));
  });
}

/** Where Claude Code looks when `CLAUDE_CONFIG_DIR` is `set`, empty for unset. */
async function locationsFor(ctx: Ctx, set: string, globalConfig: () => Promise<string>): Promise<CredentialLocation[]> {
  const { inputs } = ctx;
  const home = set === "" ? ctx.defaultHome() : set;
  const file: CredentialLocation = { file: ctx.P.join(home, ".credentials.json") };
  switch (inputs.platform) {
    case "linux":
      return [file];
    case "darwin": {
      let service = `Claude Code${ctx.oauthSuffix()}-credentials`;
      if (set !== "") service += `-${createHash("sha256").update(set, "utf8").digest("hex").slice(0, 8)}`;
      let account = inputs.env["USER"] || inputs.userName || "claude-code-user";
      if (!/^[a-zA-Z0-9._-]+$/.test(account)) account = "claude-code-user";
      return [{ keychain: { service, account } }, file];
    }
    case "win32":
      return (await ctx.credentialManagerInUse(await globalConfig())) ? [{ credentialManager: {} }, file] : [file];
  }
}
