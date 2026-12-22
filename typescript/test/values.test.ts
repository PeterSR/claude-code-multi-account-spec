import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, readFile, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, describe, test } from "node:test";
import { claim, env, fromProcess, limits, markLimited, specFile, updateSpecFile } from "../src/index.js";
import type { Inputs, LimitInput } from "../src/index.js";

const signedIn = JSON.stringify({ oauthAccount: { accountUuid: "a", organizationUuid: "a" } });
const until = "2999-01-01T00:00:00Z";
let root: string;
let n = 0;

before(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), "multi-account-values-")));
});

after(async () => {
  await rm(root, { recursive: true, force: true });
});

/** A home with the signed-in account `work`. */
async function setup(): Promise<{ inp: Inputs; dir: string; spec: string; home: string }> {
  const home = join(root, `h${n++}`);
  const dir = join(home, ".claude-work");
  await mkdir(dir, { recursive: true });
  await writeFile(join(dir, ".claude.json"), signedIn);
  return { inp: fromProcess({ home, env: {}, cwd: home }), dir, home, spec: join(dir, ".claude-code-multi-account.json") };
}

/** The limits files below `home`. */
async function stateFiles(home: string): Promise<string[]> {
  const all = await readdir(home, { recursive: true });
  return all.filter((p) => p.includes("limits") && p.endsWith(".json")).map((p) => join(home, p));
}

const invalidEntry = { code: "INVALID_ENTRY" };

describe("settings.json in UTF-16LE", () => {
  test("with an odd number of bytes is used without the last one", async () => {
    const { inp, dir } = await setup();
    const text = Buffer.from(JSON.stringify({ env: { ANTHROPIC_API_KEY: "k" } }), "utf16le");
    await writeFile(join(dir, "settings.json"), Buffer.concat([Buffer.from([0xff, 0xfe]), text, Buffer.from("\n")]));
    assert.deepEqual((await env(inp, "work")).overriddenBy, ["ANTHROPIC_API_KEY"]);
  });
});

describe("values that are written to a file", () => {
  const circular: Record<string, unknown> = {};
  circular["self"] = circular;
  const wide: unknown[] = [];
  wide.push(wide, wide);
  let doubled: unknown = "x".repeat(1000);
  for (let i = 0; i < 60; i++) doubled = [doubled, doubled];
  const throwing = {
    toJSON() {
      throw new Error("no");
    },
  };
  const noJson: [string, unknown][] = [
    ["NaN", NaN],
    ["Infinity", { deep: [-Infinity] }],
    ["a BigInt", 1n],
    ["a toJSON that throws", throwing],
    ["a Date", new Date(0)],
    ["a Map", new Map()],
    ["a function", () => 1],
    ["a symbol", Symbol("s")],
    ["undefined in a list", [undefined]],
    ["a circular value", circular],
    ["a circular list", wide],
    ["a value too long to write", doubled],
  ];

  test("that are no JSON are INVALID_ENTRY, and nothing is written", { timeout: 60_000 }, async () => {
    const { inp, spec } = await setup();
    await writeFile(spec, '{"version":1}');
    for (const [what, value] of noJson) {
      await assert.rejects(updateSpecFile(inp, "work", { k: value }), invalidEntry, what);
      await assert.rejects(markLimited(inp, "work", { window: "w", until, extra: value } as LimitInput), invalidEntry, what);
    }
    assert.equal(await readFile(spec, "utf8"), '{"version":1}');
    assert.deepEqual((await limits(inp, "work")).limits, []);
  });

  test("keep a key named __proto__", async () => {
    const { inp, spec } = await setup();
    await updateSpecFile(inp, "work", JSON.parse('{"__proto__":{"a":1},"k":{"__proto__":2}}') as Record<string, unknown>);
    assert.match(await readFile(spec, "utf8"), /"__proto__":\{"a":1\},"k":\{"__proto__":2\}/);
  });

  test("a key with undefined is as if it were not given", async () => {
    const { inp, spec } = await setup();
    await writeFile(spec, '{"version":1,"priority":2}');
    await updateSpecFile(inp, "work", { priority: undefined, login: undefined, k: { a: undefined } });
    assert.equal(await readFile(spec, "utf8"), '{"version":1,"priority":2,"k":{}}');
    const entry = { window: "w", until, model: undefined, reason: undefined, updatedBy: undefined };
    const marked = await markLimited(inp, "work", entry as unknown as LimitInput);
    assert.deepEqual(Object.keys(marked.limits[0] as object).sort(), ["model", "until", "updatedAt", "window"]);
  });

  test("a number of the file that does not fit is never written as null", async () => {
    const { inp, spec, home } = await setup();
    const text = '{"version":1,"x":1e999}';
    await writeFile(spec, text);
    const invalidSpec = { code: "SPEC_FILE_INVALID", path: spec };
    await assert.rejects(claim(inp, "work", join(home, "c")), invalidSpec);
    await assert.rejects(updateSpecFile(inp, "work", { k: 1 }), invalidSpec);
    assert.equal(await readFile(spec, "utf8"), text);
    assert.equal((await specFile(inp, "work"))?.["x"], Infinity);
    // a change that takes the number out can be written
    await updateSpecFile(inp, "work", { x: null });
    assert.equal(await readFile(spec, "utf8"), '{"version":1}');

    const first = await markLimited(inp, "work", { window: "w", until });
    assert.equal(first.limits.length, 1);
    const [file] = await stateFiles(home);
    const state = (await readFile(file as string, "utf8")).replace('{"', '{"x":1e999,"');
    await writeFile(file as string, state);
    await assert.rejects(markLimited(inp, "work", { window: "v", until }), { code: "STATE_FILE_INVALID", path: file });
    assert.equal(await readFile(file as string, "utf8"), state);
  });
});
