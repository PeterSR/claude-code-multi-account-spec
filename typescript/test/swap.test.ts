// The swap of a handover and project folders that differ only by case (SPEC B4). A port of go/swap_test.go.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { FakeFs, handoverSession, moveSession, MultiAccountError, planMove } from "../src/index.js";
import type { FakeEntry, Fs, Inputs } from "../src/index.js";

const A = "/home/p/.claude-a";
const B = "/home/p/.claude-b";
const id = "s-1";
type Files = Record<string, FakeEntry>;
type Tree = Record<string, string>;
const text = (content: string): FakeEntry => ({ type: "file", content });

/** The destination account on a file system of its own, which can treat case in another way, and which can fail. */
class TwoDisks {
  /** Counts down to the rename that fails; then so does every later one when stuck, and every removal when dead. */
  renames = 0;
  stuck = false;
  dead = false;
  failed = false;
  /** Runs once, when the first file of the source is read. */
  during: (() => Promise<void>) | undefined;
  /** Runs before the first rename (0) and after the nth one that was done. */
  between: ((n: number) => Promise<void>) | undefined;
  /** Every rename that was tried, as [from, to] without the config home. */
  readonly log: [string, string][] = [];
  readonly a: FakeFs;
  readonly b: FakeFs;
  readonly fs: Fs;

  constructor(foldA: boolean, foldB: boolean, a: Files, b: Files) {
    const disk = (root: string, fold: boolean, files: Files): FakeFs => {
      const entries: Files = { "/home/p": { type: "dir" }, [`${root}/.claude.json`]: text("{}") };
      for (const [p, e] of Object.entries(files)) entries[`${root}/${p}`] = e;
      // the entry of the other account, which is looked up below it on the other disk
      if (root !== B) entries[B] = { type: "dir" };
      return new FakeFs({ platform: "linux", caseInsensitive: fold, now: new Date(0), entries });
    };
    this.a = disk(A, foldA, a);
    this.b = disk(B, foldB, b);
    const on = (p: string): FakeFs => (p === B || p.startsWith(`${B}/`) ? this.b : this.a);
    const fail = (code: string): Error => Object.assign(new Error(code), { code });
    const gone = (): void => {
      if (this.failed && this.dead) throw fail("EIO");
    };
    const dev = (p: string, st: Awaited<ReturnType<FakeFs["lstat"]>>): typeof st => (on(p) === this.b ? { ...st, dev: 2 } : st);
    this.fs = {
      caseInsensitive: false,
      lstat: async (p) => (gone(), dev(p, await on(p).lstat(p))),
      stat: async (p) => dev(p, await on(p).stat(p)),
      readdir: (p) => on(p).readdir(p),
      realpath: (p) => on(p).realpath(p),
      readlink: (p) => on(p).readlink(p),
      open: async (p, flags, mode) => {
        const run = this.during;
        if (run && p.endsWith(".claude-a/projects/P/s-1.jsonl")) {
          this.during = undefined;
          await run();
        }
        return on(p).open(p, flags, mode);
      },
      mkdir: (p, mode) => on(p).mkdir(p, mode),
      symlink: (t, p, kind) => on(p).symlink(t, p, kind),
      rmdir: async (p) => (gone(), on(p).rmdir(p)),
      unlink: async (p) => (gone(), on(p).unlink(p)),
      rename: async (from, to) => {
        if (this.log.length === 0) await this.between?.(0);
        this.log.push([from.slice(B.length + 1), to.slice(B.length + 1)]);
        if (this.failed && (this.stuck || this.dead)) throw fail("EIO");
        if (--this.renames === 0) {
          this.failed = true;
          throw fail("EACCES");
        }
        await on(from).rename(from, to);
        await this.between?.(this.log.length);
      },
    };
  }

  get inputs(): Inputs {
    return { env: {}, cwd: "/home/p", home: "/home/p", platform: "linux", fs: this.fs, clock: { now: () => new Date(0) } };
  }
}

