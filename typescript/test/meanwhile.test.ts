// One operation in the middle of another, at every call to the file system. A port of go/meanwhile_test.go.
import assert from "node:assert/strict";
import { chmod, mkdir, mkdtemp, realpath, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, test } from "node:test";
import { takeLock } from "../src/atomic.js";
import { Ctx } from "../src/ctx.js";
import {
  activate,
  addAlias,
  adopt,
  claim,
  confirmLogin,
  create,
  FakeFs,
  markLimited,
  MultiAccountError,
  NodeFs,
  renameAlias,
  unclaim,
  updateSpecFile,
} from "../src/index.js";
import type { FakeEntry, Fs, Inputs, Platform } from "../src/index.js";

const hp = "/home/p";
const share = `${hp}/.local/share/claude-code-multi-account`;
const homesDir = `${share}/homes`;
const home1 = `${homesDir}/h.000000000001`;
const home2 = `${homesDir}/h.000000000002`;
const home3 = `${homesDir}/h.000000000003`;
const specName = ".claude-code-multi-account.json";
type Files = Record<string, FakeEntry>;
type Tree = Record<string, string>;

const text = (content: string): FakeEntry => ({ type: "file", content });
const link = (target: string): FakeEntry => ({ type: "symlink", target });
const uuidOf = (n: number): string => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const signedInText = (n: number): string => JSON.stringify({ oauthAccount: { accountUuid: uuidOf(n), organizationUuid: uuidOf(n) } });
const signedIn = (n: number): FakeEntry => text(signedInText(n));

/** Puts an entry there, as somebody else would. */
const load = (fs: FakeFs, path: string, e: FakeEntry): void => (fs as unknown as { load(p: string, e: FakeEntry): void }).load(path, e);

function inMemory(platform: Platform, entries: Files): { inputs: Inputs; mem: FakeFs } {
  const mem = new FakeFs({ platform, now: new Date(0), entries });
  return { inputs: { env: {}, cwd: hp, home: hp, platform, fs: mem, clock: { now: () => new Date(0) } }, mem };
}

const threeHomes = (): Files => ({
  [`${home1}/.claude.json`]: signedIn(1),
  [`${home2}/.claude.json`]: signedIn(2),
  [`${home3}/.claude.json`]: signedIn(3),
  [`${hp}/.claude-work`]: link(home1),
  [`${hp}/.claude-job`]: link(home1),
  [`${hp}/.claude-two`]: link(home2),
  [`${hp}/.claude-three`]: link(home3),
});

function held(mem: FakeFs): Tree {
  const out: Tree = {};
  for (const [p, e] of Object.entries(mem.dump())) {
    if (!p.startsWith(`${hp}/`)) continue;
    out[p.slice(hp.length + 1)] = e.content !== undefined ? `=${e.content}` : e.target !== undefined ? `->${e.target}` : "dir";
  }
  return out;
}

const sameTree = (a: Tree, b: Tree): boolean =>
  Object.keys(a).length === Object.keys(b).length && Object.entries(a).every(([p, c]) => b[p] === c);

/** Calls through to `mem`, with something else run right before a call. */
function hooked(mem: Fs, before: (op: string, path: string) => Promise<void> | void): Fs {
  const h = async <T>(op: string, p: string, call: () => Promise<T>): Promise<T> => {
    await before(op, p);
    return call();
  };
  return {
    caseInsensitive: mem.caseInsensitive,
    lstat: (p) => h("lstat", p, () => mem.lstat(p)),
    stat: (p) => h("stat", p, () => mem.stat(p)),
    readlink: (p) => h("readlink", p, () => mem.readlink(p)),
    readdir: (p) => h("readdir", p, () => mem.readdir(p)),
    realpath: (p) => h("realpath", p, () => mem.realpath(p)),
    open: (p, f, m) => h("open", p, () => mem.open(p, f, m)),
    mkdir: (p, m) => h("mkdir", p, () => mem.mkdir(p, m)),
    rename: (a, b) => h("rename", a, () => mem.rename(a, b)),
    symlink: (t, p, k) => h("symlink", p, () => mem.symlink(t, p, k)),
    rmdir: (p) => h("rmdir", p, () => mem.rmdir(p)),
    unlink: (p) => h("unlink", p, () => mem.unlink(p)),
  };
}

type Action = (inputs: Inputs) => Promise<unknown>;

