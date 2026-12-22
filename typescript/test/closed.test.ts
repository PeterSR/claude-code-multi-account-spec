// What cannot be looked at (SPEC A2, A3, A4, B3, B4): on the real file system, and where only the in-memory one can
// show it. A port of go/closed_test.go.
import assert from "node:assert/strict";
import { chmod, lstat, mkdir, mkdtemp, readdir, readFile, readlink, realpath, rename, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, dirname, join } from "node:path";
import { after, before, describe, test } from "node:test";
import {
  adopt,
  clearLimited,
  create,
  detect,
  env,
  FakeFs,
  handoverSession,
  launchEnv,
  list,
  locateSession,
  moveSession,
  MultiAccountError,
  NodeFs,
  planMove,
  removeAlias,
  renameAlias,
  selectAccounts,
} from "../src/index.js";
import type { FakeEntry, Fs, FsStat, HandoverOptions, Inputs, Platform } from "../src/index.js";

const posix = process.platform !== "win32";
// permissions say nothing to root
const closable = posix && process.getuid?.() !== 0;
const host: Platform = process.platform === "darwin" ? "darwin" : "linux";
let root: string;
let made = 0;
const closed: string[] = [];

before(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), "multi-account-closed-")));
});

after(async () => {
  for (const p of closed) await chmod(p, 0o755).catch(() => undefined);
  await rm(root, { recursive: true, force: true });
});

/** Files under a new home; a content that starts with `->` is a link to the path below the home, `dir` a directory. */
async function machine(files: Record<string, string>): Promise<Inputs> {
  const home = join(root, `m${made++}`);
  await mkdir(home);
  for (const [path, content] of Object.entries(files)) {
    const full = join(home, path);
    await mkdir(dirname(full), { recursive: true });
    if (content === "dir") await mkdir(full, { recursive: true });
    else if (content.startsWith("->")) await symlink(join(home, content.slice(2)), full);
    else await writeFile(full, content);
  }
  return {
    env: {},
    cwd: home,
    home,
    platform: host,
    fs: new NodeFs({ caseInsensitive: host !== "linux" }),
    clock: { now: () => new Date("2026-12-01T00:00:00Z") },
    canCreateSymlinks: true,
    pidDomain: "here",
    processTable: { lookup: async () => null },
  };
}

async function close(path: string): Promise<void> {
  await chmod(path, 0);
  closed.push(path);
}

/** What a directory holds, with the content of files. */
async function everything(dir: string): Promise<Record<string, string>> {
  const out: Record<string, string> = { [dir]: "dir" };
  for (const n of await readdir(dir)) {
    const p = join(dir, n);
    const st = await lstat(p);
    if (st.isDirectory()) Object.assign(out, await everything(p));
    else out[p] = st.isFile() ? await readFile(p, "utf8") : `->${await readlink(p)}`;
  }
  return out;
}

const fails = (p: Promise<unknown>, code: string, path: string | null): Promise<void> =>
  assert.rejects(p, (e: unknown) => {
    assert.ok(e instanceof MultiAccountError, String(e));
    assert.deepEqual([e.code, e.path ?? null], [code, path], e.message);
    return true;
  });

