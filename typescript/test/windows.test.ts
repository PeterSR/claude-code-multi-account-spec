// The active slot (SPEC B7) on a real Windows, with its junctions and file links.
import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, readFile, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { activate, adopt, create, NodeFs, slot } from "../src/index.js";
import type { Inputs } from "../src/index.js";

test("the slot on Windows", { skip: process.platform !== "win32" }, async () => {
  const home = await realpath(await mkdtemp(join(tmpdir(), "multi-account-slot-")));
  try {
    await mkdir(join(home, ".claude"));
    await writeFile(join(home, ".claude", "settings.json"), "{}");
    await writeFile(join(home, ".claude.json"), '{"first":1}');
    const inputs: Inputs = {
      env: {},
      cwd: home,
      home,
      platform: "win32",
      fs: new NodeFs({ caseInsensitive: true }),
      clock: { now: () => new Date("2026-12-01T00:00:00Z") },
      canCreateSymlinks: true,
    };
    const other = await create(inputs, "other");
    await writeFile(join(other.configDir, ".claude.json"), '{"second":2}');

    const adopted = await adopt(inputs, "work");
    assert.deepEqual([adopted.state, adopted.name], ["managed", "work"]);
    assert.equal(await readFile(join(home, ".claude", "settings.json"), "utf8"), "{}");
    for (const name of ["other", "work", "other", "work"]) {
      const content = name === "work" ? '{"first":1}' : '{"second":2}';
      assert.equal((await activate(inputs, name)).name, name);
      const now = await slot(inputs);
      assert.deepEqual([now.state, now.name], ["managed", name]);
      assert.equal(await readFile(join(home, ".claude.json"), "utf8"), content);
      assert.equal(await readFile(join(home, ".claude", ".claude.json"), "utf8"), content);
    }
    assert.equal(await readFile(join(home, ".claude", "settings.json"), "utf8"), "{}");
    assert.deepEqual((await readdir(home)).filter((n) => n.includes(".tmp.") || n.endsWith(".lock")), []);
  } finally {
    await rm(home, { recursive: true, force: true });
  }
});
