// What is done under a lock: looking again (SPEC A3), undoing, and locks that stay. A port of go/lock_test.go.
import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, realpath, rename, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, test } from "node:test";
import {
  activate,
  addAlias,
  adopt,
  claim,
  clearLimited,
  confirmLogin,
  create,
  FakeFs,
  handoverSession,
  homes,
  markLimited,
  MultiAccountError,
  NodeFs,
  osDirs,
  removeAlias,
  renameAlias,
  slot,
  specFile,
  unclaim,
  updateSpecFile,
} from "../src/index.js";
import type { FakeEntry, Fs, Inputs, Platform } from "../src/index.js";

const hp = "/home/p";
const homesDir = `${hp}/.local/share/claude-code-multi-account/homes`;
const home1 = `${homesDir}/h.000000000001`;
const home2 = `${homesDir}/h.000000000002`;
const home3 = `${homesDir}/h.000000000003`;
type Files = Record<string, FakeEntry>;

const text = (content: string): FakeEntry => ({ type: "file", content });
const link = (target: string): FakeEntry => ({ type: "symlink", target });
const uuidOf = (n: number): string => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const signedIn = (n: number): FakeEntry => text(JSON.stringify({ oauthAccount: { accountUuid: uuidOf(n), organizationUuid: uuidOf(n) } }));

/** Puts an entry there, as somebody else would. */
const load = (fs: FakeFs, path: string, e: FakeEntry): void => (fs as unknown as { load(p: string, e: FakeEntry): void }).load(path, e);