async function said(p: Promise<unknown>): Promise<string> {
  try {
    await p;
    return "ok";
  } catch (e) {
    return e instanceof MultiAccountError ? e.code : String(e);
  }
}

/** What two operations left behind and what each of them said. */
interface Outcome {
  tree: Tree;
  first: string;
  then: string;
}

interface Seen {
  at: string;
  got: Outcome;
  ab: Outcome;
  ba: Outcome;
  onlyA: Tree;
  onlyB: Tree;
}

/**
 * Runs `b` in the middle of `a`, once for each call to the file system that `a` makes, and gives `check` what came of it,
 * with the results of one after the other. `late` is how much later the clock of `b` is, in ms.
 */
async function atEveryCall(has: Files, a: Action, b: Action, late: number, check: (s: Seen) => void): Promise<void> {
  const start = (): FakeFs => inMemory("linux", has).mem;
  const side = (fs: Fs, who: string, at: number): Inputs => ({
    env: {},
    cwd: hp,
    home: hp,
    platform: "linux",
    fs,
    clock: { now: () => new Date(at) },
    tempId: () => `1.${who.repeat(12)}`,
    homeId: () => `h.${who.repeat(12)}`,
  });
  let mem = start();
  const abFirst = await said(a(side(mem, "a", 0)));
  const onlyA = held(mem);
  const ab: Outcome = { first: abFirst, then: await said(b(side(mem, "b", late))), tree: held(mem) };
  mem = start();
  const baThen = await said(b(side(mem, "b", late)));
  const onlyB = held(mem);
  const ba: Outcome = { then: baThen, first: await said(a(side(mem, "a", 0))), tree: held(mem) };
  for (let n = 1; ; n++) {
    const now = start();
    let calls = 0;
    let at = "";
    let then = "";
    const fs = hooked(now, async (op, p) => {
      if (++calls !== n) return;
      at = `${op} ${p}`;
      then = await said(b(side(now, "b", late)));
    });
    const first = await said(a(side(fs, "a", 0)));
    if (at === "") {
      assert.ok(n >= 10, `only ${n} calls`);
      return;
    }
    check({ at, got: { first, then, tree: held(now) }, ab, ba, onlyA, onlyB });
  }
}

const count = (tree: Tree, content: string): number => Object.values(tree).filter((c) => c === `=${content}`).length;
const none = (bad: string[]): void => assert.equal(bad.length, 0, `${bad.length} cases:\n${bad.slice(0, 8).join("\n")}`);
const show = (s: Seen): string => `at ${s.at}: ${s.got.first}, ${s.got.then}`;

// While the slot is switched or adopted, a writer of default comes before or after, or one of the two is told to wait. The
// spec file of one account never gets what belongs to another.
describe("writers of default during a switch", () => {
  const spec = (d: string): FakeEntry => text(`{"version":1,"directories":["${d}"]}`);
  const slotLinks = (): Files => ({ [`${hp}/.claude`]: link(home1), [`${hp}/.claude.json`]: link(`${home1}/.claude.json`) });
  const specs = (): Files => ({ [`${home1}/${specName}`]: spec("/one"), [`${home2}/${specName}`]: spec("/two") });
  const slotted: Files = { ...threeHomes(), ...slotLinks(), ...specs() };
  const signedOut: Files = { ...threeHomes(), [`${home1}/.claude.json`]: text("{}"), [`${home2}/.claude.json`]: text("{}"), ...slotLinks() };
  const plain: Files = { [`${hp}/.claude/.credentials.json`]: text("cred"), [`${hp}/.claude/${specName}`]: spec("/one"), [`${hp}/.claude.json`]: signedIn(7) };
  const missing: Files = { [`${hp}/.claude.json`]: signedIn(7) };
  const change: Action = (i) => activate(i, "two");
  const make: Action = (i) => adopt(i, "new");
  const writers: Record<string, Action> = {
    claim: (i) => claim(i, "default", "/x"),
    unclaim: (i) => unclaim(i, "default", "/one"),
    updateSpecFile: (i) => updateSpecFile(i, "default", { label: "x" }),
    confirmLogin: (i) => confirmLogin(i, "default"),
    markLimited: (i) => markLimited(i, "default", { window: "w", until: new Date(1_000_000).toISOString() }),
  };
  const kinds: Record<string, { has: Files; change: Action }> = {
    activate: { has: slotted, change },
    "activate, signed out": { has: signedOut, change },
    adopt: { has: plain, change: make },
    "adopt, no directory": { has: missing, change: make },
  };
  for (const [name, writer] of Object.entries(writers)) {
    for (const [kind, m] of Object.entries(kinds)) {
      if (name === "markLimited" && kind.startsWith("adopt")) continue; // of a login, so it is not in ~/.claude
      // MULTIACCOUNT_LONG=1 takes every writer, else one of each kind
      if (!process.env["MULTIACCOUNT_LONG"] && (name === "unclaim" || name === "updateSpecFile")) continue;
      if (!process.env["MULTIACCOUNT_LONG"] && name !== "markLimited" && kind === "activate, signed out") continue;
      test(`${name} and ${kind}`, async () => {
        const bad: string[] = [];
        const check = (s: Seen): void => {
          const { got, ab, ba, onlyA, onlyB } = s;
          const fits = (o: Outcome): boolean => sameTree(got.tree, o.tree) && got.first === o.first && got.then === o.then;
          const refused = (got.first !== "ok" && sameTree(got.tree, onlyB)) || (got.then !== "ok" && sameTree(got.tree, onlyA));
          if ((!fits(ab) && !fits(ba) && !refused) || got.first === "IO_ERROR" || got.then === "IO_ERROR") bad.push(show(s));
        };
        await atEveryCall(m.has, writer, m.change, 0, check);
        await atEveryCall(m.has, m.change, writer, 0, check);
        none(bad);
      });
    }
  }
});

