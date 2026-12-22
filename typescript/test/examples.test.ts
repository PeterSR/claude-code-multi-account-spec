// The examples of the package comment in src/index.ts are compiled and run, so that they cannot go stale.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { chmod, mkdir, mkdtemp, readFile, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import ts from "typescript";
import * as library from "../src/index.js";

const root = fileURLToPath(new URL("../../", import.meta.url));
const run = promisify(execFile);

/** The code blocks of the comment that the file starts with, by their titles. */
function examplesOf(source: string): { title: string; code: string }[] {
  const comment = source.slice(0, source.indexOf("*/")).replace(/^ \* ?/gm, "");
  return [...comment.matchAll(/^@example (.*)\n```ts\n([\s\S]*?)^```$/gm)].map((m) => ({ title: m[1] as string, code: m[2] as string }));
}

/** An example as a whole module: what it names of the library and of `node:child_process` is imported. */
function moduleOf(code: string): string {
  const used = (name: string): boolean => new RegExp(`(?<![.\\w])${name}\\b`).test(code);
  const names = Object.keys(library).filter(used);
  const imports = [`import { ${names.join(", ")} } from "../src/index.js";`];
  if (used("spawn")) imports.push('import { spawn } from "node:child_process";');
  return `${imports.join("\n")}\n${code}\nexport {};\n`;
}

/** Compiles the modules as the package itself is compiled. */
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
  const said = found.map((d) => `${d.file?.fileName ?? ""}: ${ts.flattenDiagnosticMessageText(d.messageText, "\n")}`);
  assert.deepEqual(said, []);
}

test("the examples of the package comment compile and run", { skip: process.platform === "win32" && "needs a shell script as claude" }, async () => {
  const examples = examplesOf(await readFile(join(root, "src", "index.ts"), "utf8"));
  assert.equal(examples.length, 6);

  const dir = join(root, "examples-doc.tmp");
  const home = await realpath(await mkdtemp(join(tmpdir(), "ccma-doc-")));
  try {
    await mkdir(dir, { recursive: true });
    const files = examples.map((_, i) => join(dir, `${i}.ts`));
    await Promise.all(examples.map((e, i) => writeFile(files[i] as string, moduleOf(e.code))));
    compile(files);

    // a home with one account, "work", and a session of the project that the examples are run in
    const inputs: library.Inputs = { ...library.fromProcess({ home }), env: {}, cwd: home };
    const work = await library.create(inputs, "work");
    const project = join(home, "project");
    const transcripts = join(work.configDir, "projects", project.replace(/[^a-zA-Z0-9]/g, "-"));
    await mkdir(project);
    await mkdir(transcripts, { recursive: true });
    const transcript = join(transcripts, "00000000-0000-4000-8000-000000000001.jsonl");
    await writeFile(transcript, `${JSON.stringify({ type: "user", cwd: project })}\n`);
    await library.claim(inputs, "work", project);

    // a claude that only says which account it was started on
    const bin = join(home, "bin");
    const started = join(home, "started");
    await mkdir(bin);
    await writeFile(join(bin, "claude"), `#!/bin/sh\nprintf '%s\\n' "$CLAUDE_CONFIG_DIR" >> '${started}'\n`);
    await chmod(join(bin, "claude"), 0o755);

    const output: string[] = [];
    for (const i of examples.keys()) {
      const script = join(root, "dist-test", "examples-doc.tmp", `${i}.js`);
      const { stdout } = await run(process.execPath, [script, transcript], { cwd: project, env: { HOME: home, PATH: bin } });
      output.push(stdout);
    }
    const [accounts, , , here, every, index] = output as [string, string, string, string, string, string];
    assert.ok(accounts.includes(`work ${work.configDir}\n`), accounts);
    assert.equal(await readFile(started, "utf8"), `${work.configDir}\n`.repeat(2));
    assert.ok(here.startsWith(`${work.configDir} 00000000-`), here);
    assert.ok(every.includes(transcript), every);
    assert.equal(index, `work ${transcript}\n`);
  } finally {
    await rm(home, { recursive: true, force: true });
    await rm(dir, { recursive: true, force: true });
    await rm(join(root, "dist-test", "examples-doc.tmp"), { recursive: true, force: true });
  }
});
