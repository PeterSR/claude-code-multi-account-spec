import { createHash } from "node:crypto";
import { byteCompare } from "./bytes.js";
import { Ctx, isObject } from "./ctx.js";
import { mustPlace } from "./place.js";
import { guarded } from "./errors.js";
import { fsCode } from "./fs.js";
import type { AccountArg, CredentialLocation, EnvOptions, EnvResult, Inputs, LaunchEnv } from "./types.js";

/** Variables that replace the login and that `clearAuthOverrides` unsets. */
const AUTH_CLEARABLE = [
  "CLAUDE_CODE_OAUTH_TOKEN",
  "ANTHROPIC_API_KEY",
  "ANTHROPIC_AUTH_TOKEN",
  "CLAUDE_CODE_USE_BEDROCK",
  "CLAUDE_CODE_USE_VERTEX",
  "CLAUDE_CODE_USE_FOUNDRY",
  "CLAUDE_CODE_USE_ANTHROPIC_AWS",
  "CLAUDE_CODE_USE_MANTLE",
  "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
  "ANTHROPIC_PROFILE",
] as const;
/** The switches for another provider, which need a word for yes. */
const TRUTHY_VARS = new Set([
  "CLAUDE_CODE_USE_BEDROCK",
  "CLAUDE_CODE_USE_VERTEX",
  "CLAUDE_CODE_USE_FOUNDRY",
  "CLAUDE_CODE_USE_ANTHROPIC_AWS",
  "CLAUDE_CODE_USE_MANTLE",
  "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
]);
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

/** Whether a variable of the list with this value replaces the login. Blanks are what `trim` takes (A4, Trimming). */
function counts(k: string, value: string): boolean {
  const v = value.trim();
  return TRUTHY_VARS.has(k) ? TRUTHY.has(v.toLowerCase()) : v !== "";
}

/**
 * A value in the `env` object of a `settings.json` as Claude Code puts it in its environment, which is what JavaScript
 * makes of it. Not by `String`, which calls a `toString` key of the file, and not by recursion, which a deeply nested
 * list overflows.
 */
export function settingsText(value: unknown): string {
  const parts: string[] = [];
  const todo: unknown[] = [value];
  while (todo.length > 0) {
    const v = todo.pop();
    if (Array.isArray(v)) {
      if (v.length === 0) parts.push("");
      for (let i = v.length - 1; i >= 0; i--) todo.push(v[i] ?? "");
    } else parts.push(isObject(v) ? "[object Object]" : String(v));
  }
  return parts.join(",");
}

interface Settings {
  /** The `env` object, with its values as in the file, see `settingsText`. */
  settingsEnv: Record<string, unknown>;
  helper: boolean;
}

/** The `env` object of an account's `settings.json`, and whether it has an `apiKeyHelper`. */
export function readSettings(ctx: Ctx, configDir: string | null): Promise<Settings> {
  let s = ctx.settings.get(configDir ?? "");
  if (s === undefined) ctx.settings.set(configDir ?? "", (s = parseSettings(ctx, configDir)));
  return s;
}

/** Reads it as Claude Code does: UTF-16LE or UTF-8 by its byte order mark, with a replacement for what is not valid. */
async function readAsClaudeCode(ctx: Ctx, path: string): Promise<unknown> {
  try {
    if ((await ctx.fs.stat(path)).type !== "file") return undefined;
    const bytes = await ctx.readJsonBytes(path);
    const utf16 = bytes[0] === 0xff && bytes[1] === 0xfe;
    // an odd last byte of UTF-16 is dropped, where the decoder would put a replacement
    const whole = utf16 ? bytes.subarray(0, bytes.length - (bytes.length % 2)) : bytes;
    return JSON.parse(new TextDecoder(utf16 ? "utf-16le" : "utf-8").decode(whole));
  } catch {
    return undefined;
  }
}

async function parseSettings(ctx: Ctx, configDir: string | null): Promise<Settings> {
  const nothing: Settings = { settingsEnv: {}, helper: false };
  // a relative directory would be read against the working directory of the process
  if (configDir === null || !ctx.P.isAbsolute(configDir)) return nothing;
  const settings = await readAsClaudeCode(ctx, ctx.P.join(configDir, "settings.json"));
  if (!isObject(settings)) return nothing;
  // one of these with another type, null too, makes Claude Code ignore the whole file
  const has = (k: string): boolean => Object.hasOwn(settings, k);
  const e = settings["env"];
  const h = settings["apiKeyHelper"];
  if ((has("env") && !isObject(e)) || (has("apiKeyHelper") && typeof h !== "string")) return nothing;
  return { settingsEnv: isObject(e) ? e : {}, helper: typeof h === "string" && h !== "" };
}

