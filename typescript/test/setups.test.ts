// What the shared cases do not cover, on the real file system with a temporary HOME.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { chmod, lstat, mkdir, mkdtemp, readdir, readFile, readlink, realpath, rm, symlink, truncate, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, describe, test } from "node:test";
import { promisify } from "node:util";
import {
  accountAt,
  applyEnv,
  claim,
  configDirKey,
  credentials,
  detect,
  env,
  FakeFs,
  fromProcess,
  homes,
  identity,
  launchEnv,
  limits,
  list,
  liveSessions,
  locateSession,
  login,
  MultiAccountError,
  NodeFs,
  resolve,
  selectAccounts,
  sessionsFor,
  specFile,
  updateSpecFile,
  usage,
} from "../src/index.js";
import type { FakeEntry, Fs, Inputs, Platform, Warning } from "../src/index.js";

const posix = process.platform !== "win32";
// the host's own platform value: the paths of the temporary HOME are the host's
const host: Platform = process.platform === "win32" ? "win32" : process.platform === "darwin" ? "darwin" : "linux";
// permissions do not stop root
const modes = posix && process.getuid?.() !== 0;
const uuid = "11111111-1111-1111-1111-111111111111";
const signedIn = JSON.stringify({ oauthAccount: { accountUuid: uuid, organizationUuid: uuid } });
let root: string;
let n = 0;

before(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), "multi-account-setups-")));
});

after(async () => {
  await rm(root, { recursive: true, force: true });
});

async function newHome(): Promise<string> {
  const home = join(root, `h${n++}`);
  await mkdir(home);
  return home;
}

/** A named account that Claude Code has used. */
async function account(home: string, name: string): Promise<string> {
  const dir = join(home, `.claude-${name}`);
  await mkdir(dir);
  await writeFile(join(dir, ".claude.json"), signedIn);
  return dir;
}

function inputs(home: string, extra: Partial<Inputs> = {}): Inputs {
  return {
    env: {},
    cwd: home,
    home,
    platform: host,
    fs: new NodeFs({ caseInsensitive: host !== "linux" }),
    clock: { now: () => new Date("2026-12-01T00:00:00Z") },
    ...extra,
  };
}

const codes = (w: readonly Warning[]): string[] => w.map((x) => x.code);
const mkfifo = (p: string): Promise<unknown> => promisify(execFile)("mkfifo", [p]);

/** Every entry under `dir` with what a write would change. */
async function snapshot(dir: string): Promise<string[]> {
  const out: string[] = [];
  const walk = async (p: string): Promise<void> => {
    const st = await lstat(p);
    const what = st.isSymbolicLink() ? await readlink(p) : st.isFile() ? await readFile(p, "utf8") : "";
    out.push(`${p} ${st.mode} ${st.mtimeMs} ${what}`);
    if (st.isDirectory()) for (const c of (await readdir(p)).sort()) await walk(join(p, c));
  };
  await walk(dir);
  return out;
}

describe("applyEnv", () => {
  test("keeps what it does not change, and leaves its input as it was", () => {
    const before = { PATH: "/bin", ODD_ONE: "a=b\nc", EMPTY: "", __proto__x: "y", GONE: "1", UNDEF: undefined };
    const after = applyEnv(before, { set: { CLAUDE_CONFIG_DIR: "/x" }, unset: ["GONE", "NOT_THERE"] }, "linux");
    assert.deepEqual(after, { PATH: "/bin", ODD_ONE: "a=b\nc", EMPTY: "", __proto__x: "y", CLAUDE_CONFIG_DIR: "/x" });
    assert.equal(before.GONE, "1");
    assert.ok(!("CLAUDE_CONFIG_DIR" in before));
  });

  test("compares names without case on Windows only, and set wins over unset", () => {
    const env = { claude_config_dir: "old", "=C:": "C:\\x", Path: "p" };
    const change = { set: { CLAUDE_CONFIG_DIR: "new" }, unset: ["PATH", "CLAUDE_CONFIG_DIR"] };
    assert.deepEqual(applyEnv(env, change, "win32"), { "=C:": "C:\\x", CLAUDE_CONFIG_DIR: "new" });
    assert.deepEqual(applyEnv(env, change, "linux"), { ...env, CLAUDE_CONFIG_DIR: "new" });
  });

  test("takes process.env, and the result works with execFile", async () => {
    const env = applyEnv(process.env, { set: { MARK: "here" }, unset: ["HOME"] });
    const { stdout } = await promisify(execFile)(process.execPath, ["-e", "console.log(process.env.MARK)"], { env });
    assert.equal(stdout.trim(), "here");
  });
});