/** What a disk holds below the config home, with the content of files and the targets of links. */
function held(m: FakeFs, root: string): Tree {
  const out: Tree = {};
  for (const [p, e] of Object.entries(m.dump())) {
    if (!p.startsWith(`${root}/`)) continue;
    out[p.slice(root.length + 1)] = e.content !== undefined ? `=${e.content}` : e.target !== undefined ? `->${e.target}` : "dir";
  }
  return out;
}

async function caught(p: Promise<unknown>): Promise<MultiAccountError | null> {
  try {
    await p;
    return null;
  } catch (e) {
    assert.ok(e instanceof MultiAccountError, String(e));
    return e;
  }
}

const fails = async (p: Promise<unknown>, code: string, path: string | null): Promise<void> => {
  const e = await caught(p);
  assert.deepEqual([e?.code, e?.path ?? null], [code, path], e?.message);
};

test("a session made in the destination during the copy is not replaced", async () => {
  const a: Files = { "projects/P/s-1.jsonl": text("1\n2\n"), "tasks/s-1/a": text("new") };
  for (const made of ["projects/P/s-1.jsonl", "tasks/s-1/a"]) {
    const d = new TwoDisks(false, false, a, {});
    d.during = async () => {
      const parts = made.split("/").slice(0, -1);
      for (let i = 1; i <= parts.length; i++) await d.b.mkdir(`${B}/${parts.slice(0, i).join("/")}`, 0o700).catch(() => undefined);
      const h = await d.b.open(`${B}/${made}`, ["CREAT_EXCL_WRONLY"]);
      await h.write(new TextEncoder().encode("theirs"));
      await h.close();
    };
    await fails(handoverSession(d.inputs, id, "a", "b", { overwrite: true }), "SESSION_EXISTS", null);
    const after = held(d.b, B);
    assert.equal(after[made], "=theirs");
    assert.ok(Object.keys(after).length <= 5, JSON.stringify(after));
  }
});

describe("a swap that stops", () => {
  const a: Files = {
    "projects/P/s-1.jsonl": text("1\n2\n"),
    "projects/P/s-1/tool": text("new"),
    "tasks/s-1/a": text("new"),
    "projects/Q/s-1.jsonl": text("q\n"),
  };
  const b: Files = {
    "projects/P/s-1.jsonl": text("1\n"),
    "projects/P/s-1/tool": text("old"),
    "tasks/s-1/a": text("old"),
    "file-history/s-1/v": text("old"),
    "projects/P/other.jsonl": text("o"),
  };
  // whichever rename fails: the destination is as it was, or the error says where the old copy is; and when the
  // process ends there, nothing is lost and the same move succeeds afterwards
  for (const how of ["once", "stuck", "dead"]) {
    test(how, async () => {
      let stopped = 0;
      for (let n = 1; ; n++) {
        const d = new TwoDisks(false, false, a, b);
        [d.renames, d.stuck, d.dead] = [n, how === "stuck", how === "dead"];
        const before = held(d.b, B);
        const e = await caught(handoverSession(d.inputs, id, "a", "b", { fastForward: true }));
        if (!d.failed) {
          assert.equal(e, null);
          assert.equal(stopped, 8); // four that go and four that come
          break;
        }
        stopped++;
        assert.equal(e?.code, "IO_ERROR", `${how} ${n}: ${e?.message}`);
        const after = held(d.b, B);
        if (how === "once") assert.deepEqual(after, before, `${n}`);
        // each old file is where it was, or beside it
        for (const [p, c] of Object.entries(before)) {
          const found =
            after[p] === c ||
            Object.entries(after).some(([q, x]) => {
              const m = /^(.*?)\.old\.[^/]*(\/.*)?$/.exec(q);
              return m !== null && `${m[1]}${m[2] ?? ""}` === p && x === c;
            });
          assert.ok(found, `${how} ${n}: ${p} is lost: ${JSON.stringify(after)}`);
        }
        if (how === "stuck" && n > 1) {
          assert.ok(e.path?.includes(".old."), `${n}: ${e.message}`);
          await d.b.lstat(e.path as string);
        }
        if (how === "dead") {
          d.failed = false;
          await handoverSession(d.inputs, id, "a", "b", { fastForward: true });
          const got = held(d.b, B);
          for (const [p, f] of Object.entries(a)) assert.equal(got[p], `=${f.content}`, `after stopping at ${n}: ${p}`);
        }
      }
    });
  }
});