test("of two that find the same stale lock one takes it over, and what both wrote is there", async () => {
  const claimOf = (dir: string): Action => (i) => claim(i, "work", dir);
  const has: Files = { ...threeHomes(), [`${home1}/${specName}.lock`]: { type: "dir", mtime: new Date(-60_000).toISOString() } };
  let busy = 0;
  const bad: string[] = [];
  await atEveryCall(has, claimOf("/x"), claimOf("/y"), 0, (s) => {
    const spec = s.got.tree[`${home1.slice(hp.length + 1)}/${specName}`] ?? "";
    for (const [dir, result] of [["/x", s.got.first], ["/y", s.got.then]] as const) {
      if (result !== "ok" && result !== "LOCK_BUSY") bad.push(show(s));
      if (result === "LOCK_BUSY") busy++;
      if (spec.includes(dir) !== (result === "ok")) bad.push(`${show(s)}: the file is ${spec}`);
    }
    for (const p of Object.keys(s.got.tree)) if (p.includes(".lock")) bad.push(`${show(s)}: left over ${p}`);
  });
  none(bad);
  assert.ok(busy > 0, "nobody was in the way");
});

test("at no moment do two have a lock, wherever the second one tries", async () => {
  const lock = `${hp}/x.lock`;
  for (let n = 1; ; n++) {
    const { inputs, mem } = inMemory("linux", { [lock]: { type: "dir", mtime: new Date(-60_000).toISOString() } });
    let calls = 0;
    let at = "";
    let other = "";
    const fs = hooked(mem, async (op, p) => {
      if (++calls !== n) return;
      at = `${op} ${p}`;
      other = await said(takeLock(new Ctx(inputs), lock));
    });
    const mine = await said(takeLock(new Ctx({ ...inputs, fs }), lock));
    if (at === "") {
      assert.ok(n >= 6, `only ${n} calls`);
      return;
    }
    assert.deepEqual([mine, other].sort(), ["LOCK_BUSY", "ok"], `at ${at}`);
  }
});

test("what another program does to the two places in the middle of an adopt is not moved and not replaced", async () => {
  const inner = `${hp}/.claude/.claude.json`;
  const config = `${hp}/.claude.json`;
  const has: Files = { [`${hp}/.claude/a`]: text("a"), [config]: signedIn(7) };
  const one: Action = (i) => adopt(i, "one");
  const bad: string[] = [];
  await atEveryCall(has, one, async (i) => load(i.fs as FakeFs, inner, text("theirs")), 0, (s) => {
    if ((s.got.then === "ok" && count(s.got.tree, "theirs") !== 1) || count(s.got.tree, signedInText(7)) !== 1) bad.push(show(s));
  });
  const replace: Action = async (i) => {
    const found = await i.fs.lstat(config).catch(() => null);
    if (found?.type !== "file") throw new Error("moved already");
    await i.fs.unlink(config);
    await i.fs.symlink("/far", config, "file");
  };
  await atEveryCall(has, one, replace, 0, (s) => {
    const theirs = s.got.tree[".claude.json"] === "->/far";
    if (s.at !== `rename ${config}` && theirs !== (s.got.then === "ok")) bad.push(show(s));
    else if (theirs && s.got.first !== "SLOT_TARGET_INVALID" && s.got.first !== "SLOT_STATE") bad.push(show(s));
  });
  none(bad);
});