describe("a standard setup", () => {
  test("needs fromProcess, detect, launchEnv and applyEnv", { skip: !posix }, async () => {
    const home = await newHome();
    await mkdir(join(home, ".claude"));
    const inp = fromProcess({ home, env: { PATH: "/bin" }, cwd: home });
    const claude = await detect(inp);
    assert.deepEqual(claude.accounts.map((a) => a.name), ["default"]);
    assert.equal(claude.complete, true);
    assert.equal(claude.current?.configDir, join(home, ".claude"));
    const change = await launchEnv(inp);
    assert.deepEqual(applyEnv(inp.env, change), { PATH: "/bin" });
  });

  test("a machine without Claude Code is CLAUDE_NOT_FOUND", async () => {
    const home = await newHome();
    await assert.rejects(detect(inputs(home)), { code: "CLAUDE_NOT_FOUND", path: join(home, ".claude") });
    assert.equal((await launchEnv(inputs(home))).account, "default");
  });
});

describe("warnings", () => {
  test("those without a path come first, the others by path and then code", { skip: !posix }, async () => {
    const home = await newHome();
    const work = await account(home, "account");
    await writeFile(join(work, "settings.json"), JSON.stringify({ env: { CLAUDE_CONFIG_DIR: "/elsewhere" } }));
    await writeFile(join(home, ".claude-zz"), "");
    await writeFile(join(home, ".claude-aa"), "");
    await account(home, "b.bak");
    const listed = await list(inputs(home));
    assert.deepEqual(
      listed.warnings.map((w) => [w.code, w.path]),
      [
        ["NOT_A_DIRECTORY", join(home, ".claude-aa")],
        ["NAME_NOT_USABLE", join(home, ".claude-b.bak")],
        ["NOT_A_DIRECTORY", join(home, ".claude-zz")],
      ],
    );
    // RESERVED_NAME has no path, so it is before the one that has
    assert.deepEqual(codes(listed.accounts[0]!.warnings), ["RESERVED_NAME", "CONFIG_DIR_REDIRECTED"]);
    const r = await resolve(inputs(home, { env: { CLAUDE_CODE_MULTI_ACCOUNT: "account", CLAUDE_CONFIG_DIR: "" } }));
    assert.deepEqual(codes(r.warnings), ["EMPTY_ENV", "RESERVED_NAME", "ENV_NOT_APPLIED", "CONFIG_DIR_REDIRECTED"]);
  });
});

describe("login warnings", () => {
  test("carry the spec file, or the global config that was read, also for a later marker entry", async () => {
    const home = await newHome();
    const other = "22222222-2222-2222-2222-222222222222";
    const meant = JSON.stringify({ version: 1, login: { accountUuid: other, organizationUuid: other } });
    await account(home, "work");
    const wrong = await account(home, "wrong");
    const odd = await account(home, "odd");
    for (const dir of [wrong, odd]) await writeFile(join(dir, ".claude-code-multi-account.json"), meant);
    await writeFile(join(odd, ".claude.json"), "not json");
    const project = join(home, "project");
    await mkdir(project);
    await writeFile(join(project, ".claude-code-multi-account"), "work,wrong,odd\n");
    const spec = (dir: string): string => join(dir, ".claude-code-multi-account.json");
    const logins = (w: readonly Warning[]): unknown[] => w.filter((x) => x.code.startsWith("LOGIN_")).map((x) => [x.code, x.path]);
    const inp = inputs(home, { cwd: project });
    // by path
    assert.deepEqual(logins((await resolve(inp, { ceilingDirs: [home] })).warnings), [
      ["LOGIN_UNKNOWN", join(odd, ".claude.json")],
      ["LOGIN_MISMATCH", spec(wrong)],
    ]);
    for (const env of [{ CLAUDE_CODE_MULTI_ACCOUNT: "wrong" }, { CLAUDE_CONFIG_DIR: wrong }]) {
      const at = inputs(home, { env });
      assert.deepEqual(logins((await resolve(at)).warnings), [["LOGIN_MISMATCH", spec(wrong)]]);
      assert.deepEqual(logins((await launchEnv(at)).warnings), [["LOGIN_MISMATCH", spec(wrong)]]);
    }
  });
});

