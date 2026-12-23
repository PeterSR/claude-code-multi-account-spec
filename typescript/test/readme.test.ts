// Every TypeScript example of the READMEs is compiled, and run on a machine with no account, with one and with two.
// What each has to do is in conformance/readme-examples.json, for all languages.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdir, mkdtemp, readFile, realpath, rm, utimes, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import ts from "typescript";
import * as library from "../src/index.js";

const root = fileURLToPath(new URL("../../", import.meta.url));

interface Expectations {
  stdin: unknown;
  env: Record<string, Record<string, string>>;
  machines: Record<string, Record<string, unknown>>;
  examples: Record<string, Record<string, string | string[]>>;
}

/** The examples of a README by name. One without a name is a failure, since nothing would run it. */
async function examplesOf(file: string): Promise<[string, string][]> {
  const text = await readFile(file, "utf8");
  return [...text.matchAll(/(?:<!-- example: ([a-z-]+) -->\n)?```ts\n([\s\S]*?)```\n/g)].map((m) => {
    assert.ok(m[1], `${file}: an example without a name:\n${m[2]}`);
    return [m[1], m[2] as string];
  });
}

/** An example as a module. The recipes leave out their imports and `inputs`. */
function moduleOf(code: string): string {
  const local = code.replaceAll('"claude-code-multi-account-core"', '"../src/index.js"');
  if (local.startsWith("import ")) return local;
  const used = (name: string): boolean => new RegExp(`(?<![.\\w])${name}\\b`).test(code);
  const names = Object.keys(library).filter((name) => name !== "fromProcess" && used(name));
  return `import { ${["fromProcess", ...names].join(", ")} } from "../src/index.js";
import { spawn } from "node:child_process";
import { text } from "node:stream/consumers";
const inputs = fromProcess();
${local}`;
}

/** Compiles the modules with the strict options of the package itself. */
function compile(files: string[]): void {
  const config = ts.getParsedCommandLineOfConfigFile(join(root, "tsconfig.json"), {}, {
    ...ts.sys,
    onUnRecoverableConfigFileDiagnostic: (d) => assert.fail(ts.flattenDiagnosticMessageText(d.messageText, "\n")),
  });
  assert.ok(config);
  const options = { ...config.options, noUnusedLocals: false, rootDir: root, outDir: join(root, "dist-test"), declaration: false, sourceMap: false };
  const program = ts.createProgram(files, options);
  // only the examples are written out: the library is there already, and other tests are reading it
  const emitted = files.flatMap((f) => [...program.emit(program.getSourceFile(f)).diagnostics]);
  const found = [...ts.getPreEmitDiagnostics(program), ...emitted];
  assert.deepEqual(found.map((d) => `${d.file?.fileName ?? ""}: ${ts.flattenDiagnosticMessageText(d.messageText, "\n")}`), []);
}

test("the examples of the READMEs", { skip: process.platform === "win32" && "needs a shell script as claude" }, async (t) => {
  const want = JSON.parse(await readFile(join(root, "..", "conformance", "readme-examples.json"), "utf8")) as Expectations;
  const examples = new Map([...(await examplesOf(join(root, "..", "README.md"))), ...(await examplesOf(join(root, "README.md")))]);
  assert.deepEqual([...examples.keys()].sort(), Object.keys(want.examples).sort());

  const sources = join(root, "examples-readme.tmp");
  const compiled = join(root, "dist-test", "examples-readme.tmp");
  const temporary = await realpath(await mkdtemp(join(tmpdir(), "ccma-readme-")));
  try {
    await mkdir(sources, { recursive: true });
    const names = [...examples.keys()];
    for (const name of names) await writeFile(join(sources, `${name}.ts`), moduleOf(examples.get(name) as string));
    compile(names.map((name) => join(sources, `${name}.ts`)));

    const bin = join(temporary, "bin");
    await mkdir(bin);
    await writeFile(join(bin, "claude"), '#!/bin/sh\necho "claude${1:+ $*} on ${CLAUDE_CONFIG_DIR:-default}"\n', { mode: 0o755 });

    for (const [name, machines] of Object.entries(want.examples)) {
      for (const [machine, expected] of Object.entries(machines)) {
        await t.test(`${name} on a machine with ${machine}`, async () => {
          const home = join(temporary, `${name}-${machine}`);
          const project = join(home, "client");
          await mkdir(project, { recursive: true });
          const fill = (s: string): string =>
            s.replaceAll("{home}", home).replaceAll("{slug}", library.projectSlug(project)).replaceAll("{true}", "true");
          const one = machine === "none" ? {} : want.machines["one"];
          let at = 1_700_000_000;
          for (const [file, content] of Object.entries({ ...one, ...want.machines[machine] })) {
            const path = join(home, fill(file));
            await mkdir(dirname(path), { recursive: true });
            await writeFile(path, `${fill(JSON.stringify(content))}\n`);
            at += 60;
            await utimes(path, at, at);
          }
          const run = spawnSync(process.execPath, [join(compiled, `${name}.js`)], {
            cwd: project,
            env: { HOME: home, PATH: bin, ...Object.fromEntries(Object.entries(want.env[machine] ?? {}).map(([key, value]) => [key, fill(value)])) },
            input: fill(JSON.stringify(want.stdin)),
            encoding: "utf8",
          });
          if (typeof expected === "string") {
            assert.notEqual(run.status, 0, run.stdout);
            assert.match(run.stderr, new RegExp(`code: '${expected}'`));
          } else {
            assert.equal(run.stderr, "");
            assert.equal(run.stdout, expected.map((line) => `${fill(line)}\n`).join(""));
          }
        });
      }
    }
  } finally {
    await rm(temporary, { recursive: true, force: true });
    await rm(sources, { recursive: true, force: true });
    await rm(compiled, { recursive: true, force: true });
  }
});