test("an adopt that stands still for longer than its lock lasts, while another one is made, loses nothing", async () => {
  const named = (name: string): Action => (i) => adopt(i, name);
  const bad: string[] = [];
  for (const has of [
    { [`${hp}/.claude.json`]: signedIn(7), [`${hp}/.claude/.credentials.json`]: text("cred") },
    { [`${hp}/.claude.json`]: signedIn(7) },
    { [`${hp}/.claude/.credentials.json`]: text("cred") },
  ] as Files[]) {
    await atEveryCall(has, named("one"), named("two"), 60_000, (s) => {
      for (const e of Object.values(has)) {
        if (count(s.got.tree, e.content as string) !== 1) bad.push(`${show(s)}: lost or doubled ${e.content}`);
      }
      if (s.got.first === "IO_ERROR" && sameTree(s.got.tree, s.onlyB)) bad.push(`${show(s)}: the second one adopted`);
      if (s.got.first !== "ok" && s.got.then !== "ok") bad.push(show(s));
    });
  }
  none(bad);
});

describe("a name that somebody takes after it was looked for is in use", () => {
  const made: Action = (i) => create(i, "x");
  const unmanaged: Files = { ...threeHomes(), [`${hp}/.claude/a`]: text("a"), [`${hp}/.claude.json`]: signedIn(7) };
  const ops: Record<string, Action> = {
    create: made,
    addAlias: (i) => addAlias(i, "work", "x"),
    renameAlias: (i) => renameAlias(i, "work", "x"),
    adopt: (i) => adopt(i, "x"),
  };
  for (const [name, op] of Object.entries(ops)) {
    test(name, async () => {
      const bad: string[] = [];
      await atEveryCall(unmanaged, op, made, 0, (s) => {
        if ([s.got.first, s.got.then].sort().join() !== "ACCOUNT_EXISTS,ok") bad.push(show(s));
        if (s.got.first !== "ok") {
          const tree = { ...s.got.tree };
          delete tree[`${homesDir.slice(hp.length + 1)}/h.aaaaaaaaaaaa`];
          if (!sameTree(tree, s.onlyB)) bad.push(`${show(s)}: something was changed`);
        }
      });
      none(bad);
    });
  }
});

test("nobody who switches at the same time as somebody else hears that the slot is broken", { skip: process.platform === "win32" && "the paths are of Linux" }, async () => {
  const home = await realpath(await mkdtemp(join(tmpdir(), "ccma-many-")));
  try {
    for (const name of ["one", "two"]) {
      await mkdir(join(home, `.claude-${name}`));
      await writeFile(join(home, `.claude-${name}`, ".claude.json"), "{}");
    }
    await symlink(join(home, ".claude-one"), join(home, ".claude"));
    await symlink(join(home, ".claude-one", ".claude.json"), join(home, ".claude.json"));
    const inputs: Inputs = {
      env: {},
      cwd: home,
      home,
      platform: "linux",
      fs: new NodeFs(),
      clock: { now: () => new Date(), sleep: () => new Promise((resolve) => setTimeout(resolve, 1)) },
      processTable: { lookup: async () => null },
      pidDomain: "linux",
      lockWaitMs: 100_000_000,
    };
    const bad: string[] = [];
    await Promise.all(
      [0, 1, 2, 3, 4].map(async (i) => {
        for (let n = 0; n < 100; n++) {
          const found = await activate(inputs, ["one", "two"][(i + n) % 2] as string).then((s) => s.state, (e: unknown) => String(e));
          if (found !== "managed") bad.push(found);
        }
      }),
    );
    none(bad);
  } finally {
    await rm(home, { recursive: true, force: true });
  }
});

/** A clock that gets on only by being slept on, and frees something after a while. */
function freeing(after: number, free: () => Promise<void>): { slept: () => number; clock: NonNullable<Inputs["clock"]> } {
  let slept = 0;
  return {
    slept: () => slept,
    clock: {
      now: () => new Date(slept),
      sleep: async (ms) => {
        slept += ms;
        if (slept === after) await free();
      },
    },
  };
}