describe("files read as JSON", () => {
  const limit = 64 * 1024 * 1024;

  /** Valid JSON of exactly `size` bytes. */
  const padded = async (path: string, json: string, size: number): Promise<void> => {
    await writeFile(path, Buffer.concat([Buffer.from(json), Buffer.alloc(size - json.length, " ")]));
  };

  test("are read up to 64 MiB and no further", async () => {
    const home = await newHome();
    const work = await account(home, "work");
    const config = join(work, ".claude.json");
    await padded(config, signedIn, limit);
    assert.equal((await login(inputs(home), "work"))?.accountUuid, uuid);
    await padded(config, signedIn, limit + 1);
    assert.equal(await login(inputs(home), "work"), null);

    const spec = join(work, ".claude-code-multi-account.json");
    await padded(spec, '{"version":1}', limit + 1);
    await assert.rejects(specFile(inputs(home), "work"), { code: "SPEC_FILE_INVALID", path: spec });
    if (posix) {
      // sparse there, two real gigabytes on NTFS
      await truncate(spec, 2 ** 31);
      await assert.rejects(specFile(inputs(home), "work"), { code: "SPEC_FILE_INVALID" });
    }
    await rm(spec);
  });

  test("are never written longer", async () => {
    const home = await newHome();
    const work = await account(home, "work");
    const spec = join(work, ".claude-code-multi-account.json");
    await assert.rejects(updateSpecFile(inputs(home), "work", { label: "x".repeat(limit) }), { code: "INVALID_ENTRY" });
    await assert.rejects(lstat(spec), { code: "ENOENT" });
    await updateSpecFile(inputs(home), "work", { label: "x".repeat(limit - 60) });
    await assert.rejects(claim(inputs(home), "work", join(home, "d".repeat(100))), { code: "INVALID_ENTRY" });
    assert.ok((await lstat(spec)).size <= limit);
  });
});

describe("what cannot be looked into or listed", () => {
  test("a directory without permissions is unavailable", { skip: !modes }, async () => {
    const home = await newHome();
    await account(home, "work");
    const shut = await account(home, "shut");
    await chmod(shut, 0o000);
    try {
      const d = await detect(inputs(home));
      assert.deepEqual(d.accounts.map((a) => a.name), ["work"]);
      assert.deepEqual(d.unavailable.map((a) => [a.name, a.state, a.key]), [["shut", "unreadable", shut]]);
      assert.equal(d.complete, false);
      assert.deepEqual(codes((await launchEnv(inputs(home))).warnings), ["DEFAULT_UNUSED", "ACCOUNT_UNAVAILABLE"]);
      assert.equal((await accountAt(inputs(home), shut)).name, "shut");
      assert.equal(await configDirKey(inputs(home), join(shut, "below")), join(shut, "below"));
    } finally {
      await chmod(shut, 0o700);
    }
  });

  test("a home directory that cannot be listed", { skip: !modes }, async () => {
    const home = await newHome();
    await mkdir(join(home, ".claude"));
    await account(home, "work");
    await chmod(home, 0o300);
    try {
      const d = await detect(inputs(home));
      assert.deepEqual(d.accounts.map((a) => a.name), ["default"]);
      assert.equal(d.complete, false);
      assert.deepEqual(d.warnings.map((w) => [w.code, w.path]), [["LISTING_FAILED", home]]);
      assert.deepEqual(codes((await list(inputs(home))).warnings), ["LISTING_FAILED"]);
      await assert.rejects(launchEnv(inputs(home)), { code: "IO_ERROR", path: home });
      await assert.rejects(launchEnv(inputs(home, { cwd: null })), { code: "IO_ERROR", path: home });
      await assert.rejects(homes(inputs(home)), { code: "IO_ERROR", path: home });
      await assert.rejects(selectAccounts(inputs(home)), { code: "IO_ERROR", path: home });
      assert.equal((await resolve(inputs(home))).account, "default");
      assert.equal((await launchEnv(inputs(home, { env: { CLAUDE_CONFIG_DIR: join(home, ".claude-work") } }))).account, null);
    } finally {
      await chmod(home, 0o700);
    }
  });
});

