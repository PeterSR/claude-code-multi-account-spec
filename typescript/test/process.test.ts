import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, readFile, realpath, rename, rm } from "node:fs/promises";
import { tmpdir, userInfo } from "node:os";
import { join } from "node:path";
import { after, before, describe, test } from "node:test";
import { claudePidDomain, fromProcess, NodeProcessTable, parseProcStat, probeFileSymlinks, usualSpelling } from "../src/process.js";
import { applyEnv } from "../src/launch.js";

let root: string;
before(async () => {
  root = await mkdtemp(join(tmpdir(), "multi-account-proc-"));
});
after(async () => {
  await rm(root, { recursive: true, force: true });
});

describe("parseProcStat", () => {
  test("takes field 22 after the last parenthesis, whatever the command name holds", () => {
    const tail = "S 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 12345678 20 21";
    assert.equal(parseProcStat(`123 (node) ${tail}`), "12345678");
    assert.equal(parseProcStat(`123 (we ird) (name) ${tail}`), "12345678");
  });

  test("returns null for a short line", () => {
    assert.equal(parseProcStat("123 (node) S 1 2"), null);
  });
});

describe("claudePidDomain", () => {
  const io = {
    readFile: () => "11111111111111111111111111111111\n",
    readlink: () => "pid:[1234567890]",
    hostname: () => "MyHost",
  };
  test("linux is machine id plus pid namespace", () => {
    assert.equal(claudePidDomain("linux", io), "linux:11111111111111111111111111111111:pid:[1234567890]");
  });
  test("windows is the lower-cased host name, other platforms the literal", () => {
    assert.equal(claudePidDomain("win32", io), "linux:myhost");
    assert.equal(claudePidDomain("darwin", io), "linux");
  });
  test("linux uses empty parts when the files cannot be read", () => {
    const broken = {
      ...io,
      readFile: (): string => {
        throw new Error("no machine-id");
      },
    };
    assert.equal(claudePidDomain("linux", { ...broken, readlink: broken.readFile }), "linux::");
  });
});

describe("real process table", { skip: process.platform === "win32" }, () => {
  test("reports this process with a start marker that is stable across calls", async () => {
    const table = new NodeProcessTable();
    const a = await table.lookup(process.pid);
    const b = await table.lookup(process.pid);
    assert.ok(a?.procStart);
    assert.deepEqual(a, b);
  });

  test("on Linux the marker is field 22 of /proc/<pid>/stat", { skip: process.platform !== "linux" }, async () => {
    const info = await new NodeProcessTable().lookup(process.pid);
    assert.equal(info?.procStart, parseProcStat(await readFile("/proc/self/stat", "utf8")));
  });

  test("a pid that does not exist is null", async () => {
    assert.equal(await new NodeProcessTable().lookup(2 ** 22 + 12345), null);
  });
});

describe("probeFileSymlinks", () => {
  test("is true in a writable directory and leaves nothing behind", async () => {
    assert.equal(probeFileSymlinks(root), true);
    assert.deepEqual(await readdir(root), []);
  });
  test("is false where a link cannot be created", () => {
    assert.equal(probeFileSymlinks(join(root, "missing")), false);
  });
});

describe("fromProcess", () => {
  test("fills inputs from the OS", () => {
    const inputs = fromProcess();
    assert.equal(inputs.cwd, process.cwd());
    assert.equal(inputs.platform, process.platform === "win32" || process.platform === "darwin" ? process.platform : "linux");
    assert.ok(inputs.pidDomain?.startsWith("linux"));
    assert.equal(inputs.canCreateSymlinks, true);
    assert.ok(inputs.processTable);
    assert.ok(inputs.clock?.sleep);
    assert.match(inputs.tempId?.() ?? "", new RegExp(`^${process.pid}\\.[0-9a-f]{12}$`));
    assert.equal(typeof inputs.userName, "string");
  });
  // on Windows a directory that a process is in cannot be renamed
  test("follows the working directory when it is renamed", { skip: process.platform === "win32" }, async () => {
    const dir = await realpath(root);
    const [a, b] = [join(dir, "cwd-a"), join(dir, "cwd-b")];
    await mkdir(a);
    const back = process.cwd();
    process.chdir(a);
    try {
      process.cwd(); // Node remembers this
      await rename(a, b);
      assert.equal(fromProcess().cwd, b);
      await mkdir(a);
      assert.equal(fromProcess().cwd, b);
    } finally {
      process.chdir(back);
      await rm(a, { recursive: true, force: true });
      await rm(b, { recursive: true, force: true });
    }
  });

  test("an empty HOME is that of the user database", { skip: process.platform === "win32" }, () => {
    const before = process.env["HOME"];
    process.env["HOME"] = "";
    try {
      assert.equal(fromProcess().home, userInfo().homedir);
    } finally {
      if (before === undefined) delete process.env["HOME"];
      else process.env["HOME"] = before;
    }
  });

  test("on Windows finds the variables it reads in any case, and leaves the rest", () => {
    const env = { claude_config_dir: "a", Claude_Code_Multi_Account: "b", CLAUDE_CODE_MULTI_ACCOUNT: "exact", LocalAppData: "c", Path: "p" };
    assert.deepEqual(usualSpelling(env), { CLAUDE_CONFIG_DIR: "a", CLAUDE_CODE_MULTI_ACCOUNT: "exact", LOCALAPPDATA: "c", Path: "p" });
    // and a change then removes it from the environment as the process has it
    assert.deepEqual(applyEnv(env, { set: {}, unset: ["CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MULTI_ACCOUNT"] }, "win32"), { LocalAppData: "c", Path: "p" });
  });

  test("overrides win", () => {
    assert.equal(fromProcess({ pidDomain: "x" }).pidDomain, "x");
  });
});
