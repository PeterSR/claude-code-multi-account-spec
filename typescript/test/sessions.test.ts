// What the suite cannot show with its file system in memory: a real process and its environment, the errors of a real
// disk, and transcripts that are read in pieces.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import type { ChildProcess } from "node:child_process";
import { chmod, mkdir, mkdtemp, readFile, readlink, realpath, rename, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";
import {
  accountAt,
  accountOfHook,
  accountOfProcess,
  detect,
  findSession,
  fromProcess,
  launchEnv,
  NodeFs,
  NodeProcessTable,
  organizationsOf,
  parseSessionRef,
  projectSlug,
  selectAccounts,
} from "../src/index.js";
import type { Fs, FsHandle, Inputs, MultiAccountError, OpenFlag } from "../src/index.js";
import { parseEnviron } from "../src/process.js";

const linux = { skip: process.platform !== "linux" && "needs /proc" };
const posix = { skip: process.platform === "win32" && "needs links and modes of POSIX" };
const unprivileged = { skip: (process.platform === "win32" || process.getuid?.() === 0) && "needs modes that hold for this user" };

const ORG = "99999999-9999-4999-8999-999999999999";
const OTHER = "88888888-8888-4888-8888-888888888888";

let home: string;
let project: string;
const children: ChildProcess[] = [];

beforeEach(async () => {
  home = await realpath(await mkdtemp(join(tmpdir(), "ccma-sessions-")));
  project = join(home, "blåbær");
  await mkdir(project);
  await mkdir(join(home, ".claude"));
  await mkdir(join(home, ".claude-work"));
  await writeFile(join(home, ".claude-work", ".claude.json"), JSON.stringify({ oauthAccount: { organizationUuid: ORG, organizationName: "Blåbær" } }));
});

afterEach(async () => {
  for (const child of children.splice(0)) await stop(child);
  await chmod(join(home, "closed"), 0o700).catch(() => {});
  await rm(home, { recursive: true, force: true });
});

const inputsOf = (more: Partial<Inputs> = {}): Inputs => fromProcess({ home, cwd: home, env: { HOME: home }, ...more });

/** A process of its own with exactly this environment, as a tool sees a Claude Code that somebody started. */
async function start(env: Record<string, string>): Promise<ChildProcess> {
  const child = spawn("/bin/sleep", ["60"], { env, stdio: "ignore" });
  children.push(child);
  await new Promise((resolve, reject) => child.once("spawn", resolve).once("error", reject));
  return child;
}

async function stop(child: ChildProcess): Promise<void> {
  if (child.exitCode !== null || child.signalCode !== null) return;
  const gone = new Promise((resolve) => child.once("exit", resolve));
  child.kill("SIGKILL");
  await gone;
}

async function record(configDir: string, pid: number, sessionId: string, procStart?: string): Promise<void> {
  const marker = procStart ?? (await new NodeProcessTable().lookup(pid))?.procStart;
  await mkdir(join(configDir, "sessions"), { recursive: true });
  await writeFile(join(configDir, "sessions", `${pid}.json`), JSON.stringify({ sessionId, procStart: marker, pidDomain: inputsOf().pidDomain }));
}

async function transcript(configDir: string, id: string, lines: unknown[], end = "\n"): Promise<string> {
  const folder = join(configDir, "projects", projectSlug(project));
  await mkdir(folder, { recursive: true });
  const path = join(folder, `${id}.jsonl`);
  await writeFile(path, lines.map((line) => (typeof line === "string" ? line : JSON.stringify(line))).join("\n") + end);
  return path;
}

/** `NodeFs`, with reads in pieces of at most `size` bytes, a count of them, and what `before` says of each open. */
function pieces(size: number, before: (path: string) => Promise<void> = async () => {}): { fs: Fs; read: () => number } {
  const real = new NodeFs();
  let total = 0;
  const fs: Fs = Object.assign(new NodeFs(), {
    open: async (path: string, flags: readonly OpenFlag[], mode?: number): Promise<FsHandle> => {
      await before(path);
      const h = await real.open(path, flags, mode);
      return {
        read: async (cap: number) => {
          const piece = await h.read(Math.min(cap, size));
          total += piece.length;
          return piece;
        },
        write: (data: Uint8Array) => h.write(data),
        sync: () => h.sync(),
        close: () => h.close(),
      };
    },
  });
  return { fs, read: () => total };
}

const code = (want: string, path?: string) => (e: MultiAccountError) => {
  assert.equal(e.code, want, e.message);
  if (path !== undefined) assert.equal(e.path, path);
  return true;
};

describe("parseEnviron", () => {
  test("takes what has a name, and nothing when a name has two values", () => {
    assert.deepEqual(parseEnviron("A=1\0B=x=y\0A=1\0junk\0=x\0C=\0"), { A: "1", B: "x=y", C: "" });
    assert.equal(parseEnviron("A=1\0A=2\0"), null);
    assert.equal(parseEnviron(""), null);
    assert.equal(Object.hasOwn(parseEnviron("__proto__=1\0") ?? {}, "__proto__"), true);
  });
});

describe("accountOfProcess with a real process", linux, () => {
  test("its environment says which account, until it ends", async () => {
    const work = join(home, ".claude-work");
    for (const [env, want] of [
      [{ HOME: home }, "default"],
      [{ HOME: home, CLAUDE_CONFIG_DIR: work }, "work"],
      [{ HOME: "/" }, "other_environment"],
      [{ HOME: "" }, "other_environment"],
      [{}, "no_record"],
    ] as const) {
      const child = await start({ ...env });
      const found = await accountOfProcess(inputsOf(), child.pid as number);
      assert.equal(found.account?.name ?? found.reason, want, JSON.stringify(env));
      assert.equal(found.sessionId, null);
      await stop(child);
      assert.equal((await accountOfProcess(inputsOf(), child.pid as number)).reason, "no_process");
    }
  });

  test("the record has to agree with the environment, and counts without one", async () => {
    const work = join(home, ".claude-work");
    const plain = await start({ HOME: home });
    await record(work, plain.pid as number, "s1");
    const elsewhere = await accountOfProcess(inputsOf(), plain.pid as number);
    assert.deepEqual([elsewhere.account, elsewhere.reason, elsewhere.recordedIn?.name, elsewhere.sessionId], [null, "switched", "work", "s1"]);

    const bare = await start({});
    await record(work, bare.pid as number, "s2");
    const found = await accountOfProcess(inputsOf(), bare.pid as number);
    assert.deepEqual([found.account?.name, found.sessionId, found.record?.["sessionId"], found.recordedIn], ["work", "s2", "s2", null]);

    // a record of an older process with the same number is no record
    await record(work, bare.pid as number, "s3", "1");
    assert.equal((await accountOfProcess(inputsOf(), bare.pid as number)).reason, "no_record");
  });

  test("overriddenBy is about the process", async () => {
    const env = { HOME: home, CLAUDE_SECURESTORAGE_CONFIG_DIR: join(home, ".claude-work"), ANTHROPIC_API_KEY: "k" };
    const child = await start(env);
    const found = await accountOfProcess(inputsOf(), child.pid as number);
    assert.deepEqual(found.account?.overriddenBy, ["ANTHROPIC_API_KEY", "CLAUDE_SECURESTORAGE_CONFIG_DIR"]);
    assert.equal((await accountOfProcess(inputsOf(), child.pid as number, { logins: false })).account?.overriddenBy, null);
  });

  test("another process with the number at the end is no process", async () => {
    const child = await start({ HOME: home });
    const real = new NodeProcessTable();
    let looks = 0;
    const processTable = {
      lookup: async () => ({ procStart: String(++looks) }),
      environ: (pid: number) => real.environ(pid),
    };
    assert.equal((await accountOfProcess(inputsOf({ processTable }), child.pid as number)).reason, "no_process");
    assert.equal(looks, 2);
  });

  test("a variable that is there twice with two values is not gone by", async () => {
    const work = join(home, ".claude-work");
    for (const [second, want] of [
      [work, "work"],
      [home, "no_record"],
    ] as const) {
      // a key with `=` in it is how one variable gets into the environment a second time
      const twice = second === work ? {} : { [`CLAUDE_CONFIG_DIR=${second.slice(0, 1)}`]: second.slice(1) };
      const child = await start({ HOME: home, CLAUDE_CONFIG_DIR: work, ...twice });
      const found = await accountOfProcess(inputsOf(), child.pid as number);
      assert.equal(found.account?.name ?? found.reason, want, second);
    }
  });
});

// A process in a chroot has the namespaces of the caller, and its paths mean something else.
describe("accountOfProcess with a process in a chroot", linux, () => {
  // `/usr` has a bin and libraries of its own on most systems
  for (const [root, want] of [
    ["/", "default"],
    ["/usr", "no_record"],
  ] as const) {
    test(`with the root ${root}`, async (t) => {
      const args = ["--user", "--map-root-user", `--root=${root}`, "/bin/sleep", "60"];
      const child = spawn("/usr/bin/unshare", args, { env: { HOME: home }, stdio: "ignore" });
      children.push(child);
      let ready = false;
      for (let wait = 0; wait < 200 && !ready && child.exitCode === null; wait++) {
        const proc = `/proc/${child.pid}`;
        const [at, command] = await Promise.all([readlink(`${proc}/root`), readFile(`${proc}/comm`, "utf8")]).catch(() => ["", ""]);
        ready = at === root && command === "sleep\n";
        if (!ready) await new Promise((resolve) => setTimeout(resolve, 10));
      }
      if (!ready) return t.skip(`no program runs with the root ${root} here`);
      const found = await accountOfProcess(inputsOf(), child.pid as number);
      assert.equal(found.account?.name ?? found.reason, want);
    });
  }
});

describe("findSession on a real disk", () => {
  test("lines and characters that are split between two pieces are read whole", async () => {
    const long = JSON.stringify({ type: "credential_org", organizationUuid: OTHER, pad: "x".repeat(65536) });
    await transcript(join(home, ".claude"), "s1", [
      long,
      { type: "user", cwd: project },
      { type: "session-owner", organizationUuid: ORG },
    ]);
    for (const size of [1, 7, 65536]) {
      const { fs } = pieces(size);
      const found = await findSession(inputsOf({ fs }), "s1");
      assert.ok(found);
      assert.equal(found.session.cwd, project, String(size));
      const orgs = await organizationsOf(inputsOf({ fs }), found.session, "work");
      const named = { uuid: ORG, name: "Blåbær" };
      // the session is in `default`, so another account has no way to resume it
      assert.deepEqual(orgs, { ask: false, crosses: false, reason: null, from: [named], to: named, resume: null });
    }
  });

  test("a last line without a newline counts only against false", async () => {
    await transcript(join(home, ".claude"), "s1", [{ type: "session-owner", organizationUuid: ORG }, { type: "credential_org" }], "");
    const found = await findSession(inputsOf(), "s1");
    assert.ok(found);
    assert.equal((await organizationsOf(inputsOf(), found.session, "work")).crosses, "unknown");
  });

  test("the transcript is read no further than the line that names the directory", async () => {
    await transcript(join(home, ".claude"), "s1", [{ cwd: project }, ...Array.from({ length: 4000 }, () => ({ pad: "x".repeat(1000) }))]);
    const { fs, read } = pieces(65536);
    assert.equal((await findSession(inputsOf({ fs }), "s1"))?.session.cwd, project);
    assert.ok(read() <= 128 * 1024, String(read()));
  });

  test("a transcript that goes away meanwhile has no directory, and is an error for the organizations", async () => {
    const path = await transcript(join(home, ".claude"), "s1", [{ cwd: project }]);
    const before = async (opened: string): Promise<void> => {
      if (opened === path) await rm(path, { force: true });
    };
    const found = await findSession(inputsOf({ fs: pieces(65536, before).fs }), "s1");
    assert.ok(found);
    assert.equal(found.session.cwd, null);
    await assert.rejects(organizationsOf(inputsOf(), found.session, "work"), code("IO_ERROR", path));
  });

  test("gone, a loop and a closed parent", posix, async () => {
    await symlink(join(home, "deleted"), join(home, ".claude-old"));
    await symlink(join(home, ".claude-loop"), join(home, ".claude-loop"));
    await symlink("/mnt/ccma-no-such-drive", join(home, ".claude-usb"));
    for (const [name, state] of [
      ["old", "gone"],
      ["loop", "unreadable"],
      ["usb", "unreadable"],
    ] as const) {
      assert.equal((await accountAt(inputsOf(), join(home, `.claude-${name}`))).state, state, name);
    }
  });

  test("what cannot be read is not taken for missing", unprivileged, async () => {
    const closed = join(home, "closed");
    await transcript(join(home, ".claude"), "s1", [{ cwd: project }]);
    await mkdir(closed);
    await symlink(join(closed, "projects"), join(home, ".claude-work", "projects"));
    await chmod(closed, 0o000);
    const projects = join(home, ".claude-work", "projects");
    assert.deepEqual((await findSession(inputsOf(), "s1"))?.unread, [{ path: projects, code: "IO_ERROR" }]);
    await assert.rejects(findSession(inputsOf(), "s2"), code("IO_ERROR", projects));
    await assert.rejects(findSession(inputsOf(), "s1", { lastOn: join(home, ".claude-work") }), code("ACCOUNT_UNAVAILABLE", projects));
    await assert.rejects(findSession(inputsOf(), "s1", { lastOn: closed + "/account" }), code("ACCOUNT_UNAVAILABLE", closed + "/account"));
  });
});

describe("findSession and organizationsOf, what no shared case shows", () => {
  // it may still be somewhere, so nobody says that there is no such session
  test("a transcript that vanishes between two looks leaves its folder unread", async () => {
    const path = await transcript(join(home, ".claude"), "s1", [{}]);
    await transcript(join(home, ".claude-work"), "s1", [{}]);
    const folder = join(home, ".claude", "projects", projectSlug(project));
    let looks = 0;
    const real = new NodeFs();
    const fs: Fs = Object.assign(new NodeFs(), {
      lstat: async (p: string) => {
        if (p === path && ++looks === 2) await rm(p);
        return real.lstat(p);
      },
    });
    const found = await findSession(inputsOf({ fs }), "s1");
    assert.deepEqual([found?.account.name, found?.unread], ["work", [{ path: folder, code: "IO_ERROR" }]]);
  });

  test("a project folder, or all of projects, that goes away between two looks may be back", async () => {
    await transcript(join(home, ".claude"), "s1", [{}]);
    const projects = join(home, ".claude", "projects");
    for (const path of [projects, join(projects, projectSlug(project))]) {
      const aside = `${path}.aside`;
      let seen = false;
      // which look it is does not matter: one of them is after the transcript was seen
      for (let at = 1; at < 9 && !seen; at++) {
        let looks = 0;
        const real = new NodeFs();
        const look = async (p: string): Promise<void> => {
          if (p === path && ++looks === at) await rename(path, aside);
        };
        const fs: Fs = Object.assign(new NodeFs(), {
          lstat: async (p: string) => (await look(p), real.lstat(p)),
          stat: async (p: string) => (await look(p), real.stat(p)),
        });
        const outcome = await findSession(inputsOf({ fs }), "s1").then(
          (found) => (found ? "found" : "none"),
          (e: MultiAccountError) => `${e.code} ${e.path}`,
        );
        if (looks < at) break; // no look so late
        assert.notEqual(outcome, "none", `${path} goes away at look ${at}`);
        seen = outcome === `IO_ERROR ${path}`;
        await rename(aside, path);
      }
      assert.ok(seen, `${path} is never the reason`);
    }
  });

  test("an account whose settings lead elsewhere does not resume what is in its own directory", async () => {
    await transcript(join(home, ".claude"), "s1", [{ cwd: project }]);
    const found = await findSession(inputsOf(), "s1");
    assert.ok(found);
    const elsewhere = join(home, "s");
    await mkdir(elsewhere);
    await writeFile(join(home, ".claude", "settings.json"), JSON.stringify({ env: { CLAUDE_CONFIG_DIR: elsewhere } }));
    assert.equal((await organizationsOf(inputsOf(), found.session, found.account)).resume, null);
  });

  test("a text that is no session reference is named, with the form of one", () => {
    for (const ref of ["work", "work:a/b", ":s-1"]) {
      assert.throws(() => parseSessionRef(ref), (e: MultiAccountError) => {
        assert.equal(e.code, "INVALID_SESSION_REF");
        return e.message.includes(JSON.stringify(ref)) && e.message.includes("<account>:<session-id>");
      });
    }
  });

  // the parser here has no limit of depth, so such a line is just read
  test("an owner line that is nested very deep is read", async () => {
    for (const depth of [100, 20000]) {
      const deep = `{"type":"session-owner","organizationUuid":"${ORG}","x":${"[".repeat(depth)}${"]".repeat(depth)}}`;
      await transcript(join(home, ".claude"), "s1", [{ type: "session-owner", organizationUuid: ORG }, deep]);
      const found = await findSession(inputsOf(), "s1");
      assert.ok(found);
      const orgs = await organizationsOf(inputsOf(), found.session, "work");
      assert.deepEqual([orgs.crosses, orgs.ask], [false, false], String(depth));
    }
  });

  test("an account that is not there is not the same as none given", async () => {
    await transcript(join(home, ".claude"), "s1", [{}]);
    await assert.rejects(findSession(inputsOf(), "s1", { on: null }), code("ACCOUNT_NOT_FOUND"));
    const { current } = await detect(inputsOf());
    assert.equal((await findSession(inputsOf(), "s1", { on: current }))?.account.name, "default");
    assert.equal((await findSession(inputsOf(), "s1", { on: "" }))?.id, "s1");
    await assert.rejects(findSession(inputsOf(), "default:s1", { on: current }), code("INVALID_ENTRY"));
    await assert.rejects(findSession(inputsOf(), "default:s1", { on: null }), code("INVALID_ENTRY"));
    const relative = { configDir: "claude", globalConfig: "claude.json" };
    await assert.rejects(findSession(inputsOf(), "s1", { on: relative }), code("INVALID_ENTRY"));
  });

  // what a program prints is only the message
  test("messages name the path, and a warning has the state", posix, async () => {
    const [old, work] = [join(home, ".claude-old"), join(home, ".claude-work")];
    await symlink(join(home, "nowhere", "old"), old);
    await writeFile(join(work, "settings.json"), JSON.stringify({ env: { CLAUDE_CONFIG_DIR: "/elsewhere" } }));
    const named = (want: string, path: string) => (e: MultiAccountError) => code(want, path)(e) && e.message.includes(path);
    await assert.rejects(selectAccounts(inputsOf(), ["old"]), named("ACCOUNT_UNAVAILABLE", old));
    const settings = join(work, "settings.json");
    await assert.rejects(findSession(inputsOf(), "work:s1"), (e: MultiAccountError) => {
      assert.equal(e.target, "/elsewhere");
      assert.ok(e.message.includes("/elsewhere"), e.message);
      return named("CONFIG_DIR_REDIRECTED", settings)(e);
    });
    // the directory that held it is missing too
    const warnings = (await launchEnv(inputsOf())).warnings.filter((w) => w.code === "ACCOUNT_UNAVAILABLE");
    assert.deepEqual(warnings.map((w) => [w.path, w.state]), [[old, "unreadable"]]);
  });
});

// A child stands for Claude Code, and its record says where it was started.
describe("accountOfHook", posix, () => {
  const payload = () => ({ transcript_path: join(home, ".claude", "projects", "-p", "s1.jsonl"), session_id: "s1" });
  beforeEach(async () => {
    await rm(join(home, ".claude"), { recursive: true });
    for (const name of ["a", "b"]) {
      await mkdir(join(home, name, "sessions"), { recursive: true });
      await writeFile(join(home, name, ".claude.json"), "{}");
      await symlink(join(home, name), join(home, `.claude-${name}`));
    }
    await symlink(join(home, "b"), join(home, ".claude"));
  });

  test("without a process table nothing is known of a switch", async () => {
    const { processTable: _, ...inputs } = inputsOf();
    const found = await accountOfHook(inputs, payload());
    assert.deepEqual([found.account?.name, found.reason], ["b", null]);
  });

  test("a payload that no path can be made of is no error", async () => {
    for (const transcript_path of [`${home}/\0/s1.jsonl`, `${home}/${"x".repeat(5000)}/s1.jsonl`, 5, "s1.jsonl"]) {
      assert.equal((await accountOfHook(inputsOf(), { transcript_path })).reason, "unknown_path", String(transcript_path).slice(0, 80));
    }
  });

  test("after a switch there is no account, by the record of the process", { skip: process.platform !== "linux" && "needs /proc" }, async () => {
    const child = await start({ HOME: home });
    const pid = child.pid as number;
    for (const [recorded, want] of [
      ["a", "switched"],
      ["b", "b"],
    ] as const) {
      await record(join(home, recorded), pid, "s1");
      const found = await accountOfHook(inputsOf({ env: { HOME: home, CLAUDE_PID: String(pid) } }), payload());
      assert.equal(found.account?.name ?? found.reason, want, recorded);
      await rm(join(home, recorded, "sessions", `${pid}.json`));
    }
  });
});