function inMemory(platform: Platform, entries: Files, home = hp): { inputs: Inputs; mem: FakeFs } {
  const mem = new FakeFs({ platform, now: new Date(0), entries });
  return { inputs: { env: {}, cwd: home, home, platform, fs: mem, clock: { now: () => new Date(0) } }, mem };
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

const slotted = (files: Files): Files => ({ ...files, [`${hp}/.claude`]: link(home1), [`${hp}/.claude.json`]: link(`${home1}/.claude.json`) });

/** Calls through to `mem`, with some methods replaced. */
function over(mem: Fs, replaced: Partial<Fs>): Fs {
  return {
    caseInsensitive: mem.caseInsensitive,
    lstat: (p) => mem.lstat(p),
    stat: (p) => mem.stat(p),
    readlink: (p) => mem.readlink(p),
    readdir: (p) => mem.readdir(p),
    realpath: (p) => mem.realpath(p),
    open: (p, f, m) => mem.open(p, f, m),
    mkdir: (p, m) => mem.mkdir(p, m),
    rename: (a, b) => mem.rename(a, b),
    symlink: (t, p, k) => mem.symlink(t, p, k),
    rmdir: (p) => mem.rmdir(p),
    unlink: (p) => mem.unlink(p),
    ...replaced,
  };
}

/** A file system on which something else happens while an operation waits for its lock. */
function waiting(mem: Fs, meanwhile: () => Promise<void>): { fs: Fs; waited: () => number } {
  let n = 0;
  let busy = false;
  const fs = over(mem, {
    mkdir: async (p, mode) => {
      if (p.endsWith(".lock") && !busy) {
        busy = true;
        n++;
        await meanwhile();
        busy = false;
      }
      return mem.mkdir(p, mode);
    },
  });
  return { fs, waited: () => n };
}

const code = async (p: Promise<unknown>): Promise<string> => {
  try {
    await p;
    return "";
  } catch (e) {
    if (!(e instanceof MultiAccountError)) throw e;
    return e.code;
  }
};

const fails = (p: Promise<unknown>, want: string, path: string): Promise<void> =>
  assert.rejects(p, (e: unknown) => {
    assert.ok(e instanceof MultiAccountError, String(e));
    assert.deepEqual([e.code, e.path], [want, path], e.message);
    return true;
  });

function noLeftovers(mem: FakeFs): void {
  assert.deepEqual(
    Object.keys(mem.dump()).filter((p) => p.endsWith(".lock") || p.includes(".tmp.")),
    [],
  );
}

async function content(fs: Fs, path: string): Promise<string> {
  const h = await fs.open(path, ["RDONLY"]);
  try {
    return Buffer.from(await h.read(1 << 20)).toString();
  } finally {
    await h.close();
  }
}

const namesOf = async (inputs: Inputs, dir: string): Promise<string> =>
  (await homes(inputs)).find((h) => h.configDir === dir)?.aliases.join(" ") ?? "none";

const jobToTwo = async (inputs: Inputs): Promise<void> => {
  await removeAlias(inputs, "job");
  await addAlias(inputs, "two", "job");
};
const specOf = async (inputs: Inputs, ref: string): Promise<string> => JSON.stringify(await specFile(inputs, ref));
const signIn = async (inputs: Inputs): Promise<void> => load(inputs.fs as FakeFs, `${home1}/.claude.json`, signedIn(3));
const until = new Date(1_000_000).toISOString();
async function limitsAt(inputs: Inputs, n: number): Promise<number> {
  const path = `${osDirs(inputs).state}/limits/${uuidOf(n)}.${uuidOf(n)}.json`;
  const found = await content(inputs.fs, path).catch(() => "");
  return found.split('"window"').length - 1;
}

interface Row {
  has: () => Files;
  meanwhile: (inputs: Inputs) => Promise<unknown>;
  run: (inputs: Inputs, plain: Inputs) => Promise<unknown>;
  code?: string;
  check: (inputs: Inputs) => Promise<string>;
  want: string;
}

const rows: Record<string, Row> = {
  adopt: {
    has: () => ({ [`${hp}/.claude/projects/P/s.jsonl`]: text("1"), [`${hp}/.claude.json`]: signedIn(1) }),
    meanwhile: (i) => adopt({ ...i, homeId: () => "h.000000000001" }, "first"),
    run: (i) => adopt({ ...i, homeId: () => "h.000000000002" }, "second"),
    code: "SLOT_STATE",
    check: async (i) => {
      const s = await slot(i);
      return `${s.state} ${s.name ?? "none"} ${await content(i.fs, `${home1}/.claude.json`)}`;
    },
    want: `managed first ${signedIn(1).content}`,
  },
  "activate, with a session in the account that is in the slot by now": {
    // a session nobody can rule out
    has: () => ({ ...slotted(threeHomes()), [`${home3}/sessions/12.json`]: { type: "file", unreadable: true } }),
    meanwhile: (i) => activate(i, "three"),
    run: (i) => activate(i, "two"),
    code: "SESSION_LIVE",
    check: async (i) => (await slot(i)).name ?? "none",
    want: "three",
  },
  "activate, by a name that leads elsewhere by now": {
    has: () => slotted(threeHomes()),
    meanwhile: jobToTwo,
    run: (i) => activate(i, "job"),
    check: (i) => i.fs.readlink(`${hp}/.claude`),
    want: home2,
  },
  "removeAlias, two of the last two": {
    has: threeHomes,
    meanwhile: (i) => removeAlias(i, "work"),
    run: (i) => removeAlias(i, "job"),
    code: "LAST_ALIAS",
    check: (i) => namesOf(i, home1),
    want: "job",
  },
  "renameAlias, twice the same": {
    has: threeHomes,
    meanwhile: (i) => renameAlias(i, "job", "one"),
    run: (i) => renameAlias(i, "job", "other"),
    code: "ACCOUNT_NOT_FOUND",
    check: (i) => namesOf(i, home1),
    want: "one work",
  },
  addAlias: {
    has: threeHomes,
    meanwhile: jobToTwo,
    run: (i) => addAlias(i, "job", "new"),
    check: async (i) => `${await namesOf(i, home1)}, ${await namesOf(i, home2)}`,
    want: "work, job new two",
  },
  claim: {
    has: threeHomes,
    meanwhile: (i) => claim(i, "two", "/srv/x"),
    run: (i) => claim(i, "work", "/srv/x"),
    code: "CLAIM_CONFLICT",
    check: (i) => specOf(i, "work"),
    want: "null",
  },
  "claim, by a name that leads elsewhere by now": {
    has: threeHomes,
    meanwhile: jobToTwo,
    run: (i) => claim(i, "job", "/srv/x"),
    check: async (i) => (await specOf(i, "work")) + (await specOf(i, "two")),
    want: 'null{"version":1,"directories":["/srv/x"]}',
  },
  unclaim: {
    has: () => ({
      ...threeHomes(),
      [`${home1}/.claude-code-multi-account.json`]: text('{"version":1,"directories":["/srv/x"]}'),
      [`${home2}/.claude-code-multi-account.json`]: text('{"version":1,"directories":["/srv/x"]}'),
    }),
    meanwhile: jobToTwo,
    run: (i) => unclaim(i, "job", "/srv/x"),
    check: async (i) => (await specOf(i, "work")) + (await specOf(i, "two")),
    want: '{"version":1,"directories":["/srv/x"]}{"version":1,"directories":[]}',
  },
  updateSpecFile: {
    has: threeHomes,
    meanwhile: jobToTwo,
    run: (i) => updateSpecFile(i, "job", { label: "x" }),
    check: async (i) => (await specOf(i, "work")) + (await specOf(i, "two")),
    want: 'null{"version":1,"label":"x"}',
  },
  confirmLogin: {
    has: threeHomes,
    meanwhile: signIn,
    run: async (i) => assert.equal((await confirmLogin(i, "work")).login.accountUuid, uuidOf(3)),
    check: (i) => specOf(i, "work"),
    want: `{"version":1,"login":{"accountUuid":"${uuidOf(3)}","organizationUuid":"${uuidOf(3)}"}}`,
  },
  markLimited: {
    has: threeHomes,
    meanwhile: signIn,
    run: (i) => markLimited(i, "work", { window: "w", until }),
    check: async (i) => `${await limitsAt(i, 1)}${await limitsAt(i, 3)}`,
    want: "01",
  },
  clearLimited: {
    has: threeHomes,
    meanwhile: async (i) => {
      await markLimited(i, "three", { window: "w", until });
      await signIn(i);
    },
    run: async (i, plain) => {
      await markLimited(plain, "work", { window: "w", until });
      await clearLimited(i, "work", "w", null);
    },
    check: async (i) => `${await limitsAt(i, 1)}${await limitsAt(i, 3)}`,
    want: "10",
  },
};

describe("an operation decides on what it sees once it has the lock", () => {
  for (const [name, row] of Object.entries(rows)) {
    test(name, async () => {
      const { inputs, mem } = inMemory("linux", row.has());
      let done = false;
      const f = waiting(mem, async () => {
        if (done) return;
        done = true;
        await row.meanwhile(inputs);
      });
      assert.equal(await code(row.run({ ...inputs, fs: f.fs }, inputs)), row.code ?? "");
      assert.ok(done, "no lock was taken");
      assert.equal(await row.check(inputs), row.want);
      noLeftovers(mem);
    });
  }
});

test("a reference that leads to another home at every look ends as a lock that cannot be had", async () => {
  const { inputs, mem } = inMemory("linux", threeHomes());
  let n = 0;
  const f = waiting(mem, async () => {
    await removeAlias(inputs, "job");
    await addAlias(inputs, n++ % 2 === 0 ? "two" : "work", "job");
  });
  await assert.rejects(claim({ ...inputs, fs: f.fs }, "job", "/srv/x"), (e: unknown) => {
    assert.ok(e instanceof MultiAccountError, String(e));
    assert.equal(e.code, "LOCK_BUSY", e.message);
    assert.ok(e.path?.endsWith(".claude-code-multi-account.json.lock"), String(e.path));
    return true;
  });
  assert.ok(f.waited() > 1 && f.waited() <= 20, String(f.waited()));
  noLeftovers(mem);
});

test("two that adopt at the same time: one does it, the other is told, and nothing is lost", { skip: process.platform === "win32" && "the paths are of Linux" }, async () => {
  const root = await realpath(await mkdtemp(join(tmpdir(), "multi-account-adopt-")));
  try {
    for (let i = 0; i < 20; i++) {
      const home = join(root, `m${i}`);
      const files = { ".claude/projects/P/s.jsonl": "1", ".claude.json": signedIn(1).content as string };
      for (const [p, c] of Object.entries(files)) {
        await mkdir(dirname(join(home, p)), { recursive: true });
        await writeFile(join(home, p), c);
      }
      const inputs: Inputs = {
        env: {},
        cwd: home,
        home,
        platform: "linux",
        fs: new NodeFs({ caseInsensitive: false }),
        clock: { now: () => new Date(), sleep: (ms: number) => new Promise((r) => setTimeout(r, ms)) },
        lockWaitMs: 5000,
        processTable: { lookup: async () => null },
      };
      const got = await Promise.all(["one", "two"].map((n) => code(adopt(inputs, n))));
      assert.equal(got.filter((c) => c === "").length, 1, JSON.stringify(got));
      assert.equal((await slot(inputs)).state, "managed");
      for (const [p, c] of Object.entries(files)) assert.equal(await readFile(join(home, p), "utf8"), c, p);
    }
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

/** Fails one changing operation, the n-th, or with `rest` also every later one. */
function breaks(mem: FakeFs, n: number, rest: boolean, at?: () => Promise<void>): { fs: Fs; failed: () => boolean } {
  let left = n;
  let failed = false;
  const change = async (p: string): Promise<void> => {
    if (p.endsWith(".lock")) return;
    if (--left === 0 || (failed && rest)) {
      if (!failed) await at?.();
      failed = true;
      throw Object.assign(new Error(`EIO: ${p}`), { code: "EIO" });
    }
  };
  const fs = over(mem, {
    mkdir: async (p, m) => (await change(p), mem.mkdir(p, m)),
    rename: async (a, b) => (await change(a), mem.rename(a, b)),
    symlink: async (t, p, k) => (await change(p), mem.symlink(t, p, k)),
    unlink: async (p) => (await change(p), mem.unlink(p)),
    rmdir: async (p) => (await change(p), mem.rmdir(p)),
  });
  return { fs, failed: () => failed };
}

describe("activate switches both links or none, or says which one is wrong", () => {
  for (const platform of ["linux", "win32"] as const) {
    test(platform, async () => {
      const p = (s: string): string =>
        platform === "win32" ? `C:${s.replace("/.local/share/", "/AppData/Local/").replaceAll("/", "\\")}` : s;
      const to = (s: string): FakeEntry => ({ type: platform === "win32" ? "junction" : "symlink", target: p(s) });
      const [l, j] = [p(`${hp}/.claude`), p(`${hp}/.claude.json`)];
      const was: [string, string][] = [[l, p(home1)], [j, p(`${home1}/.claude.json`)]];
      for (const rest of [false, true]) {
        for (let n = 1; ; n++) {
          const { inputs, mem } = inMemory(
            platform,
            {
              [p(`${home1}/.claude.json`)]: signedIn(1),
              [p(`${home2}/.claude.json`)]: signedIn(2),
              [p(`${hp}/.claude-one`)]: to(home1),
              [p(`${hp}/.claude-two`)]: to(home2),
              [l]: to(home1),
              [j]: { type: "symlink", target: p(`${home1}/.claude.json`) },
            },
            p(hp),
          );
          const f = breaks(mem, n, rest);
          let err: unknown = null;
          await activate({ ...inputs, fs: f.fs }, "two").catch((e: unknown) => (err = e));
          if (!f.failed()) {
            assert.equal(err, null, `${n}`);
            assert.ok(n >= 4, `${n}`);
            break;
          }
          assert.ok(err instanceof MultiAccountError, `${n}: ${String(err)}`);
          for (const [at, target] of was) {
            const now = await mem.readlink(at).catch(() => "nothing");
            if (now === target) continue;
            assert.ok(rest, `${n}: ${at} leads to ${now}: ${err.message}`);
            assert.equal(err.code, "IO_ERROR", `${n}: ${err.message}`);
            assert.ok(err.message.includes(at) && err.message.includes(target), `${n}: ${at} leads to ${now}: ${err.message}`);
          }
          if (!rest) assert.deepEqual((await mem.readdir(p(hp))).filter((x) => x.includes(".tmp.")), [], `${n}`);
        }
      }
    });
  }
});

test("what somebody else has put at ~/.claude.json meanwhile is not replaced when the first link goes back", async () => {
  const { inputs, mem } = inMemory("linux", slotted(threeHomes()));
  const j = `${hp}/.claude.json`;
  const f = breaks(mem, 3, false, async () => load(mem, j, text("theirs"))); // at the new ~/.claude
  await fails(activate({ ...inputs, fs: f.fs }, "two"), "IO_ERROR", j);
  assert.equal(await content(mem, j), "theirs");
});

test("adopt that cannot go back says where the data is, and what others made meanwhile stays", async () => {
  const config = '{"projects":{}}';
  const machines: Files[] = [
    { [`${hp}/.claude/projects/P/s.jsonl`]: text("1"), [`${hp}/.claude.json`]: text(config) },
    { [`${hp}/.claude.json`]: text(config) },
  ];
  for (const has of machines) {
    for (const made of ["", `${hp}/.claude`, `${hp}/.claude.json`]) {
      for (const rest of [false, true]) {
        for (let n = 1; ; n++) {
          const { inputs, mem } = inMemory("linux", has);
          let theirs = false;
          const f = breaks(mem, n, rest, async () => {
            if (made === "") return;
            const st = await mem.lstat(made).catch(() => null);
            if (st?.type === "symlink") await mem.unlink(made); // the one that was just made
            if ((await mem.lstat(made).catch(() => null)) === null) {
              theirs = true;
              load(mem, made, text("theirs"));
            }
          });
          let err: unknown = null;
          await adopt({ ...inputs, fs: f.fs, homeId: () => "h.000000000001" }, "work").catch((e: unknown) => (err = e));
          if (!f.failed()) {
            assert.equal(err, null, `${n}`);
            assert.ok(n >= 6, `${n}`);
            break;
          }
          const at = `${n} ${made} ${rest}: ${String(err)}`;
          assert.ok(err instanceof MultiAccountError, at);
          const after = mem.dump();
          if (theirs) assert.equal(after[made]?.content, "theirs", at);
          let first = "";
          for (const [p, e] of Object.entries(has)) {
            if (after[p]?.content === e.content) continue;
            assert.ok(rest || theirs, `${at}: ${p} did not go back`);
            const now = Object.keys(after).find((q) => after[q]?.content === e.content) ?? "";
            let where = now;
            // the directory is named, not what is in it
            if (p !== `${hp}/.claude.json`) first = where = home1;
            else if (first === "") first = where;
            assert.ok(now !== "" && err.code === "IO_ERROR" && err.message.includes(where), `${at}: ${p} is at ${now}`);
          }
          if (first !== "") assert.equal(err.path, first, at);
        }
      }
    }
  }
});

test("a lock that cannot be removed does not make a failure of what was done", async () => {
  const { inputs, mem } = inMemory("linux", threeHomes());
  const fs = over(mem, {
    rmdir: async (p) => {
      if (p.endsWith(".lock")) throw Object.assign(new Error("EACCES"), { code: "EACCES" });
      return mem.rmdir(p);
    },
  });
  const i = { ...inputs, fs };
  await create(i, "new");
  await claim(i, "work", "/srv/x");
  await removeAlias(i, "job");
  await fails(claim(i, "work", "/srv/y"), "LOCK_BUSY", `${home1}/.claude-code-multi-account.json.lock`);
});

test("a socket is no regular file", { skip: process.platform === "win32" }, async (t) => {
  const root = await realpath(await mkdtemp(join(tmpdir(), "s"))); // the path of a socket has to be short
  const server = createServer();
  try {
    for (const [p, c] of [[".claude-a/projects/P/s-1.jsonl", "1"], [".claude-a/tasks/s-1/a", "a"], [".claude-b/.claude.json", "{}"]] as const) {
      await mkdir(dirname(join(root, p)), { recursive: true });
      await writeFile(join(root, p), c);
    }
    await new Promise<void>((ok, no) => server.once("error", no).listen(join(root, "s"), ok));
    const socket = join(root, ".claude-a/tasks/s-1/socket");
    await rename(join(root, "s"), socket).catch(() => t.skip("cannot move a socket"));
    const fs = new NodeFs({ caseInsensitive: false });
    assert.equal((await fs.stat(socket)).type, "device");
    const res = await handoverSession(
      { env: {}, cwd: root, home: root, platform: "linux", fs, clock: { now: () => new Date() }, processTable: { lookup: async () => null } },
      "s-1",
      "a",
      "b",
    );
    assert.deepEqual(res.skipped, ["tasks/s-1/socket"]);
    assert.equal(res.copied.length, 2);
  } finally {
    server.close();
    await rm(root, { recursive: true, force: true });
  }
});