describe("a directory behind a link that leads nowhere", () => {
  test("counts as one that cannot be listed", { skip: !posix }, async () => {
    const home = await newHome();
    await mkdir(join(home, ".claude"));
    const data = join(home, ".local", "share", "claude-code-multi-account");
    await mkdir(join(home, ".local", "share"), { recursive: true });
    await symlink(join(home, "not-mounted"), data);
    const inp = inputs(home, { platform: "linux" });
    const d = await detect(inp);
    assert.equal(d.complete, false);
    assert.deepEqual(d.warnings.map((w) => [w.code, w.path]), [["LISTING_FAILED", join(data, "homes")]]);
    await assert.rejects(homes(inp), { code: "IO_ERROR", path: join(data, "homes") });
    await assert.rejects(env(inp, "h.000000000000"), { code: "IO_ERROR", path: join(data, "homes") });
    // the message names the link that is in the way
    await assert.rejects(homes(inp), (e: Error) => e.message.includes(`the link ${data} on the way`));
  });
});

describe("a deleted working directory", () => {
  test("fromProcess says it is gone, and nothing is guessed", { skip: !posix }, async () => {
    const home = await newHome();
    await account(home, "work");
    const gone = join(root, "gone");
    await mkdir(gone);
    const back = process.cwd();
    process.chdir(gone);
    try {
      await rm(gone, { recursive: true });
      const inp = fromProcess({ home, env: {} });
      assert.equal(inp.cwd, null);
      // one account: nothing to mistake it for
      assert.deepEqual(codes((await resolve(inp)).warnings), ["CWD_UNAVAILABLE"]);
      await account(home, "other");
      await assert.rejects(launchEnv(inp), { code: "CWD_UNAVAILABLE" });
      assert.equal((await detect(inp)).accounts.length, 2);
    } finally {
      process.chdir(back);
    }
  });
});

describe("special files", () => {
  test("a FIFO in the place of any file blocks nothing", { skip: !posix, timeout: 20_000 }, async () => {
    const home = await newHome();
    const work = await account(home, "work");
    const fifo = await account(home, "fifo");
    await rm(join(fifo, ".claude.json"));
    for (const f of [".claude.json", ".config.json", "settings.json", ".credentials.json", ".claude-code-multi-account-state.json"]) {
      await mkfifo(join(fifo, f));
    }
    await mkdir(join(fifo, "sessions"));
    await mkfifo(join(fifo, "sessions", "7.json"));
    await mkdir(join(fifo, "projects", "p"), { recursive: true });
    await mkfifo(join(fifo, "projects", "p", "abc.jsonl"));
    await mkfifo(join(work, "settings.json"));
    await mkfifo(join(home, ".claude.json"));
    await mkfifo(join(home, ".claude-pipe"));
    if (process.platform === "linux") await mkfifo(join(home, ".claude-Pipe"));
    const inp = inputs(home, { env: { CLAUDE_CONFIG_DIR: fifo } });
    await detect(inp);
    await list(inp);
    await homes(inp);
    await resolve(inp);
    await launchEnv(inp);
    await selectAccounts(inp);
    await accountAt(inp, fifo);
    await env(inp, "work");
    for (const a of [await accountAt(inp, fifo), "work"]) {
      assert.deepEqual(await liveSessions(inp, a), []);
      await limits(inp, a);
      await usage(inp, a);
      await identity(inp, a);
      assert.equal(await credentials(inp, a), null);
      await sessionsFor(inp, a, home);
    }
    assert.deepEqual(await locateSession(inp, "abc"), []);
    await mkfifo(join(home, ".claude-code-multi-account"));
    // a ceiling, so that no git working tree above the temporary directory counts
    await assert.rejects(resolve(inputs(home), { ceilingDirs: [home] }), MultiAccountError);
  });

  test("a spec file that is a FIFO is invalid, not a hang", { skip: !posix, timeout: 5_000 }, async () => {
    const home = await newHome();
    const work = await account(home, "work");
    await mkfifo(join(work, ".claude-code-multi-account.json"));
    await assert.rejects(resolve(inputs(home), { ceilingDirs: [home] }), { code: "SPEC_FILE_INVALID" });
    assert.equal((await detect(inputs(home))).accounts.length, 1);
  });
});

