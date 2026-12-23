// Conformance runner (conformance/FORMAT.md section 1): one case on stdin, one JSON object on stdout.
// Uses only the fake filesystem, fake process table and fixed clock built from the case.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import {
  accountAt,
  accountOfFile,
  accountOfHook,
  accountOfProcess,
  findSession,
  organizationsOf,
  allSessions,
  applyEnv,
  canonicalPath,
  configDirKey,
  create,
  detect,
  launchEnv,
  credentialLocations,
  env,
  activate,
  ancestors,
  availableAt,
  moveSession,
  planMove,
  hopsOf,
  claim,
  identityFor,
  limits,
  poolMembers,
  osDirs,
  projectSlug,
  sessionOfPid,
  sessionsFor,
  sessionsForAll,
  specFile,
  unclaim,
  updateSpecFile,
  usageFor,
  adopt,
  available,
  clearLimited,
  credentials,
  FakeFs,
  formatSessionRef,
  handoverSession,
  limitFromStatusLine,
  limitFromUsage,
  selectAccounts,
  publishUsage,
  locateSession,
  markLimited,
  markLimitedFor,
  next,
  nextFrom,
  pick,
  pickFrom,
  slot,
  identity,
  list,
  liveSessions,
  mapConfigDir,
  MultiAccountError,
  parseMarker,
  parseSessionRef,
  reservedNames,
  resolve,
  usage,
  addAlias,
  confirmLogin,
  homes,
  removeAlias,
  renameAlias,
  resolveReference,
  login,
  loginFor,
} from "./index.js";
import type { AccountArg, FakeEntry, Inputs, LaunchEnv, LimitInput, Login, Platform, ProcessInfo, ProcessTable, ResolveOptions, Usage, UsageReport } from "./index.js";

interface Case {
  platform: Platform;
  caseInsensitive: boolean;
  home: string;
  cwd: string | null;
  env: Record<string, string>;
  options?: ResolveOptions & { canCreateSymlinks?: boolean; userName?: string };
  now: string;
  reserved?: string[] | null;
  fs: Record<string, FakeEntry>;
  processes?: Record<string, { procStart?: string; procStartFt?: string; pidDomain?: string; lookupError?: boolean; env?: Record<string, string> }>;
  callerPidDomain?: string;
  op: { name: string; args?: Record<string, unknown> };
}

const WRITE_OPS = new Set(["publish_usage", "move_session", "create", "add_alias", "rename_alias", "remove_alias", "confirm_login", "handover_session", "mark_limited", "clear_limited", "adopt", "activate", "update_spec_file", "claim", "unclaim"]);

function readStdin(): string {
  return readFileSync(0, "utf8");
}

function reservedFor(c: Case): readonly string[] {
  if (c.reserved) return c.reserved;
  const root = process.env["CONFORMANCE_REPO_ROOT"] ?? process.cwd();
  try {
    const data = JSON.parse(readFileSync(join(root, "spec", "reserved.json"), "utf8")) as { names: { name: string }[] };
    return data.names.map((n) => n.name);
  } catch {
    return reservedNames();
  }
}

/** The account of an op that takes `detect` (`"current"` or a key) or `at` (a directory) in place of `name`. */
async function accountArg(inputs: Inputs, a: Record<string, unknown>): Promise<AccountArg> {
  if (a["at"] !== undefined) return accountAt(inputs, a["at"] as string);
  if (a["detect"] === undefined) return a["name"] as string;
  const d = await detect(inputs);
  return a["detect"] === "current" ? d.current : (d.accounts.find((x) => x.key === a["detect"]) ?? null);
}

