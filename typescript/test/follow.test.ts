// A name that follows ~/.claude (SPEC A2): on the real file system over switches of the slot, and as an invariant over
// many made-up machines. A port of go/follow_test.go.
import assert from "node:assert/strict";
import { mkdir, mkdtemp, realpath, rename, rm, stat, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, dirname, join } from "node:path";
import { after, before, describe, test } from "node:test";
import { accountAt, activate, configDirKey, detect, env, FakeFs, launchEnv, NodeFs, osDirs, removeAlias, renameAlias, selectAccounts, slot, accountOfFile } from "../src/index.js";
import type { DetectedAccount, FakeEntry, Fs, Inputs, LaunchEnv, Platform, Detected } from "../src/index.js";

const posix = process.platform !== "win32";
const host: Platform = process.platform === "darwin" ? "darwin" : "linux";
let root: string;

before(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), "multi-account-follow-")));
});

after(async () => {
  await rm(root, { recursive: true, force: true });
});

/** Files under a new home; a content that starts with `->` is a link to the path below the home. */
async function machine(name: string, files: Record<string, string>): Promise<Inputs> {
  const home = join(root, name);
  await mkdir(home);
  for (const [path, content] of Object.entries(files)) {
    const full = join(home, path);
    await mkdir(dirname(full), { recursive: true });
    if (content.startsWith("->")) await symlink(join(home, content.slice(2)), full);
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
  };
}

const signedIn = (account: string): string =>
  JSON.stringify({ oauthAccount: { accountUuid: account, organizationUuid: "33333333-3333-3333-3333-333333333333" } });
const one = "11111111-1111-1111-1111-111111111111";
const two = "22222222-2222-2222-2222-222222222222";

describe("a name that follows ~/.claude", { skip: !posix }, () => {
  test("is only one more name, whatever the slot holds, also through a second spelling of the home", async () => {
    // the slot is not supported on macOS
    const inp: Inputs = { ...(await machine("switched", {
      ".claude-work/.claude.json": signedIn(one),
      ".claude-job/.claude.json": signedIn(two),
      ".claude": "->.claude-work",
      ".claude.json": "->.claude-work/.claude.json",
      ".claude-current": "->.claude",
    })), platform: "linux" };
    const path = (p: string): string => join(inp.home, p);
    const spelled: Inputs = { ...inp, home: join(root, "spelled") };
    await symlink(inp.home, spelled.home);
    await symlink(`../${basename(inp.home)}/./.claude//`, path(".claude-up"));
    await symlink(".claude-current", path(".claude-again"));

    const active = async (name: string): Promise<DetectedAccount> => {
      for (const m of [inp, spelled]) {
        const d = await detect(m);
        assert.deepEqual(d.accounts.map((a) => a.name), ["job", "work"]);
        assert.deepEqual(d.unavailable, []);
        assert.equal(d.current?.name, name);
        assert.equal(d.default?.name, name);
        if (name === "work") assert.deepEqual(d.current?.aliases, ["again", "current", "default", "up", "work"]);
      }
      const s = await slot(inp);
      assert.deepEqual([s.state, s.name], ["managed", name]);
      const byName = await selectAccounts(inp, ["current"]);
      const byPath = await accountAt(inp, path(".claude-current"));
      assert.equal(byName[0]?.name, name);
      assert.equal(byPath.name, name);
      assert.equal(byPath.launchEnv.set["CLAUDE_CONFIG_DIR"], path(`.claude-${name}`));
      return byPath;
    };

    const first = await active("work");
    // by its own name nothing changes
    for (const to of ["current", "job", "current", "again"]) {
      await activate(inp, to);
      await stat(path(".claude")); // no loop
    }
    await active("job");
    // what was started before the switch, or is kept by its path, is still the same account
    const kept = await accountAt(inp, first.configDir);
    assert.deepEqual([kept.name, kept.login?.accountUuid], ["work", one]);
    await assert.rejects(removeAlias(inp, "current"), { code: "HOME_NOT_MANAGED" });
    await assert.rejects(renameAlias(inp, "current", "zed"), { code: "HOME_NOT_MANAGED" });
  });

  test("is still recognised when the slot is switched while detect runs", async () => {
    const inp = await machine("during", {
      ".claude-work/.claude.json": signedIn(one),
      ".claude-job/.claude.json": signedIn(two),
      ".claude": "->.claude-work",
      ".claude.json": "->.claude-work/.claude.json",
      ".claude-current": "->.claude",
    });
    const [slotPath, next] = [".claude", "next"].map((p) => join(inp.home, p)) as [string, string];
    const real = inp.fs;
    let switched = false;
    // as a switch does: a new link takes the place of ~/.claude, after the old one has been looked at
    const fs: Fs = new Proxy(real, {
      get(target, key) {
        const v = Reflect.get(target, key) as unknown;
        if (key !== "realpath") return typeof v === "function" ? (v.bind(target) as unknown) : v;
        return async (path: string): Promise<string> => {
          if (path.replace(/\/+$/, "") === inp.home && !switched) {
            switched = true;
            await symlink(join(inp.home, ".claude-job"), next);
            await rename(next, slotPath);
          }
          return target.realpath(path);
        };
      },
    });
    const d = await detect({ ...inp, fs });
    assert.ok(switched);
    assert.deepEqual(d.accounts.map((a) => a.name), ["job", "work"]);
  });

  test("is not a link to a directory below it, and there is none when ~/.claude is a directory", async () => {
    const inp = await machine("below", {
      ".claude/sub/.claude.json": "{}",
      ".claude.json": "{}",
      ".claude-sub": "->.claude/sub",
      ".claude-current": "->.claude",
    });
    assert.deepEqual((await detect(inp)).accounts.map((a) => a.name), ["current", "sub"]);
  });
});

