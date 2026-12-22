import assert from "node:assert/strict";
import { lstat, mkdtemp, mkdir, readFile, rm, symlink, writeFile, stat as nodeStat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, describe, test } from "node:test";
import { addAlias, create, homes, list, MultiAccountError, NodeFs, removeAlias, renameAlias, resolve } from "../src/index.js";
import type { Inputs, Platform } from "../src/index.js";

const fs = new NodeFs();
const host: Platform = process.platform === "win32" ? "win32" : process.platform === "darwin" ? "darwin" : "linux";
// POSIX permission bits mean nothing on Windows, and macOS and Windows file systems ignore case
const modes = process.platform !== "win32";
const caseSensitive = process.platform === "linux";
let root: string;

before(async () => {
  root = await mkdtemp(join(tmpdir(), "multi-account-nodefs-"));
});

after(async () => {
  await rm(root, { recursive: true, force: true });
});

describe("NodeFs", () => {
  test("lstat and stat tell links from targets, and dangling links fail stat", async () => {
    const dir = join(root, "links");
    await mkdir(dir);
    await mkdir(join(dir, "real"));
    await symlink(join(dir, "real"), join(dir, "to-real"));
    await symlink(join(dir, "missing"), join(dir, "dangling"));
    assert.equal((await fs.lstat(join(dir, "to-real"))).type, "symlink");
    const viaLink = await fs.stat(join(dir, "to-real"));
    const direct = await fs.stat(join(dir, "real"));
    assert.equal(viaLink.type, "dir");
    assert.equal(`${viaLink.dev}:${viaLink.ino}`, `${direct.dev}:${direct.ino}`);
    assert.equal((await fs.lstat(join(dir, "dangling"))).type, "symlink");
    await assert.rejects(fs.stat(join(dir, "dangling")), { code: "ENOENT" });
    assert.equal(await fs.readlink(join(dir, "to-real")), join(dir, "real"));
    await assert.rejects(fs.readlink(join(dir, "real")), { code: "EINVAL" });
  });

  test("readdir returns names bytewise sorted", async () => {
    const dir = join(root, "sorted");
    await mkdir(dir);
    // "B" and "b" would be one file on a case-insensitive file system
    const names = caseSensitive ? ["b", "B", "a", "_x", "Z"] : ["b", "a", "_x", "Z"];
    for (const n of names) await writeFile(join(dir, n), "");
    assert.deepEqual(await fs.readdir(dir), caseSensitive ? ["B", "Z", "_x", "a", "b"] : ["Z", "_x", "a", "b"]);
  });

  test("open with NOFOLLOW refuses a symlink with ELOOP but follows without it", async () => {
    const dir = join(root, "nofollow");
    await mkdir(dir);
    await writeFile(join(dir, "target"), "secret");
    await symlink(join(dir, "target"), join(dir, ".credentials.json"));
    await assert.rejects(fs.open(join(dir, ".credentials.json"), ["RDONLY", "NOFOLLOW"]), { code: "ELOOP" });
    const h = await fs.open(join(dir, ".credentials.json"), ["RDONLY"]);
    assert.equal(Buffer.from(await h.read(100)).toString(), "secret");
    await h.close();
  });

  test("exclusive create fails with EEXIST, writes, and rename replaces", async () => {
    const dir = join(root, "excl");
    await mkdir(dir);
    const tmp = join(dir, "f.tmp.1.abc");
    const h = await fs.open(tmp, ["CREAT_EXCL_WRONLY"], 0o600);
    await h.write(Buffer.from("hello"));
    await h.sync();
    await h.close();
    await assert.rejects(fs.open(tmp, ["CREAT_EXCL_WRONLY"], 0o600), { code: "EEXIST" });
    if (modes) assert.equal((await nodeStat(tmp)).mode & 0o777, 0o600);
    await fs.rename(tmp, join(dir, "f"));
    const r = await fs.open(join(dir, "f"), ["RDONLY"]);
    assert.equal(Buffer.from(await r.read(100)).toString(), "hello");
    await r.close();
  });

  test("mkdir applies the mode, reports EEXIST, and rmdir refuses a non-empty directory", async () => {
    const dir = join(root, "mk");
    await fs.mkdir(dir, 0o700);
    if (modes) assert.equal((await nodeStat(dir)).mode & 0o777, 0o700);
    await assert.rejects(fs.mkdir(dir, 0o700), { code: "EEXIST" });
    await writeFile(join(dir, "x"), "");
    await assert.rejects(fs.rmdir(dir), { code: "ENOTEMPTY" });
    await fs.unlink(join(dir, "x"));
    await fs.rmdir(dir);
  });

  test("realpath follows links", async () => {
    const dir = join(root, "rp");
    await mkdir(join(dir, "data"), { recursive: true });
    await symlink(join(dir, "data"), join(dir, "link"));
    assert.equal(await fs.realpath(join(dir, "link")), await fs.realpath(join(dir, "data")));
  });
});

/** A directory link as the library makes it: a junction on Windows, which needs no privilege. */
const link = (target: string, path: string): Promise<void> => symlink(target, path, process.platform === "win32" ? "junction" : undefined);