test("two folders of the source that differ by case do not fit into a destination that ignores it", async () => {
  const dests: Files[] = [{}, { "projects/x/f": text("f") }, { "projects/-dev/f": text("f") }, { "projects/-DEV/s-1.jsonl": text("1\n") }];
  for (const b of dests) {
    const d = new TwoDisks(false, true, { "projects/-Dev/s-1.jsonl": text("1\n2\n"), "projects/-dev/s-1.jsonl": text("1\n3\n") }, b);
    const before = held(d.b, B);
    await fails(handoverSession(d.inputs, id, "a", "b", { overwrite: true }), "DESTINATION_BLOCKED", `${B}/projects/-dev`);
    assert.deepEqual(held(d.b, B), before);
    if ("projects/-dev" in before || "projects/-DEV" in before) {
      await fails(planMove(d.inputs, `a:${id}`, "b"), "DESTINATION_BLOCKED", `${B}/projects/-dev`);
    } else {
      // it shows only when the folders are made
      assert.equal((await planMove(d.inputs, `a:${id}`, "b")).targetHolds, "none");
    }
  }
});

/** Writes a file in the destination as another program would, adding to what is there. */
async function add(m: FakeFs, path: string, line: string): Promise<void> {
  const was = held(m, B)[path];
  if (was !== undefined) await m.unlink(`${B}/${path}`);
  const h = await m.open(`${B}/${path}`, ["CREAT_EXCL_WRONLY"]);
  await h.write(new TextEncoder().encode(`${was?.slice(1) ?? ""}${line}`));
  await h.close();
}

const transcript = "projects/P/s-1.jsonl";
const source: Files = { [transcript]: text("1\n2\n"), "projects/P/s-1/tool": text("new"), "tasks/s-1/a": text("new") };
const older: Files = { [transcript]: text("1\n"), "projects/P/s-1/tool": text("old"), "tasks/s-1/a": text("old") };
const renamed = (from: string, to: string): string => (from.includes(".tmp.") ? "in" : to.includes(".old.") ? "aside" : "back");

test("transcripts step aside last and come in first", async () => {
  const d = new TwoDisks(false, false, source, older);
  await handoverSession(d.inputs, id, "a", "b", { fastForward: true });
  const order = d.log.map(([from, to]) => `${renamed(from, to)} ${from.split(".tmp.")[0]}`);
  assert.equal(order.length, 6);
  assert.equal(order[2], `aside ${transcript}`);
  assert.equal(order[3], `in ${transcript}`);
});

test("a swap is undone in reverse", async () => {
  const d = new TwoDisks(false, false, source, older);
  d.renames = 6; // the last one
  await fails(handoverSession(d.inputs, id, "a", "b", { fastForward: true }), "IO_ERROR", `${B}/tasks/s-1`);
  const done = d.log.slice(0, 5);
  assert.deepEqual(d.log.slice(6), done.map(([from, to]): [string, string] => [to, from]).reverse());
});

test("a session written in the destination during the copy, where an old one was, is not lost", async () => {
  const d = new TwoDisks(false, false, source, older);
  d.during = () => add(d.b, transcript, "theirs\n");
  await fails(handoverSession(d.inputs, id, "a", "b", { fastForward: true }), "SESSION_DIVERGED", `${B}/${transcript}`);
  assert.deepEqual(held(d.b, B)[transcript], "=1\ntheirs\n");
  assert.ok(Object.keys(held(d.b, B)).every((p) => !p.includes(".old.") && !p.includes(".tmp.")));
});