describe("a handover keeps what it cannot compare", { skip: !closable }, () => {
  const x = "/s-1.jsonl";
  const both = { [`.claude-a/projects/P1${x}`]: "1\n2\n", [`.claude-b/projects/P1${x}`]: "1\n" };
  const hand = (opts: HandoverOptions) => (inp: Inputs) => handoverSession(inp, "s-1", "a", "b", opts);
  const move = (inp: Inputs) => moveSession(inp, "a:s-1", "b");
  const overwrite = hand({ overwrite: true });
  const cases: [string, Record<string, string>, string, string, (inp: Inputs) => Promise<unknown>][] = [
    ["file history", { ".claude-a/file-history/s-1/v": "h", ".claude-b/file-history/s-1/v": "h", ...both }, ".claude-a/file-history", ".claude-a/file-history/s-1", move],
    ["directory of the session", { ".claude-a/projects/P2/s-1/f": "x", ".claude-b/projects/P2/s-1/f": "x", ...both }, ".claude-a/projects/P2", `.claude-a/projects/P2${x}`, move],
    ["projects", { ".claude-a/tasks/s-1/t": "t", ...both }, ".claude-a/projects", ".claude-a/projects", overwrite],
    ["the project", { ".claude-a/tasks/s-1/t": "t", ...both }, ".claude-a/projects/P1", `.claude-a/projects/P1${x}`, overwrite],
    ["another project", { [`.claude-a/projects/P2${x}`]: "old", [`.claude-b/projects/P2${x}`]: "newer", ...both }, ".claude-a/projects/P2", `.claude-a/projects/P2${x}`, overwrite],
    ["only tasks", { ".claude-a/tasks/s-1/t": "t", [`.claude-a/projects/P1${x}`]: "1", ".claude-b": "dir" }, ".claude-a/projects/P1", `.claude-a/projects/P1${x}`, hand({})],
    ["the destination", { [`.claude-a/projects/P1${x}`]: "1", [`.claude-b/projects/P2${x}`]: "2" }, ".claude-b/projects", ".claude-b/projects", hand({})],
    ["inside the destination", { ".claude-a/tasks/s-1/t": "t", ".claude-b/tasks/s-1/a": "a", ".claude-b/tasks/s-1/sub/b": "b", ...both }, ".claude-b/tasks/s-1/sub", ".claude-b/tasks/s-1/sub", overwrite],
  ];
  for (const [name, files, shut, bad, run] of cases) {
    test(name, async () => {
      const inp = await machine(files);
      const b = join(inp.home, ".claude-b");
      const was = await everything(b);
      await close(join(inp.home, shut));
      await fails(run(inp), "IO_ERROR", join(inp.home, bad));
      await chmod(join(inp.home, shut), 0o755);
      assert.deepEqual(await everything(b), was);
    });
  }

  test("an unrelated closed project is passed over and named", async () => {
    const inp = await machine({ [`.claude-a/projects/P2${x}-other`]: "o", ...both });
    await close(join(inp.home, ".claude-a/projects/P2"));
    const got = await handoverSession(inp, "s-1", "a", "b", { fastForward: true });
    assert.deepEqual(got.skipped, ["projects/P2"]);
    assert.equal((await planMove(inp, "a:s-1", "b")).targetHolds, "prefix");
  });

  test("a loop is not taken for nothing", async () => {
    const inp = await machine({ ".claude": "->.claude", ".claude-b": "dir" });
    const path = join(inp.home, ".claude/projects");
    await fails(handoverSession(inp, "s-1", "default", "b"), "IO_ERROR", path);
    await fails(handoverSession(inp, "s-1", "b", "default"), "IO_ERROR", path);
  });
});

describe("a session that cannot be read about", { skip: !closable }, () => {
  for (const shut of [".claude/sessions", ".claude/sessions/12.json"]) {
    test(`stops what would move its files: ${basename(shut)}`, async () => {
      // adopt is not supported on macOS
      const inp: Inputs = { ...(await machine({
        ".claude/sessions/12.json": `{"sessionId":"s-1"}`,
        ".claude.json": "{}",
        ".claude-b": "dir",
        ".claude/projects/P/s-1.jsonl": "1",
      })), platform: "linux" };
      await close(join(inp.home, shut));
      const dir = shut === ".claude/sessions";
      const [code, at] = dir ? ["IO_ERROR", join(inp.home, shut)] : ["SESSION_LIVE", null];
      await fails(adopt(inp, "work"), code as string, at as string | null);
      await assert.rejects(adopt(inp, "work"), (e: Error) => e.message.includes(join(inp.home, shut)));
      assert.ok((await lstat(join(inp.home, ".claude"))).isDirectory());
      await fails(moveSession(inp, "default:s-1", "b"), code as string, at as string | null);
      if (dir) await fails(moveSession(inp, "default:s-1", "b", { force: true }), "IO_ERROR", at as string);
      else await moveSession(inp, "default:s-1", "b", { force: true });
    });
  }
});