describe("keys", () => {
  test("follow links as far as they lead", { skip: !posix }, async () => {
    const home = await newHome();
    await mkdir(join(home, "real", "dir"), { recursive: true });
    await symlink(join(home, "real"), join(home, "up"));
    await symlink("up/dir", join(home, "rel"));
    await symlink(join(home, "up", "drive", "claude"), join(home, "unmounted"));
    await symlink("loop", join(home, "loop"));
    await symlink("b", join(home, "a"));
    await symlink("a/x", join(home, "b"));
    const key = (p: string): Promise<string> => configDirKey(inputs(home), p);
    assert.equal(await key(join(home, "rel") + "/"), join(home, "real", "dir"));
    assert.equal(await key(join(home, "unmounted")), join(home, "real", "drive", "claude"));
    assert.equal(await key(join(home, "unmounted", "sub")), join(home, "real", "drive", "claude", "sub"));
    assert.equal(await key(join(home, "up", "nope", "deeper")), join(home, "real", "nope", "deeper"));
    assert.equal(await key(join(home, "loop")), join(home, "loop"));
    await key(join(home, "a"));
    assert.equal(await key("/"), "/");
    await assert.rejects(key("relative"), { code: "INVALID_ENTRY" });
  });

  test("an account keeps its key while its drive is not there", { skip: !posix }, async () => {
    const home = await newHome();
    await mkdir(join(home, "drive"));
    await writeFile(join(home, "drive", ".claude.json"), signedIn);
    await symlink(join(home, "drive"), join(home, ".claude-usb"));
    const key = (await detect(inputs(home))).accounts[0]!.key;
    await rm(join(home, "drive"), { recursive: true });
    const d = await detect(inputs(home));
    assert.deepEqual(d.unavailable.map((a) => [a.state, a.key]), [["dangling", key]]);
  });
});

describe("accounts as arguments", () => {
  test("a custom directory has data but no name", async () => {
    const home = await newHome();
    const dir = join(home, "own");
    await mkdir(dir);
    await writeFile(join(dir, ".claude.json"), signedIn);
    const own = await accountAt(inputs(home), dir);
    assert.equal(own.kind, "custom");
    assert.equal(own.name, null);
    assert.equal((await login(inputs(home), own))?.accountUuid, uuid);
    assert.equal((await login(inputs(home), null)), null);
    await assert.rejects(limits(inputs(home), null), { code: "ACCOUNT_NOT_FOUND" });
    await assert.rejects(accountAt(inputs(home), "own"), { code: "INVALID_ENTRY" });
  });
});

