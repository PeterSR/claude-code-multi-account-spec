// What a tool does that supports one account and several (SPEC B1). Nothing here is special to either.
import { spawnSync } from "node:child_process";
import { applyEnv, detect, fromProcess, launchEnv } from "../src/index.js";

/** Reads from every account, then starts Claude Code on the one that applies in the working directory. */
export async function main(): Promise<void> {
  const inputs = fromProcess();

  // CLAUDE_NOT_FOUND where Claude Code has not been used
  const claude = await detect(inputs);
  for (const account of claude.accounts) console.log(account.configDir);

  // after an error do not start Claude Code: it would run on the wrong account
  const change = await launchEnv(inputs);
  spawnSync("claude", { env: applyEnv(process.env, change), stdio: "inherit" });
}