describe("an operation that writes does not take closed for missing", { skip: !closable }, () => {
  test("the limits file, the lock of the aliases and a new name", async () => {
    const inp = { ...(await machine({ ".claude-a/x": "", ".claude-b": "dir" })) };
    await create(inp, "w");
    await close(join(inp.home, ".claude-a"));
    await assert.rejects(clearLimited(inp, "a", "5h"), { code: "ACCOUNT_UNAVAILABLE" });
    await close(inp.home);
    await assert.rejects(create(inp, "new"), { code: "IO_ERROR" });
    await assert.rejects(renameAlias(inp, "w", "v"), { code: "IO_ERROR" });
    await assert.rejects(removeAlias(inp, "w"), (e: unknown) => e instanceof MultiAccountError);
    await chmod(inp.home, 0o755);
  });
});

describe("a directory of the old copy that cannot be written to", { skip: !closable }, () => {
  const files = {
    ".claude-a/projects/P/s-1.jsonl": "1\n2\n",
    ".claude-a/tasks/s-1/a": "new",
    ".claude-b/projects/P/s-1.jsonl": "1\n",
    ".claude-b/tasks/s-1/a": "old",
    ".claude-b/tasks/s-1/m/f": "old",
  };
  const lock = async (path: string): Promise<void> => {
    await chmod(path, 0o555);
    closed.push(path);
  };

  test("stays beside the location", async () => {
    const inp = await machine(files);
    await lock(join(inp.home, ".claude-b/tasks/s-1/m"));
    await moveSession(inp, "a:s-1", "b");
    const left = (await readdir(join(inp.home, ".claude-b/tasks"))).filter((n) => n.startsWith("s-1.old."));
    assert.equal(left.length, 1);
    closed.push(join(inp.home, ".claude-b/tasks", left[0] as string, "m"));
    assert.equal(await readFile(join(inp.home, ".claude-b/tasks/s-1/a"), "utf8"), "new");
    assert.equal(await readFile(join(inp.home, ".claude-b/projects/P/s-1.jsonl"), "utf8"), "1\n2\n");
    assert.equal((await locateSession(inp, "s-1", ["b"])).length, 1);
  });

  test("changes nothing when the old copy cannot step aside", async () => {
    const inp = await machine(files);
    const b = join(inp.home, ".claude-b");
    const was = await everything(b);
    await rm(join(inp.home, ".claude-a/tasks"), { recursive: true });
    await lock(join(b, "tasks"));
    await fails(moveSession(inp, "a:s-1", "b"), "IO_ERROR", join(b, "tasks/s-1"));
    await chmod(join(b, "tasks"), 0o755);
    assert.deepEqual(await everything(b), was);
  });
});