test("overwrite does not compare", async () => {
  const d = new TwoDisks(false, false, source, older);
  d.during = () => add(d.b, transcript, "theirs\n");
  await handoverSession(d.inputs, id, "a", "b", { overwrite: true });
  assert.equal(held(d.b, B)[transcript], "=1\n2\n");
});

// not between the look at a location and the rename to it: that moment cannot be closed
test("a line added to the destination between any two steps of the swap is not lost", async () => {
  const codes = new Set<string>();
  for (let n = 0; n <= 6; n++) {
    const d = new TwoDisks(false, false, source, older);
    d.between = async (at) => {
      if (at === n) await add(d.b, transcript, "added\n");
    };
    const e = await caught(handoverSession(d.inputs, id, "a", "b", { fastForward: true }));
    const after = held(d.b, B);
    assert.ok(Object.values(after).some((c) => c.includes("added\n")), `${n}: ${e?.message} ${JSON.stringify(after)}`);
    codes.add(e?.code ?? "done");
    // where it was made after the old one stepped aside, the old one stays beside it and is named
    if (e?.code === "IO_ERROR") {
      assert.ok(e.path?.startsWith(`${B}/${transcript}.old.`), e.message);
      assert.equal(after[(e.path as string).slice(B.length + 1)], "=1\n", `${n}`);
      assert.equal(after[transcript], "=added\n", `${n}`);
    }
  }
  // before the transcript steps aside it is compared; after that the place is taken
  assert.deepEqual([...codes].sort(), ["IO_ERROR", "SESSION_DIVERGED", "done"]);
});

test("a location that cannot be looked at is not renamed back to", async () => {
  const d = new TwoDisks(false, false, source, older);
  d.renames = 4; // the first one that comes in
  const lstat = d.fs.lstat;
  d.fs.lstat = async (p) => {
    if (d.failed && p === `${B}/${transcript}`) throw Object.assign(new Error("EACCES"), { code: "EACCES" });
    return lstat(p);
  };
  const e = await caught(handoverSession(d.inputs, id, "a", "b", { fastForward: true }));
  assert.equal(e?.code, "IO_ERROR");
  assert.ok(e.path?.startsWith(`${B}/${transcript}.old.`), e.message);
});

test("every old copy that cannot be put back is named", async () => {
  const d = new TwoDisks(false, false, source, older);
  [d.renames, d.stuck] = [4, true];
  const e = await caught(handoverSession(d.inputs, id, "a", "b", { fastForward: true }));
  const left = Object.keys(held(d.b, B)).filter((p) => /\.old\.[^/]*$/.test(p));
  assert.equal(left.length, 3);
  for (const p of left) assert.ok(e?.message.includes(`${B}/${p}`), e?.message);
});