async function run(c: Case, inputs: Inputs): Promise<unknown> {
  const a = (c.op.args ?? {}) as Record<string, unknown>;
  const name = a["name"] as string;
  const logins = { logins: a["logins"] !== false };
  switch (c.op.name) {
    case "canonical_path":
      return { path: canonicalPath(c.home, name, c.platform) };
    case "discover":
      return list(inputs);
    case "resolve":
      return resolve(inputs, c.options ?? {});
    case "map_config_dir":
      return mapConfigDir(inputs, a["value"] as string);
    case "parse_marker":
      return parseMarker(inputs.fs, a["path"] as string);
    case "create":
      return create(inputs, name);
    case "env":
      return env(inputs, name, { clearAuthOverrides: a["clearAuthOverrides"] === true });
    case "credentials":
      return credentials(inputs, await accountArg(inputs, a));
    case "credential_locations":
      return { locations: await credentialLocations(inputs, await accountArg(inputs, a)) };
    case "identity":
      return a["resolve"] === true ? identityFor(inputs, await resolve(inputs, c.options ?? {})) : identity(inputs, await accountArg(inputs, a));
    case "login":
      return a["resolve"] === true ? loginFor(inputs, await resolve(inputs, c.options ?? {})) : login(inputs, await accountArg(inputs, a));
    case "resolve_reference":
      return resolveReference(inputs, a["ref"] as string);
    case "homes":
      return { homes: await homes(inputs) };
    case "add_alias":
      return addAlias(inputs, a["ref"] as string, a["alias"] as string, { link: a["link"] === true });
    case "rename_alias":
      return renameAlias(inputs, a["alias"] as string, a["to"] as string);
    case "remove_alias":
      return removeAlias(inputs, a["alias"] as string, { link: a["link"] === true });
    case "confirm_login":
      return confirmLogin(inputs, a["ref"] as string);
    case "usage":
      if (a["source"] !== undefined) {
        const reports = a["source"] as Record<string, UsageReport | null>;
        inputs.usageSource = ({ login: l }) => reports[l ? `${l.accountUuid}.${l.organizationUuid}` : ""] ?? null;
      }
      return a["resolve"] === true ? usageFor(inputs, await resolve(inputs, c.options ?? {})) : usage(inputs, await accountArg(inputs, a));
    case "live_sessions":
      return { sessions: await liveSessions(inputs, await accountArg(inputs, a), { records: a["records"] === true }) };
    case "handover_session":
      return handoverSession(inputs, a["id"] as string, a["from"] as string, a["to"] as string, {
        overwrite: a["overwrite"] === true,
        force: a["force"] === true,
        fastForward: a["fastForward"] === true,
      });
    case "plan_move":
      return planMove(inputs, a["ref"] as string, a["to"] as string);
    case "move_session":
      return moveSession(inputs, a["ref"] as string, a["to"] as string, { force: a["force"] === true });
    case "hops_of":
      return { hops: await hopsOf(inputs, a["ref"] as string) };
    case "ancestors":
      return { entries: await ancestors(inputs, a["ref"] as string) };
    case "parse_session_ref":
      return parseSessionRef(a["ref"] as string);
    case "format_session_ref":
      return { ref: formatSessionRef(a["account"] as string, a["sessionId"] as string) };
    case "locate_session":
      {
      // an item is a reference, or says which account object it stands for
      const items = a["accounts"] as (string | Record<string, unknown>)[] | undefined;
      const accounts: AccountArg[] | undefined = items && [];
      for (const x of items ?? []) accounts?.push(typeof x === "string" ? x : await accountArg(inputs, x));
      return { entries: await locateSession(inputs, a["id"] as string, accounts, { scan: a["scan"] !== false }) };
    }
    case "sessions_for_all":
      return { sessions: await sessionsForAll(inputs, a["cwd"] as string) };
    case "select_accounts":
      return { accounts: await selectAccounts(inputs, a["names"] as string[] | undefined, logins) };
    case "detect":
      return detect(inputs, logins);
    case "account_at":
      return accountAt(inputs, a["dir"] as string, logins);
    case "account_of_file": {
      const found = a["detected"] === true ? { detected: await detect(inputs, { logins: false }) } : {};
      return { account: await accountOfFile(inputs, a["path"] as string, { ...logins, ...found }) };
    }
    case "all_sessions":
      return allSessions(inputs);
    case "launch_env":
      return launchEnv(inputs, c.options ?? {});
    case "apply_env":
      return { env: applyEnv(a["env"] as Record<string, string>, a["change"] as LaunchEnv, c.platform) };
    case "config_dir_key":
      return { key: await configDirKey(inputs, a["dir"] as string) };
    case "publish_usage":
      return { path: await publishUsage(inputs, a["login"] as Login, a["report"] as UsageReport) };
    case "limit_from_usage":
      return { entries: limitFromUsage(a["usage"] as Usage | null, new Date(c.now)) };
    case "limit_from_status_line":
      return { entries: limitFromStatusLine(a["payload"], new Date(c.now)) };
    case "mark_limited":
      return a["resolve"] === true
        ? markLimitedFor(inputs, await resolve(inputs, c.options ?? {}), a["entry"] as LimitInput)
        : markLimited(inputs, await accountArg(inputs, a), a["entry"] as LimitInput);
    case "clear_limited":
      return clearLimited(inputs, await accountArg(inputs, a), a["window"] as string, (a["model"] as string | null | undefined) ?? null);
    case "available":
      return { available: await available(inputs, await accountArg(inputs, a), new Date(c.now), { model: (a["model"] as string | undefined) ?? null }) };
    case "pick":
      return { account: await pick(inputs, a["pool"] as string, new Date(c.now), { model: (a["model"] as string | undefined) ?? null }) };
    case "next":
      return {
        account: await next(inputs, a["pool"] as string, a["current"] as string, new Date(c.now), {
          model: (a["model"] as string | undefined) ?? null,
        }),
      };
    case "pick_from":
      return {
        account: await pickFrom(inputs, a["candidates"] as string[], new Date(c.now), { model: (a["model"] as string | undefined) ?? null }),
      };
    case "next_from":
      return {
        account: await nextFrom(inputs, a["candidates"] as string[], a["current"] as string, new Date(c.now), {
          model: (a["model"] as string | undefined) ?? null,
        }),
      };
    case "limits":
      return limits(inputs, await accountArg(inputs, a));
    case "available_at":
      return { availableAt: await availableAt(inputs, await accountArg(inputs, a), new Date(c.now), { model: (a["model"] as string | undefined) ?? null }) };
    case "pool_members":
      return { members: await poolMembers(inputs, a["pool"] as string) };
    case "find_session": {
      const on = a["on"] as string | Record<string, unknown> | undefined;
      const account = on === undefined ? {} : { on: typeof on === "string" ? on : await accountArg(inputs, on) };
      return findSession(inputs, a["id"] as string, { ...logins, ...account, lastOn: (a["lastOn"] as string | undefined) ?? null });
    }
    case "account_of_hook":
      return accountOfHook(inputs, a["payload"], logins);
    case "organizations_of": {
      const found = await findSession(inputs, a["ref"] as string, { logins: false });
      if (!found) throw new Error("no account has the session");
      const account = a["to"] !== undefined ? (a["to"] as string) : await accountArg(inputs, a);
      return organizationsOf(inputs, found.session, account);
    }
    case "account_of_process":
      return accountOfProcess(inputs, a["pid"] as number, logins);
    case "session_of_pid":
      return { sessionId: await sessionOfPid(inputs, await accountArg(inputs, a), a["pid"] as number) };
    case "os_dirs":
      return osDirs(inputs);
    case "project_slug":
      return { slug: projectSlug(a["cwd"] as string) };
    case "sessions_for":
      return sessionsFor(inputs, await accountArg(inputs, a), a["cwd"] as string);
    case "spec_file":
      return specFile(inputs, name);
    case "update_spec_file":
      return updateSpecFile(inputs, name, a["patch"] as Record<string, unknown>);
    case "claim":
      return claim(inputs, name, a["dir"] as string);
    case "unclaim":
      return unclaim(inputs, name, a["dir"] as string);
    case "slot":
      return slot(inputs);
    case "adopt":
      return adopt(inputs, name, { force: a["force"] === true, exemptPids: (a["exemptPids"] as number[] | undefined) ?? [] });
    case "activate":
      return activate(inputs, name, { force: a["force"] === true, exemptPids: (a["exemptPids"] as number[] | undefined) ?? [] });
    default:
      throw new Error(`operation not implemented in this library yet: ${c.op.name}`);
  }
}