/** Whether `settings.json` has the variable with a value that replaces the login. */
const setIn = (settingsEnv: Record<string, unknown>, k: string): boolean =>
  Object.hasOwn(settingsEnv, k) && counts(k, settingsText(settingsEnv[k]));

/**
 * Whether the account's own `settings.json` makes Claude Code use something else than the login. Unlike a variable,
 * that holds for every program that asks.
 */
export async function settingsReplaceLogin(ctx: Ctx, configDir: string): Promise<boolean> {
  const { settingsEnv, helper } = await readSettings(ctx, configDir);
  return helper || (await settingsMoveCredentials(ctx, configDir)) === true || AUTH_CLEARABLE.some((k) => setIn(settingsEnv, k));
}

/**
 * Whether the settings of the config home `configDir` make Claude Code use the credentials of another directory, null
 * when they say nothing about it. Empty means that of `default`, and only blanks count as not there.
 */
async function settingsMoveCredentials(ctx: Ctx, configDir: string | null): Promise<boolean | null> {
  const { settingsEnv } = await readSettings(ctx, configDir);
  if (configDir === null || !Object.hasOwn(settingsEnv, "CLAUDE_SECURESTORAGE_CONFIG_DIR")) return null;
  let to = settingsText(settingsEnv["CLAUDE_SECURESTORAGE_CONFIG_DIR"]);
  if (to === "") to = await ctx.configHome("default");
  else if (to.trim() === "") return null;
  return !ctx.P.isAbsolute(to) || (await ctx.key(to)) !== (await ctx.key(configDir));
}

/**
 * What replaces the login of an account that is started with its `launchEnv`. That unsets
 * `CLAUDE_SECURESTORAGE_CONFIG_DIR`, but not where the settings have it.
 */
export async function stillOverriddenBy(ctx: Ctx, configDir: string | null): Promise<string[]> {
  const moved = (await settingsMoveCredentials(ctx, configDir)) === true;
  return (await overriddenBy(ctx, configDir)).filter((k) => k !== "CLAUDE_SECURESTORAGE_CONFIG_DIR" || moved);
}

/**
 * What replaces the login in `configDir` for a process that runs there with this environment as it is. Other than for a
 * start with `launchEnv`, the credentials can be those that `CLAUDE_SECURESTORAGE_CONFIG_DIR` names.
 */
export async function processOverriddenBy(ctx: Ctx, configDir: string): Promise<string[]> {
  let moved = await settingsMoveCredentials(ctx, configDir);
  let to = ctx.env["CLAUDE_SECURESTORAGE_CONFIG_DIR"];
  if (moved === null && to !== undefined) {
    if (to === "") to = ctx.defaultHome();
    moved = !ctx.P.isAbsolute(to) || (await ctx.key(to)) !== (await ctx.key(configDir));
  }
  return (await overriddenBy(ctx, configDir)).filter((k) => k !== "CLAUDE_SECURESTORAGE_CONFIG_DIR" || moved === true);
}

/**
 * Whether an account that is started with its `launchEnv` may use something else than the login in `configDir`:
 * something overrides it, or `settings.json` is there and cannot be read, so that nobody can tell.
 */
export async function loginMayBeReplaced(ctx: Ctx, configDir: string): Promise<boolean> {
  return (await stillOverriddenBy(ctx, configDir)).length > 0 || settingsClosed(ctx, configDir);
}

/** Whether the `settings.json` of the config home `configDir` is there, or may be, and cannot be read. */
export async function settingsClosed(ctx: Ctx, configDir: string): Promise<boolean> {
  const path = ctx.P.join(configDir, "settings.json");
  try {
    if ((await ctx.fs.stat(path)).type !== "file") return true;
    await ctx.readJsonBytes(path);
    return false;
  } catch (e) {
    return !["ENOENT", "ENOTDIR"].includes(fsCode(e) ?? "");
  }
}

/**
 * Variables and settings that replace the login (A4 `overriddenBy`), in fixed order. `configDir` is
 * where `settings.json` is looked up (its `env` block and `apiKeyHelper`); null skips that.
 */
export async function overriddenBy(ctx: Ctx, configDir: string | null, clearAuthOverrides = false): Promise<string[]> {
  const env = ctx.env;
  const { settingsEnv, helper } = await readSettings(ctx, configDir);
  const out: string[] = [];
  for (const k of AUTH_CLEARABLE) {
    // a variable that is set in `settings.json` has that value, whatever the process has
    const set = Object.hasOwn(settingsEnv, k) ? setIn(settingsEnv, k) : !clearAuthOverrides && counts(k, env[k] ?? "");
    if (set) out.push(k);
  }
  // when the settings have it, only they count; in the environment defined is enough
  if ((await settingsMoveCredentials(ctx, configDir)) ?? env["CLAUDE_SECURESTORAGE_CONFIG_DIR"] !== undefined) out.push("CLAUDE_SECURESTORAGE_CONFIG_DIR");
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