/** A small deterministic generator, so that a failure can be run again. */
function random(seed: number): () => number {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 2 ** 32;
  };
}

// Whatever leads to ~/.claude: no account has a directory that goes through it, except as plain claude, and a switch
// changes nothing for a launchEnv that sets CLAUDE_CONFIG_DIR. What this process has set itself is given again as it is.
/** What `detect` says about an account is what the other operations say (go/setup_test.go). */
async function oneDescription(inp: Inputs, d: Detected, context: string): Promise<void> {
  const join = (...parts: string[]): string => parts.join(inp.platform === "win32" ? "\\" : "/");
  const labels = d.accounts.map((a) => a.label);
  assert.equal(new Set(labels).size, labels.length, `two labels are the same: ${context}`);
  for (const c of [d.current, d.default]) {
    if (c === null) continue;
    assert.ok([...d.accounts, ...d.unavailable].some((a) => a.key === c.key && a.label === c.label), `the label of its entry: ${context}`);
  }
  for (const a of d.accounts) {
    assert.ok(a.label !== "" && (a.name === null || a.label === a.name), `label ${a.label}: ${context}`);
    assert.equal(a.projectsDir, await configDirKey(inp, join(a.configDir, "projects")), context);
    assert.notEqual(a.overriddenBy, null, context);
    const want = await accountAt(inp, a.configDir);
    const paths = [join(a.configDir, "projects", "-p", "s.jsonl"), join(a.projectsDir, "-p", "s.jsonl"), join(a.configDir, "x")];
    for (const path of paths) {
      for (const detected of [undefined, d]) {
        assert.deepEqual(await accountOfFile(inp, path, detected ? { detected } : {}), want, `accountOfFile ${path}: ${context}`);
      }
    }
    const bare = await accountOfFile(inp, a.projectsDir, { detected: d, logins: false });
    assert.ok(bare !== null && bare.login === null && bare.overriddenBy === null, `without logins: ${context}`);
  }
}

