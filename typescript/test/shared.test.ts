// Two accounts that share projects by a link, on a real file system. A port of go/shared_test.go.
import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, readFile, realpath, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { allSessions, handoverSession, locateSession, moveSession, MultiAccountError, NodeFs, planMove } from "../src/index.js";
import type { ErrorCode, Inputs } from "../src/index.js";

test("sessions in a shared folder are listed once and found in both, and a move says there is nothing to move", { skip: process.platform === "win32" }, async () => {
  const root = await realpath(await mkdtemp(join(tmpdir(), "multi-account-shared-")));
  try {
    for (const how of ["both linked", "target linked", "source linked", "source linked to its own"]) {
      const home = join(root, how.replaceAll(" ", "-"));
      let [folder, code, both]: [string, ErrorCode, boolean] = ["shared", "SOURCE_BLOCKED", true];
      const files: [string, string][] = [[".claude-a/.claude.json", "{}"], [".claude-b/.claude.json", "{}"]];
      const links: [string, string][] = [];
      if (how === "both linked") {
        files.push(["shared/-p/s-1.jsonl", "{}\n"]);
        links.push([".claude-a/projects", "shared"], [".claude-b/projects", "shared"]);
      } else if (how === "target linked") {
        [folder, code] = [".claude-a/projects", "DESTINATION_BLOCKED"];
        files.push([".claude-a/projects/-p/s-1.jsonl", "{}\n"]);
        links.push([".claude-b/projects", ".claude-a/projects"]);
      } else if (how === "source linked") {
        folder = ".claude-b/projects";
        files.push([".claude-b/projects/-p/s-1.jsonl", "{}\n"]);
        links.push([".claude-a/projects", ".claude-b/projects"]);
      } else {
        both = false;
        files.push(["shared/-p/s-1.jsonl", "{}\n"]);
        links.push([".claude-a/projects", "shared"]);
      }
      for (const [p, content] of files) {
        await mkdir(dirname(join(home, p)), { recursive: true });
        await writeFile(join(home, p), content);
      }
      for (const [p, to] of links) await symlink(join(home, to), join(home, p));
      const inputs: Inputs = {
        env: {},
        cwd: home,
        home,
        platform: "linux",
        fs: new NodeFs({ caseInsensitive: false }),
        clock: { now: () => new Date("2026-12-01T00:00:00Z") },
        processTable: { lookup: async () => null },
      };
      assert.equal((await locateSession(inputs, "s-1")).length === 2, both, how);
      const all = await allSessions(inputs);
      assert.deepEqual([all.sessions.map((s) => s.account), all.unread], [["a"], []], how);
      const check = (what: string, p: Promise<unknown>): Promise<void> =>
        assert.rejects(p, (e: unknown) => {
          assert.ok(e instanceof MultiAccountError, String(e));
          assert.equal(e.code, code, `${how}: ${what}: ${e.message}`);
          assert.ok(e.path?.endsWith("projects") && e.message.includes(e.path), `${how}: ${what}: ${e.message}`);
          assert.equal(e.message.includes('"b" already has'), both, `${how}: ${what}: ${e.message}`);
          return true;
        });
      // a plan does not look at a target that is linked
      if (how !== "target linked") await check("planMove", planMove(inputs, "a:s-1", "b"));
      await check("moveSession", moveSession(inputs, "a:s-1", "b", { force: true }));
      await check("handoverSession", handoverSession(inputs, "s-1", "a", "b", { overwrite: true, force: true }));
      assert.equal(await readFile(join(home, folder, "-p", "s-1.jsonl"), "utf8"), "{}\n", how);
      assert.deepEqual(await readdir(join(home, folder, "-p")), ["s-1.jsonl"], how);
    }
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