// Taking a name away with something that cannot be looked at: it fails and changes nothing, or it is done.
test("aliases with what cannot be looked at", async () => {
  const id = "h.aaaaaaaaaaaa";
  const homes = "/home/p/.local/share/claude-code-multi-account/homes/";
  const [job, zed, slot] = ["/home/p/.claude-job", "/home/p/.claude-zed", "/home/p/.claude"];
  const link = (target: string): FakeEntry => ({ type: "symlink", target });
  const refused = new Set<string>();
  const places = [["readlink", zed], ["lstat", zed], ["readlink", slot], ["lstat", slot], ["lstat", job], ["stat", "/home/p/.local/share/claude-code-multi-account"]] as const;
  for (const [op, path] of places) {
    for (const [rename, through] of [[false, true], [true, true], [false, false]] as const) {
      for (let after = 0; after < 12; after++) {
        const mem = new FakeFs({
          platform: "linux",
          now: new Date(0),
          entries: {
            [`${homes}${id}/.claude.json`]: { type: "file" },
            [job]: link(homes + id),
            "/home/p/.claude-work": link(homes + id),
            [zed]: link(job),
            [slot]: link("/home/p/.claude-work"),
          },
        });
        if (!through) await mem.unlink(zed);
        let left = after;
        const fs = new Proxy(mem, {
          get(of, key): unknown {
            const v = Reflect.get(of, key) as unknown;
            if (typeof v !== "function") return v;
            if (key !== op) return v.bind(of);
            return async (p: string): Promise<unknown> => {
              if (p === path && --left < 0) throw Object.assign(new Error("EACCES"), { code: "EACCES" });
              return (v as (p: string) => unknown).call(of, p);
            };
          },
        }) as Fs;
        const inp: Inputs = { env: {}, cwd: "/home/p", home: "/home/p", platform: "linux", fs, clock: { now: () => new Date(0) } };
        const context = `${op} ${path} after ${after}, rename ${rename}, through ${through}`;
        const error = await (rename ? renameAlias(inp, "job", "new") : removeAlias(inp, "job")).then(
          () => null,
          (e: unknown) => e as MultiAccountError,
        );
        const there = await mem.lstat(job).then(() => true, () => false);
        if (error === null && !through) {
          assert.ok(!there, `${context}: done, and the name is still there`);
          continue;
        }
        // ~/.claude-zed goes through it, so it is never done
        assert.ok(error instanceof MultiAccountError, `${context}: ${String(error)}`);
        if (error.code === "IO_ERROR" && error.path === path) refused.add(`${op}${path}`);
        assert.ok(there, `${context}: the name is gone`);
      }
    }
  }
  for (const want of [`readlink${zed}`, `lstat${zed}`, `readlink${slot}`, `lstat${slot}`, "stat/home/p/.local/share/claude-code-multi-account"]) {
    assert.ok(refused.has(want), `never refused for ${want}: ${[...refused].join(" ")}`);
  }
});

describe("the walk", { skip: !closable }, () => {
  test("a closed working directory is an error with two accounts and a warning with one", async () => {
    const two = await machine({ ".claude.json": "{}", ".claude-work/.claude.json": "{}", "a/b": "dir" });
    await close(join(two.home, "a"));
    const cwd = join(two.home, "a", "b");
    await fails(launchEnv({ ...two, cwd }, { ceilingDirs: [two.home] }), "CWD_UNAVAILABLE", null);
    const single = await machine({ ".claude.json": "{}", "a/b": "dir" });
    await close(join(single.home, "a"));
    const got = await launchEnv({ ...single, cwd: join(single.home, "a", "b") }, { ceilingDirs: [single.home] });
    assert.deepEqual(got.warnings.map((w) => w.code), ["CWD_UNAVAILABLE"]);
  });

  test("a marker that is a link into a closed directory is invalid", async () => {
    const inp = await machine({ ".claude.json": "{}", ".claude-work/.claude.json": "{}", "shut/m": "default", "w/.claude-code-multi-account": "->shut/m" });
    await close(join(inp.home, "shut"));
    await fails(launchEnv({ ...inp, cwd: join(inp.home, "w") }, { ceilingDirs: [inp.home] }), "MARKER_INVALID", join(inp.home, "w", ".claude-code-multi-account"));
  });
});

