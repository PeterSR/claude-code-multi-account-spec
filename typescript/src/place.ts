import { MultiAccountError } from "./errors.js";
import type { AccountPlace } from "./types.js";

/** An account given as an object, with what it takes to read and write its data. */
export interface Place {
  name: string | null;
  configDir: string;
  globalConfig: string;
}

/** Null for no account, and for a resolution without a directory (a pool, a relative directory). */
export function placeOf(a: AccountPlace | null): Place | null {
  if (a === null || a.configDir === null || a.globalConfig === null) return null;
  return { name: a.name ?? a.account ?? null, configDir: a.configDir, globalConfig: a.globalConfig };
}

/** `placeOf` for the operations that need a directory: `ACCOUNT_NOT_FOUND` without one. */
export function mustPlace(a: AccountPlace | null): Place {
  const p = placeOf(a);
  if (!p) throw new MultiAccountError("ACCOUNT_NOT_FOUND", "there is no account directory: none was found, or it is a pool");
  return p;
}