describe("library over the real filesystem", () => {
  test("create, list and resolve a relocated account through a link", async () => {
    const home = join(root, "home");
    await mkdir(home);
    const inputs: Inputs = {
      env: {},
      cwd: home,
      home,
      platform: host,
      fs,
      clock: { now: () => new Date("2026-10-06T12:00:00Z") },
    };
    const made = await create(inputs, "work");
    assert.match(made.home, /^h\.[0-9a-f]{12}$/);
    assert.equal(made.configDir, join(home, ...(host === "win32" ? ["AppData", "Local"] : [".local", "share"]), "claude-code-multi-account", "homes", made.home));
    if (modes) assert.equal((await nodeStat(made.configDir)).mode & 0o777, 0o700);

    await mkdir(join(root, "elsewhere"));
    // a directory is listed once Claude Code has used it
    await writeFile(join(root, "elsewhere", ".claude.json"), "{}");
    await link(join(root, "elsewhere"), join(home, ".claude-moved"));
    await link(join(root, "nowhere"), join(home, ".claude-gone"));
    const listed = await list(inputs);
    const byName = Object.fromEntries(listed.accounts.map((a) => [a.name, a]));
    assert.equal(byName["work"]?.hasSpecFile, true);
    assert.equal(byName["work"]?.home, made.home);
    assert.equal(byName["moved"]?.state, "ok");
    assert.equal(byName["moved"]?.home, null);
    assert.equal(byName["gone"]?.state, "dangling");

    await writeFile(join(home, ".claude-code-multi-account"), "work\n");
    const r = await resolve(inputs, { ceilingDirs: [root] });
    assert.equal(r.account, "work");
    assert.equal(r.source, "marker-file");
    assert.equal(r.configDir, made.configDir);
  });
});

// The host's own platform value, so that macOS keeps aliases in files and Windows in junctions. Linux also runs the
// macOS way, which only needs a POSIX file system.
describe("managed homes and aliases over the real filesystem", () => {
  for (const platform of host === "win32" ? [host] : [...new Set<Platform>([host, "darwin"])]) {
    test(`create, addAlias, renameAlias, list and removeAlias as ${platform}`, async () => {
      const home = join(root, `aliases-${platform}`);
      await mkdir(home);
      const inputs: Inputs = { env: {}, cwd: home, home, platform, fs, clock: { now: () => new Date("2026-10-06T12:00:00Z") } };
      const entry = (name: string): Promise<unknown> => lstat(join(home, `.claude-${name}`));
      const aliasFile = (name: string): string => join(home, ".local", "share", "claude-code-multi-account", "aliases", name);
      const files = platform === "darwin";

      const made = await create(inputs, "work");
      // a link elsewhere, a file on macOS, where a link in the home directory would be another login
      if (files) {
        assert.equal(await readFile(aliasFile("work"), "utf8"), `${made.home}\n`);
        await assert.rejects(entry("work"), { code: "ENOENT" });
      } else {
        assert.ok((await entry("work")) !== undefined);
      }

      assert.deepEqual(await addAlias(inputs, "work", "caterflow"), { home: made.home, aliases: ["caterflow", "work"] });
      assert.deepEqual(await renameAlias(inputs, "caterflow", "cf"), { home: made.home, aliases: ["cf", "work"] });
      await assert.rejects(addAlias(inputs, made.home, "work"), (e: unknown) => e instanceof MultiAccountError && e.code === "ACCOUNT_EXISTS");

      const listed = await list(inputs);
      const [cf, work] = ["cf", "work"].map((n) => listed.accounts.find((a) => a.name === n));
      for (const a of [cf, work]) {
        assert.equal(a?.state, "ok");
        assert.equal(a?.home, made.home);
        assert.equal(a?.configDir, made.configDir);
      }
      assert.deepEqual(
        (await homes(inputs)).filter((h) => h.id === made.home).map((h) => [h.kind, h.name, h.aliases]),
        [["managed", "cf", ["cf", "work"]]],
      );
      assert.equal((await resolve({ ...inputs, env: { CLAUDE_CODE_MULTI_ACCOUNT: "cf" } })).configDir, made.configDir);

      assert.deepEqual(await removeAlias(inputs, "cf"), { home: made.home, aliases: ["work"] });
      await assert.rejects(removeAlias(inputs, "work"), (e: unknown) => e instanceof MultiAccountError && e.code === "LAST_ALIAS");
      await assert.rejects(entry("cf"), { code: "ENOENT" });
      if (files) await assert.rejects(lstat(aliasFile("cf")), { code: "ENOENT" });
      assert.equal((await nodeStat(made.configDir)).isDirectory(), true); // the home itself is never removed

      if (files) {
        // on macOS a link is made only when asked for, and goes without its alias
        assert.deepEqual(await addAlias(inputs, "work", "linked", { link: true }), { home: made.home, aliases: ["linked", "work"] });
        assert.equal((await lstat(join(home, ".claude-linked"))).isSymbolicLink(), true);
        assert.deepEqual(await removeAlias(inputs, "linked", { link: true }), { home: made.home, aliases: ["linked", "work"] });
        await assert.rejects(entry("linked"), { code: "ENOENT" });
        assert.equal(await readFile(aliasFile("linked"), "utf8"), `${made.home}\n`);
      }
    });
  }
});