describe("in memory", () => {
  const make = (platform: Platform, entries: Record<string, FakeEntry>): FakeFs =>
    new FakeFs({ platform, caseInsensitive: platform === "darwin", now: new Date(0), entries });
  const inputs = (fs: Fs, platform: Platform = "linux"): Inputs => ({
    env: {},
    cwd: "/home/p",
    home: "/home/p",
    platform,
    fs,
    clock: { now: () => new Date(0) },
  });

  test("the path of a marker that is not known", async () => {
    const marker: FakeEntry = { type: "file", denied: true };
    const fs = make("linux", {
      "/home/p/a/b/c": { type: "dir" },
      "/home/p/a/.claude-code-multi-account": marker,
      "/home/p/a/b/.claude-code-multi-account": marker,
      "/home/p/.claude.json": { type: "file" },
      "/home/p/.claude-work/.claude.json": { type: "file" },
    });
    const got = await launchEnv({ ...inputs(fs), cwd: "/home/p/a/b/c" });
    assert.deepEqual(
      got.warnings.map((w) => [w.code, w.path]),
      [["MARKER_UNKNOWN", "/home/p/a/b/.claude-code-multi-account"]],
    );
  });

  // ~/.claude is another link after every switch, also between two looks of one operation. With gap it is not there
  // when it is looked at, as between the two steps of a switch on Windows.
  test("a follower is known by its name", async () => {
    for (const [platform, target] of [["linux", "/home/p/.claude"], ["darwin", "/home/p/.Claude"]] as const) {
      for (const gap of [false, true]) {
        const mem = make(platform, {
          "/home/p/.claude-work/.claude.json": { type: "file" },
          "/home/p/.claude": { type: "symlink", target: "/home/p/.claude-work" },
          "/home/p/.claude-aa": { type: "symlink", target },
        });
        let looks = 0;
        const fs = new Proxy(mem, {
          get(of, key): unknown {
            if (key === "lstat") {
              return async (path: string): Promise<FsStat> => {
                const st = await of.lstat(path);
                if (path.toLowerCase() !== "/home/p/.claude") return st;
                if (gap) throw Object.assign(new Error("ENOENT"), { code: "ENOENT" });
                return { ...st, ino: 1_000_000 + ++looks };
              };
            }
            const v = Reflect.get(of, key) as unknown;
            return typeof v === "function" ? v.bind(of) : v;
          },
        }) as Fs;
        const d = await detect(inputs(fs, platform));
        assert.deepEqual(d.accounts.map((a) => a.name), ["work"], `${platform} gap ${gap}`);
        if (!gap) assert.ok(d.accounts[0]?.aliases.includes("aa"), platform);
      }
    }
  });
});

describe("a name that follows ~/.claude while the link is gone", { skip: !posix }, () => {
  test("is dangling, in no aliases, and gives the env of default", async () => {
    const inp = await machine({ ".claude-work/.claude.json": "{}", ".claude": "->.claude-work", ".claude-aa": "->.claude" });
    await rm(join(inp.home, ".claude"));
    const d = await detect(inp);
    assert.ok(d.accounts.every((a) => a.name !== "aa" && !a.aliases.includes("aa")));
    assert.equal((await list(inp)).accounts.find((a) => a.name === "aa")?.state, "dangling");
    await fails(selectAccounts(inp, ["aa"]), "ACCOUNT_UNAVAILABLE", join(inp.home, ".claude-aa"));
    assert.deepEqual(await env(inp, "aa"), await env(inp, "default"));
    await assert.rejects(renameAlias(inp, "aa", "bb"), { code: "HOME_NOT_MANAGED" });
    await assert.rejects(removeAlias(inp, "aa"), { code: "HOME_NOT_MANAGED" });
  });

  // a switch made while detect runs: the link is renamed over, or removed and made again
  for (const gap of [false, true]) {
    test(`switches during detect: ${gap ? "removed and made" : "renamed over"}`, async () => {
      const inp = await machine({
        ".claude-work/.claude.json": "{}",
        ".claude-job/.claude.json": "{}",
        ".claude": "->.claude-work",
        ".claude-aa": "->.claude",
      });
      const path = (p: string): string => join(inp.home, p);
      let done = false;
      const switching = (async () => {
        for (let i = 0; !done; i++) {
          await symlink(path(i % 2 === 0 ? ".claude-job" : ".claude-work"), path("next"));
          if (gap) await rm(path(".claude"));
          await rename(path("next"), path(".claude"));
        }
      })();
      try {
        for (const end = Date.now() + 300; Date.now() < end; ) {
          const d = await detect(inp);
          const picked = await selectAccounts(inp, ["aa"]).catch((e: unknown) => {
            // macOS can fail to look through a link in the moment that another one is renamed over it
            if ((gap || host === "darwin") && e instanceof MultiAccountError && e.code === "ACCOUNT_UNAVAILABLE") return [];
            throw e;
          });
          for (const a of [...d.accounts, ...picked]) assert.ok(a.name !== "aa" && a.configDir !== path(".claude-aa"), JSON.stringify(a));
        }
      } finally {
        done = true;
        await switching;
      }
    });
  }
});
