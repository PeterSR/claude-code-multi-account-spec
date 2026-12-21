import { atomicWrite, removeAll } from "./atomic.js";
import { Ctx } from "./ctx.js";
import { guarded } from "./errors.js";
import { checkFree, checkNewName, newHomeDir, writeAlias } from "./homes.js";
import type { CreateResult, Inputs } from "./types.js";

/**
 * Creates a managed home (mode 0700) with a minimal `.claude-code-multi-account.json`, and `name` as its first alias
 * (A2 Create). Fails with INVALID_NAME, RESERVED_NAME or ACCOUNT_EXISTS. Logging in is left to `claude`.
 */
export function create(inputs: Inputs, name: string): Promise<CreateResult> {
  return guarded(() => createImpl(inputs, name));
}

async function createImpl(inputs: Inputs, name: string): Promise<CreateResult> {
  const ctx = new Ctx(inputs);
  const now = ctx.requireClock().now();
  await checkNewName(ctx, name);
  await checkFree(ctx, name);
  const { id, dir } = await newHomeDir(ctx);
  await ctx.fs.mkdir(dir, 0o700);
  const createdAt = now.toISOString().replace(/\.\d{3}Z$/, "Z");
  try {
    await atomicWrite(ctx, ctx.P.join(dir, ".claude-code-multi-account.json"), JSON.stringify({ version: 1, createdAt }));
    await writeAlias(ctx, id, dir, name);
  } catch (e) {
    await removeAll(ctx, dir).catch(() => undefined); // made above, and nothing leads to it
    throw e;
  }
  return { name, home: id, configDir: dir };
}