describe("reading", () => {
  test("writes nothing", async () => {
    const home = await newHome();
    const work = await account(home, "work");
    await account(home, "other");
    await writeFile(join(work, ".claude-code-multi-account.json"), JSON.stringify({ version: 1, directories: [home], pool: "p" }));
    await mkdir(join(work, "projects", "p"), { recursive: true });
    await writeFile(join(work, "projects", "p", "abc.jsonl"), "{}\n");
    await writeFile(join(home, ".claude.json"), signedIn); // default is used, and ~/.claude is not there
    const before = await snapshot(home);
    const inp = inputs(home);
    await detect(inp);
    await list(inp);
    await homes(inp);
    await resolve(inp);
    await launchEnv(inp);
    await selectAccounts(inp);
    await accountAt(inp, work);
    await configDirKey(inp, work);
    await env(inp, "work");
    for (const a of ["work", "default", await accountAt(inp, work)]) {
      await limits(inp, a);
      await usage(inp, a);
      await login(inp, a);
      await liveSessions(inp, a);
      await sessionsFor(inp, a, home);
    }
    await specFile(inp, "default");
    await locateSession(inp, "abc");
    assert.deepEqual(await snapshot(home), before);
  });
});

describe("many entries", () => {
  test("take time in proportion to their number", { timeout: 120_000 }, async () => {
    const time = async (count: number): Promise<number> => {
      const entries: Record<string, FakeEntry> = { "/h/.claude": { type: "dir" } };
      for (let i = 0; i < count; i++) {
        entries[`/h/.claude-a${i}/.claude.json`] = { type: "file", content: signedIn };
        entries[`/h/.claude-B.${i}/.claude.json`] = { type: "file", content: signedIn };
        entries[`/h/other${i}`] = { type: "file" };
        entries[`/h/.local/share/claude-code-multi-account/homes/h.${i.toString(16).padStart(12, "0")}`] = { type: "dir" };
      }
      const fs = new FakeFs({ platform: "linux", now: new Date(0), entries });
      const inp: Inputs = { env: {}, cwd: "/h", home: "/h", platform: "linux", fs };
      const start = performance.now();
      const d = await detect(inp);
      assert.equal(d.accounts.length, 2 * count + 1);
      await list(inp);
      await launchEnv(inp);
      return performance.now() - start;
    };
    await time(500); // warm up
    const [small, large] = [await time(1000), await time(8000)];
    assert.ok(large < small * 24, `1000 took ${small} ms and 8000 took ${large} ms`);
  });
});

/** A machine made of `entries` below the home `/h`, the same on every host. */
function fake(entries: Record<string, FakeEntry>, extra: Partial<Inputs> = {}): Inputs {
  const fs = new FakeFs({ platform: "linux", now: new Date(0), entries });
  return { env: {}, cwd: "/h", home: "/h", platform: "linux", fs, clock: { now: () => new Date("2026-12-01T00:00:00Z") }, ...extra };
}

const used = (dir: string): Record<string, FakeEntry> => ({ [`${dir}/.claude.json`]: { type: "file", content: signedIn } });
const paths = (w: readonly Warning[]): unknown[] => w.map((x) => [x.code, x.path]);