test("lockWaitMs is for the whole operation: what it waited for the slot is not there for the file", async () => {
  const slot = `${hp}/.claude-slot.lock`;
  const file = `${hp}/.claude/${specName}.lock`;
  const { inputs, mem } = inMemory("linux", { [`${hp}/.claude.json`]: text("{}"), [slot]: { type: "dir" }, [file]: { type: "dir" } });
  const c = freeing(600, () => mem.rmdir(slot));
  await assert.rejects(claim({ ...inputs, clock: c.clock, lockWaitMs: 1000 }, "default", "/x"), (e: unknown) => {
    assert.ok(e instanceof MultiAccountError);
    assert.deepEqual([e.code, e.path, c.slept()], ["LOCK_BUSY", file, 1000]);
    return true;
  });
  assert.equal(held(mem)[".claude-slot.lock"], undefined, "the slot lock is left");
});

test("on macOS nothing is left of an alias when somebody took the place of its link", async () => {
  const id = "h.000000000001";
  const { inputs, mem } = inMemory("darwin", { [`${homesDir}/${id}/.claude.json`]: text("{}"), [`${share}/aliases/work`]: text(`${id}\n`) });
  const ops: Record<string, Action> = {
    addAlias: (i) => addAlias(i, "work", "x", { link: true }),
    renameAlias: async (i) => {
      await mem.symlink(`${homesDir}/${id}`, `${hp}/.claude-work`, "dir");
      await renameAlias(i, "work", "x");
    },
  };
  for (const [name, op] of Object.entries(ops)) {
    // makes a directory at a path right before a link is made there
    const fs = hooked(mem, async (call, p) => {
      if (call === "symlink" && p === `${hp}/.claude-x`) await mem.mkdir(p, 0o700);
    });
    assert.equal(await said(op({ ...inputs, fs })), "ACCOUNT_EXISTS", name);
    const rel = `${share.slice(hp.length + 1)}/aliases/`;
    const tree = held(mem);
    assert.equal(tree[`${rel}x`], undefined, `${name} left the new alias`);
    assert.notEqual(tree[`${rel}work`], undefined, `${name} removed the old alias`);
    await mem.rmdir(`${hp}/.claude-x`);
  }
});

// The second one looks for the first time while the first one is in the middle of its switch.
test("a switch in the middle of another one is told to wait, never that the slot is broken", async () => {
  const has: Files = { ...threeHomes(), [`${hp}/.claude`]: link(home1), [`${hp}/.claude.json`]: link(`${home1}/.claude.json`) };
  const bad: string[] = [];
  await atEveryCall(has, (i) => activate(i, "two"), (i) => activate(i, "three"), 0, (s) => {
    if (s.got.first !== "ok" && s.got.first !== "LOCK_BUSY") bad.push(show(s));
    if (s.got.then !== "ok" && s.got.then !== "LOCK_BUSY") bad.push(show(s));
  });
  none(bad);
});

/** A file system on which the lock of the slot cannot be made, for the reason given. */
const noSlotLock = (mem: Fs, reason: string): Fs =>
  hooked(mem, (op, p) => {
    if (op === "mkdir" && p === `${hp}/.claude-slot.lock`) throw Object.assign(new Error(reason), { code: reason });
  });

test("a writer goes on with the lock of the file alone when the slot lock cannot be made here", async () => {
  const plain: Files = { [`${hp}/.claude`]: { type: "dir" }, [`${hp}/.claude.json`]: signedIn(7) };
  const linked: Files = { ...threeHomes(), [`${hp}/.claude`]: link(home1), [`${hp}/.claude.json`]: link(`${home1}/.claude.json`) };
  const slotPath = `${hp}/.claude-slot.lock`;
  for (const reason of ["EACCES", "EPERM", "EROFS"]) {
    const { inputs, mem } = inMemory("linux", plain);
    assert.equal(await said(claim({ ...inputs, fs: noSlotLock(mem, reason) }, "default", "/x")), "ok", reason);
    assert.match(held(mem)[`.claude/${specName}`] ?? "", /\/x/);
    // not through a link, which somebody else may be able to switch
    const slot = inMemory("linux", linked);
    const fs = noSlotLock(slot.mem, reason);
    const before = held(slot.mem);
    await assert.rejects(claim({ ...slot.inputs, fs }, "default", "/x"), (e: unknown) => e instanceof MultiAccountError && e.code === "IO_ERROR");
    assert.equal(await said(activate({ ...slot.inputs, fs }, "two")), "IO_ERROR", `activate needs the lock: ${reason}`);
    assert.deepEqual(held(slot.mem), before);
  }
  const { inputs, mem } = inMemory("linux", plain);
  assert.equal(await said(claim({ ...inputs, fs: noSlotLock(mem, "ENOSPC") }, "default", "/x")), "IO_ERROR", slotPath);
  const unmanaged: Files = { [`${hp}/.claude/a`]: text("a"), [`${hp}/.claude.json`]: signedIn(7) };
  const other = inMemory("linux", unmanaged);
  assert.equal(await said(adopt({ ...other.inputs, fs: noSlotLock(other.mem, "EACCES") }, "one")), "IO_ERROR", "adopt needs the lock");
  assert.equal(held(other.mem)[".claude/a"], "=a");
});

