import { pathOps } from "./paths.js";
import type { Env, Platform } from "./types.js";

const NAME = "claude-code-multi-account";

/** Result of {@link osDirs}. */
export interface OsDirs {
  config: string;
  state: string;
}

/**
 * `osDirs(inputs)`: the OS specific directories where Part B keeps records that span accounts (B1, "OS
 * directories"). A variable (`XDG_CONFIG_HOME`, `XDG_STATE_HOME`, `APPDATA`, `LOCALAPPDATA`) is used only when
 * set, non-empty and absolute for the platform, else the fallback under `home` applies. macOS ignores the
 * variables. Joined with the platform's path join and normalised to NFC. Pure: no filesystem.
 */
export function osDirs(inputs: { env: Env; home: string; platform: Platform }): OsDirs {
  const { env, home, platform } = inputs;
  const P = pathOps(platform);
  const pick = (variable: string, ...fallback: string[]): string => {
    const v = Object.prototype.hasOwnProperty.call(env, variable) ? env[variable] : undefined;
    const base = v !== undefined && v !== "" && P.isAbsolute(v) ? v : P.join(home, ...fallback);
    return P.join(base, NAME).normalize("NFC");
  };
  if (platform === "darwin") {
    const d = P.join(home, "Library", "Application Support", NAME).normalize("NFC");
    return { config: d, state: d };
  }
  if (platform === "win32") {
    return { config: pick("APPDATA", "AppData", "Roaming"), state: pick("LOCALAPPDATA", "AppData", "Local") };
  }
  return { config: pick("XDG_CONFIG_HOME", ".config"), state: pick("XDG_STATE_HOME", ".local", "state") };
}
