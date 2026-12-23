import { byteCompare } from "./bytes.js";
import { Ctx, isValidName } from "./ctx.js";
import { notADirectory, redirectWarnings, Describer } from "./detect.js";
import { guarded, MultiAccountError, sortWarnings } from "./errors.js";
import type { Warning } from "./errors.js";
import { identityKey } from "./fs.js";
import { pathOps } from "./paths.js";
import type { Account, ClaimConflict, Inputs, ListResult, Platform } from "./types.js";

/**
 * Canonical config dir of an account: `join(home, ".claude-" + name)` in NFC with the platform's path
 * semantics. `default` gives `$HOME/.claude`. Pure: never touches the filesystem and allows reserved names.
 */
export function canonicalPath(home: string, name: string, platform: Platform): string {
  if (name !== "default" && !isValidName(name)) {
    throw new MultiAccountError("INVALID_NAME", `invalid account name: ${JSON.stringify(name)}`);
  }
  const P = pathOps(platform);
  return P.join(home, name === "default" ? ".claude" : `.claude-${name}`).normalize("NFC");
}

/**
 * `list()` (A2): the accounts that are in use under `home`, their alias relations and claim conflicts. When the home
 * directory cannot be listed it has what can be found without, and the warning `LISTING_FAILED`.
 */
export function list(inputs: Inputs): Promise<ListResult> {
  return guarded(() => listImpl(inputs));
}

async function listImpl(inputs: Inputs): Promise<ListResult> {
  const ctx = new Ctx(inputs);
  const d = await ctx.accounts();
  const accounts: Account[] = [];
  for (const e of await ctx.allEntries()) {
    if (!(await ctx.counts(e))) continue;
    const ok = e.state === "ok";
    let hasSpecFile = false;
    let hasGlobalConfig = false;
    let specError: Account["specError"] = null;
    if (ok) {
      hasSpecFile = await ctx.isRegular(ctx.P.join(e.dir, ".claude-code-multi-account.json"));
      // of a follower that of its representative, since it is not one when that is `default`
      const config = (await ctx.follower(e.name)) === undefined ? e : (e.rep ?? e);
      hasGlobalConfig = await ctx.isRegular(await ctx.globalConfigPath(config.name));
      const spec = await ctx.specFor(e);
      if (spec.status === "invalid") specError = { code: "SPEC_FILE_INVALID", path: spec.path };
    }
    const warnings: Warning[] = ok ? await redirectWarnings(ctx, e.dir) : [];
    if (e.name !== "default" && ctx.reserved.includes(e.name)) {
      warnings.push({ code: "RESERVED_NAME", message: `${e.name} is a reserved name` });
    }
    sortWarnings(warnings);
    accounts.push({
      name: e.name,
      home: e.home,
      configDir: e.dir,
      state: await ctx.shownState(e),
      hasSpecFile,
      hasGlobalConfig,
      aliasOf: e.aliasOf,
      specError,
      warnings,
    });
  }

  const byIdentity = new Map<string, { path: string; name: string }[]>();
  for (const e of await ctx.primaries()) {
    const spec = await ctx.specFor(e);
    if (spec.status !== "ok") continue;
    const dirs = spec.data["directories"];
    for (const x of Array.isArray(dirs) ? dirs : []) {
      const path = ctx.expandClaim(x);
      if (path === null) continue;
      let key: string;
      try {
        key = identityKey(await ctx.fs.stat(path));
      } catch {
        continue;
      }
      const l = byIdentity.get(key) ?? [];
      if (!l.some((m) => m.name === e.name)) l.push({ path, name: e.name });
      byIdentity.set(key, l);
    }
  }
  const conflicts: ClaimConflict[] = [];
  for (const l of byIdentity.values()) {
    if (new Set(l.map((m) => m.name)).size >= 2) {
      conflicts.push({ path: (l[0] as { path: string }).path, accounts: l.map((m) => m.name) });
    }
  }
  conflicts.sort((a, b) => byteCompare(a.path, b.path));

  const { usable, unusable } = await new Describer(ctx, false).otherEntries();
  const warnings: Warning[] = [...(await ctx.listingWarnings(ctx.nameDirs())), ...notADirectory(d.notADirectory)];
  for (const e of usable) {
    if (e.state === "ok") {
      warnings.push({ code: "NAME_NOT_USABLE", message: "Claude Code has run on this directory, but its name cannot be the name of an account", path: e.dir });
    }
  }
  warnings.push(...unusable);
  sortWarnings(warnings);
  return { accounts, conflicts, warnings };
}