describe("a switch changes no launchEnv", () => {
  for (const platform of ["linux", "darwin", "win32"] as const) {
    test(platform, async () => {
      const win = platform === "win32";
      const h = win ? "C:\\Users\\p" : "/home/p";
      const base: Omit<Inputs, "fs"> = { env: {}, cwd: h, home: h, platform, clock: { now: () => new Date(0) } };
      const sep = win ? "\\" : "/";
      const data = osDirs(base).data;
      const id = "h.aaaaaaaaaaaa";
      const at = (name: string): string => `${h}${sep}.claude${name}`;
      const srv = (name: string): string => `${win ? "C:\\" : "/"}srv${sep}${name}`;
      const [home, work, aa, dot, other] = [at(""), at("-work"), [data, "homes", id].join(sep), srv("dot"), srv("other")];
      const file: FakeEntry = { type: "file", content: "{}" };
      const dir: FakeEntry = { type: "dir" };
      const closed: FakeEntry = { type: "dir", unreadable: true };
      const link = (target: string): FakeEntry => ({ type: win ? "junction" : "symlink", target });
      const config = (d: string): FakeEntry => ({ type: "symlink", target: `${d}${sep}.claude.json` });
      const choices: [string, (FakeEntry | null)[]][] = [
        [home, [null, link(work), link(aa), link(dot), link(at("-abc")), link(at("-cur")), link(srv("gone"))]],
        [at(".json"), [null, file, config(work), config(aa)]],
        [work, [null, dir, link(aa), link(dot), closed]],
        [at("-abc"), [null, link(work), link(home), link(at("-cur"))]],
        [at("-cur"), [link(home), { type: "symlink", target: ".claude" }, link(srv("l")), link(at("-abc"))]],
        [at("-zed"), [null, link(aa)]],
        [aa, [null, dir, closed]],
        [srv("l"), [link(home)]],
        [dot, [dir, closed]],
      ];
      if (platform === "darwin") choices.push([`${data}/aliases/job`, [null, { type: "file", content: id }]]);

      const load = (entries: Record<string, FakeEntry>): Inputs => ({
        ...base,
        fs: new FakeFs({ platform, caseInsensitive: platform !== "linux", now: new Date(0), entries }),
      });
      const next = random(3);
      const refs = ["default", "work", "abc", "cur", "zed", "job", id];
      let [seen, followed] = [0, 0];
      for (let m = 0; m < (process.env["MULTIACCOUNT_LONG"] ? 1000 : 150); m++) {
        const entries: Record<string, FakeEntry> = { [h]: dir, [`${other}${sep}.claude.json`]: file };
        const picked: Record<string, FakeEntry | null> = {};
        for (const [path, of] of choices) {
          const e = of[Math.floor(next() * of.length)] ?? null;
          picked[path] = e;
          if (e) entries[path] = e;
        }
        // with and without a global config of its own
        for (const d of [work, aa, dot]) if (entries[d]?.type === "dir" && next() < 0.5) entries[`${d}${sep}.claude.json`] = file;
        const before = load(entries);
        const after = load({ ...entries, [home]: link(other) });
        const follows = picked[at("-cur")]?.target !== at("-abc") || picked[at("-abc")]?.target === home;
        // ~/.claude is a loop: nothing can be started on it, and a path in the loop is only itself
        if ((await configDirKey(before, home)) === home && picked[home] !== null) continue;
        for (const value of ["", home, at("-cur"), work, dot]) {
          const inp: Inputs = { ...before, env: { CLAUDE_CONFIG_DIR: value } };
          const context = `machine ${JSON.stringify(entries)} with CLAUDE_CONFIG_DIR=${JSON.stringify(value)}`;
          const stays = async (what: string, d: string | undefined): Promise<void> => {
            if (!d || d === value) return;
            seen++;
            assert.equal(await configDirKey(after, d), await configDirKey(before, d), `${what}: ${context}`);
          };
          const delta = (what: string, x: LaunchEnv): Promise<void> => stays(what, x.set["CLAUDE_CONFIG_DIR"]);
          const account = async (what: string, a: DetectedAccount): Promise<void> => {
            const set = a.launchEnv.set["CLAUDE_CONFIG_DIR"] ?? "";
            await stays(`${what} launchEnv`, set);
            if (a.configDir !== home || (set !== "" && set !== value)) await stays(`${what} configDir`, a.configDir);
            if (follows && picked[home] !== null && a.aliases.includes("cur")) {
              followed++;
              assert.notEqual(a.name, "cur", `${what} goes by a name that follows: ${context}`);
            }
          };
          // an operation may refuse; what it does give has to hold
          const ifGiven = async <T>(p: Promise<T>, check: (x: T) => Promise<void>): Promise<void> => {
            const got = await p.then(
              (x) => ({ x }),
              (e: unknown) => {
                assert.equal((e as Error).name, "MultiAccountError", `${String(e)}: ${context}`);
                return null;
              },
            );
            if (got) await check(got.x);
          };
          await ifGiven(detect(inp), async (d) => {
            await oneDescription(inp, d, context);
            for (const a of d.accounts) await account("detect", a);
            if (d.current) await account("current", d.current);
            if (d.default) await account("default", d.default);
            if (value === "") assert.equal(d.current === null, d.default === null, context);
          });
          for (const path of [home, at("-cur"), at("-abc"), work, aa, dot]) await account(`accountAt ${path}`, await accountAt(inp, path));
          for (const ref of refs) {
            await ifGiven(selectAccounts(inp, [ref]), (as) => account(`selectAccounts ${ref}`, as[0] as DetectedAccount));
            await ifGiven(env(inp, ref), (x) => delta(`env ${ref}`, x));
            await ifGiven(launchEnv({ ...inp, env: { ...inp.env, CLAUDE_CODE_MULTI_ACCOUNT: ref } }), (x) => delta(`launchEnv ${ref}`, x));
          }
          await ifGiven(launchEnv(inp), (x) => delta("launchEnv", x));
          const s = await slot(inp);
          assert.ok(!(s.state === "managed" && s.name === "cur"), context);
        }
      }
      assert.ok(seen > 1000 && followed > 100, `the sample shows too little: ${seen} directories, ${followed} accounts with such a name`);
    });
  }
});