// A small seeded generator, so that a failure can be repeated.
function random(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Folder names that differ by case on either side: the source stays as it is, an error changes nothing, and after
// success every file of the source is in the destination and nothing older is left of the session.
test("a handover on many machines", async () => {
  const rounds = process.env["MULTIACCOUNT_LONG"] ? 100_000 : 1000;
  const next = random(5);
  const int = (n: number): number => Math.floor(next() * n);
  const pick = <T>(...of: T[]): T => of[int(of.length)] as T;
  let moved = 0;
  const codes: Record<string, number> = {};
  for (let round = 0; round < rounds; round++) {
    const [foldA, foldB] = [int(2) === 0, int(2) === 0];
    const side = (fold: boolean): Files => {
      const m: Files = {};
      const used = new Set<string>();
      for (const slug of [pick("dev", "Dev", "DEV"), pick("dev", "Dev", "DEV"), "x"]) {
        const key = fold ? slug.toLowerCase() : slug;
        if (used.has(key)) continue;
        used.add(key);
        const dir = `projects/${slug}`;
        const k = int(8);
        if (k === 1) m[dir] = { type: "symlink", target: "/home/p/far" };
        else if (k === 2) m[dir] = { type: "dir", unreadable: true };
        else if (k === 3) m[`${dir}/other.jsonl`] = text("o");
        else if (k > 3) {
          if (int(4) > 0) m[`${dir}/${id}.jsonl`] = text(pick("1\n", "1\n", "1\n2\n", "1\n2\n", "1\n2\n3\n", "9\n"));
          if (int(3) === 0) m[`${dir}/${id}/${pick("f", "g")}`] = text(pick("a", "b"));
          if (int(12) === 0) {
            m[`${dir}/${id}/shut`] = { type: "dir", unwritable: true };
            m[`${dir}/${id}/shut/f`] = text("s");
          }
        }
      }
      for (const kind of ["file-history", "session-env", "tasks"]) {
        const k = int(9);
        if (k === 0) m[`${kind}/${id}/f`] = text(pick("a", "b"));
        else if (k === 1) m[`${kind}/${id}`] = { type: "symlink", target: "/home/p/far" };
        else if (k === 2) {
          m[kind] = { type: "dir", unwritable: true };
          m[`${kind}/${id}/f`] = text("a");
        }
      }
      return m;
    };
    const d = new TwoDisks(foldA, foldB, side(foldA), side(foldB));
    const [src, dst] = [held(d.a, A), held(d.b, B)];
    const way = pick("overwrite", "fastForward", "move", "plain");
    let done: { copied: string[]; skipped: string[] } | null = null;
    const e = await caught(
      (async () => {
        done =
          way === "move"
            ? await moveSession(d.inputs, `a:${id}`, "b")
            : await handoverSession(d.inputs, id, "a", "b", { overwrite: way === "overwrite", fastForward: way === "fastForward" });
      })(),
    );
    const after = held(d.b, B);
    const context = (what: string): string =>
      `round ${round}, ${way}, case ignored ${foldA} ${foldB}: ${what}\n${e?.message}\n${JSON.stringify({ src, dst, after, done })}`;
    assert.deepEqual(held(d.a, A), src, context("the source has changed"));
    if (e !== null) {
      codes[e.code] = (codes[e.code] ?? 0) + 1;
      assert.deepEqual(after, dst, context("an error that changed something"));
      continue;
    }
    moved++;
    const skipped = (done as unknown as { skipped: string[] }).skipped;
    const key = (p: string): string => (foldB ? p.toLowerCase() : p);
    const now: Tree = {};
    for (const [p, c] of Object.entries(after)) {
      assert.ok(!p.includes(".tmp."), context(`left over: ${p}`));
      if (!p.includes(".old.")) now[key(p)] = c;
    }
    const ours = (p: string): boolean => p.includes(`/${id}.jsonl`) || p.includes(`/${id}/`);
    // of a folder that is no location: a link, or closed
    const inside = (p: string): boolean => skipped.some((s) => p === s || p.startsWith(`${s}/`));
    const wanted: Tree = {};
    for (const [p, c] of Object.entries(src)) {
      if (!ours(p) || !c.startsWith("=") || inside(p)) continue;
      wanted[key(p)] = c;
      assert.equal(now[key(p)], c, context(`not in the destination: ${p}`));
    }
    for (const [p, c] of Object.entries(now)) {
      if (ours(p) && c.startsWith("=")) assert.ok(p in wanted, context(`still in the destination: ${p}`));
    }
    // what is not of the session stays
    for (const [p, c] of Object.entries(dst)) {
      if (!ours(p) && c !== "dir" && !p.endsWith(`/${id}`)) assert.equal(now[key(p)], c, context(`gone from the destination: ${p}`));
    }
    if (way !== "fastForward" && way !== "move") continue;
    // and nothing newer was replaced
    for (const [p, c] of Object.entries(dst)) {
      if (p.endsWith(`/${id}.jsonl`) && c !== "dir" && !c.startsWith("->")) {
        assert.ok(now[key(p)]?.startsWith(c), context(`a transcript that was no prefix: ${p}`));
      }
    }
  }
  assert.ok(
    moved >= rounds / 10 && codes["DESTINATION_BLOCKED"] && codes["SESSION_DIVERGED"] && codes["IO_ERROR"],
    `the sample shows too little: ${moved} moved, ${JSON.stringify(codes)}`,
  );
});