describe("rules that nothing else covers", () => {
  const settings = (to: string): FakeEntry => ({ type: "file", content: JSON.stringify({ env: { CLAUDE_CONFIG_DIR: to } }) });

  test("detect and launchEnv order their warnings by path, then code", async () => {
    const inp = fake(
      {
        ...used("/h/.claude-work"),
        "/h/.claude-zz": { type: "file" },
        "/h/.claude-aa": { type: "file" },
        "/h/.claude-work/settings.json": settings("/elsewhere"),
      },
      { env: { CLAUDE_CONFIG_DIR: "/nowhere", CLAUDE_CODE_MULTI_ACCOUNT: "work" } },
    );
    assert.deepEqual(paths((await detect(inp)).warnings), [
      ["NOT_A_DIRECTORY", "/h/.claude-aa"],
      ["CONFIG_DIR_REDIRECTED", "/h/.claude-work/settings.json"],
      ["NOT_A_DIRECTORY", "/h/.claude-zz"],
      ["CONFIG_DIR_MISSING", "/nowhere"],
    ]);
    const launched = await launchEnv({ ...inp, env: { CLAUDE_CODE_MULTI_ACCOUNT: "work" } });
    assert.deepEqual(codes(launched.warnings), ["CONFIG_DIR_REDIRECTED"]);
    const nothing = await launchEnv(
      fake({ ...used("/h/.claude-work"), "/h/.claude-b": { type: "symlink", target: "/gone" }, "/h/.claude-a": { type: "symlink", target: "/gone" } }),
    );
    assert.deepEqual(paths(nothing.warnings), [
      ["DEFAULT_UNUSED", undefined],
      ["ACCOUNT_UNAVAILABLE", "/h/.claude-a"],
      ["ACCOUNT_UNAVAILABLE", "/h/.claude-b"],
    ]);
  });

  test("launchEnv names ~/.claude when default cannot be looked into", async () => {
    const launched = await launchEnv(fake({ "/h/.claude": { type: "symlink", target: "/gone" }, "/h/.claude.json": { type: "file", content: "{}" }, ...used("/h/.claude-work") }));
    assert.deepEqual(paths(launched.warnings), [["ACCOUNT_UNAVAILABLE", "/h/.claude"]]);
  });

  test("detect started on a directory that is unavailable", async () => {
    const inp = fake({ "/h/.claude-work": { type: "dir", unreadable: true }, ...used("/h/.claude-other") }, { env: { CLAUDE_CONFIG_DIR: "/h/.claude-work" } });
    const d = await detect(inp);
    assert.deepEqual(d.accounts.map((a) => a.name), ["other"]);
    assert.deepEqual(d.unavailable.map((a) => a.name), ["work"]);
    assert.equal(d.current?.name, "work");
    assert.equal(d.current?.key, d.unavailable[0]?.key);
  });

  test("CONFIG_DIR_REDIRECTED with a relative value", async () => {
    const d = await detect(fake({ ...used("/h/.claude-work"), "/h/.claude-work/settings.json": settings(".") }));
    assert.deepEqual(d.warnings.map((w) => [w.code, w.target]), [["CONFIG_DIR_REDIRECTED", "."]]);
  });

  test("liveSessions of no account", async () => {
    await assert.rejects(liveSessions(fake({}), null), { code: "ACCOUNT_NOT_FOUND" });
  });

  test("usageSource is given the name from a resolution", async () => {
    const asked: (string | null)[] = [];
    const inp = fake(used("/h/.claude-work"), {
      env: { CLAUDE_CODE_MULTI_ACCOUNT: "work" },
      usageSource: ({ account }) => {
        asked.push(account);
        return null;
      },
    });
    await usage(inp, await resolve(inp));
    await usage(inp, await accountAt(inp, "/h/.claude-work"));
    assert.deepEqual(asked, ["work", "work"]);
  });

  test("a home directory that is a file", async () => {
    const inp = fake({ "/h": { type: "file" } });
    await assert.rejects(detect(inp), { code: "IO_ERROR", path: "/h" });
    await assert.rejects(launchEnv(inp), { code: "IO_ERROR", path: "/h" });
  });

  test("IO_ERROR says why a directory cannot be listed", async () => {
    await assert.rejects(homes(fake({ "/h": { type: "dir", unlistable: true } })), { code: "IO_ERROR", message: /EACCES/ });
  });

  test("a file that becomes a FIFO between stat and open blocks nothing", { skip: !posix, timeout: 5_000 }, async () => {
    const home = await newHome();
    const config = join(await account(home, "work"), ".claude.json");
    const real = new NodeFs();
    let swapped = false;
    const fs: Fs = new Proxy(real, {
      get(target, key) {
        if (key === "open") {
          return async (...args: Parameters<Fs["open"]>) => {
            if (args[0] === config && !swapped) {
              swapped = true;
              await rm(config);
              await mkfifo(config);
            }
            return target.open(...args);
          };
        }
        const v = Reflect.get(target, key) as unknown;
        return typeof v === "function" ? (v.bind(target) as unknown) : v;
      },
    });
    assert.equal(await login(inputs(home, { fs }), "work"), null);
    assert.ok(swapped);
  });
});