test("where ~/.claude leads to the home directory itself, adopt says that the slot cannot be adopted", async () => {
  const { inputs, mem } = inMemory("linux", { [`${hp}/.claude`]: link(hp), [`${hp}/.claude.json`]: signedIn(7) });
  const before = held(mem);
  assert.equal(await said(adopt(inputs, "one")), "SLOT_STATE");
  assert.deepEqual(held(mem), before);
  assert.equal(await said(claim(inputs, "default", "/x")), "ok", "a writer takes two locks in that one directory");
});

test("as in a container that mounts only ~/.claude: writers work, adopt does not", { skip: (process.platform === "win32" || process.getuid?.() === 0) && "cannot close a directory here" }, async () => {
  const home = await realpath(await mkdtemp(join(tmpdir(), "ccma-closed-")));
  try {
    await mkdir(join(home, ".claude"));
    await writeFile(join(home, ".claude", "settings.json"), "{}");
    await writeFile(join(home, ".claude.json"), '{"oauthAccount":{"accountUuid":"a","organizationUuid":"o"}}');
    await chmod(home, 0o555);
    const inputs: Inputs = { env: {}, cwd: home, home, platform: "linux", fs: new NodeFs(), clock: { now: () => new Date() }, processTable: { lookup: async () => null }, pidDomain: "linux" };
    assert.equal(await said(claim(inputs, "default", "/x")), "ok");
    assert.equal(await said(confirmLogin(inputs, "default")), "ok");
    assert.equal(await said(unclaim(inputs, "default", "/x")), "ok");
    await assert.rejects(adopt(inputs, "new"), (e: unknown) => e instanceof MultiAccountError && e.code === "IO_ERROR" && e.path === join(home, ".claude-slot.lock"));
  } finally {
    await chmod(home, 0o755);
    await rm(home, { recursive: true, force: true });
  }
});

// A writer in a sandbox where the home directory is read-only, while somebody outside switches ~/.claude.
test("a writer in a sandbox does not write into the account that is switched in meanwhile", async () => {
  const spec = (d: string): FakeEntry => text(`{"version":1,"directories":["${d}"]}`);
  const has: Files = {
    ...threeHomes(),
    [`${hp}/.claude`]: link(home1),
    [`${hp}/.claude.json`]: link(`${home1}/.claude.json`),
    [`${home1}/${specName}`]: spec("/one"),
    [`${home2}/${specName}`]: spec("/two"),
  };
  const two = `${home2.slice(hp.length + 1)}/${specName}`;
  const writers: Record<string, Action> = {
    claim: (i) => claim(i, "default", "/x"),
    confirmLogin: (i) => confirmLogin(i, "default"),
    "claim by its own name": (i) => claim(i, "work", "/x"),
  };
  const bad: string[] = [];
  for (const [name, writer] of Object.entries(writers)) {
    const inside: Action = (i) => writer({ ...i, fs: noSlotLock(i.fs, "EROFS") });
    await atEveryCall(has, inside, (i) => activate(i, "two"), 0, (s) => {
      if (s.got.then !== "ok" || s.got.tree[two] !== s.onlyB[two]) bad.push(`${name} ${show(s)}: the file of two is ${s.got.tree[two]}`);
      for (const p of Object.keys(s.got.tree)) if (p.includes(".lock") || p.includes(".tmp.")) bad.push(`${name} ${show(s)}: left over ${p}`);
    });
  }
  none(bad);
});