async function main(): Promise<void> {
  const c = JSON.parse(readStdin()) as Case;
  const now = new Date(c.now);
  const fs = new FakeFs({
    platform: c.platform,
    caseInsensitive: c.caseInsensitive,
    now,
    entries: c.fs,
    roots: c.cwd === null ? [c.home] : [c.home, c.cwd],
  });
  const procs = c.processes ?? {};
  const processTable: ProcessTable = {
    lookup: async (pid) => {
      const p = procs[String(pid)];
      if (!p) return null;
      const info: ProcessInfo = {};
      if (p.lookupError === true) info.lookupError = true;
      if (p.procStart !== undefined) info.procStart = p.procStart;
      if (p.procStartFt !== undefined) info.procStartFt = p.procStartFt;
      return info;
    },
    environ: async (pid) => procs[String(pid)]?.env ?? null,
  };
  const inputs: Inputs = {
    env: c.env,
    cwd: c.cwd,
    home: c.home,
    platform: c.platform,
    fs,
    clock: { now: () => now },
    processTable,
    pidDomain: c.callerPidDomain ?? "host-1",
    canCreateSymlinks: c.options?.canCreateSymlinks ?? true,
    reserved: reservedFor(c),
    homeId: () => "h.0123456789ab",
    tempId: () => "1234.abcdef012345",
  };
  if (c.options?.userName !== undefined) inputs.userName = c.options.userName;

  const out: Record<string, unknown> = {};
  try {
    out["result"] = await run(c, inputs);
  } catch (e) {
    if (e instanceof MultiAccountError) out["error"] = { code: e.code, path: e.path, target: e.target, message: e.message };
    else throw e;
  }
  if (WRITE_OPS.has(c.op.name)) out["fs"] = fs.dump();
  process.stdout.write(`${JSON.stringify(out)}\n`);
}

main().catch((e: unknown) => {
  process.stderr.write(`${e instanceof Error ? (e.stack ?? e.message) : String(e)}\n`);
  process.exit(1);
});
