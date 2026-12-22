# claude-code-multi-account-core

TypeScript library for version 0.4.0 of the
[Claude Code multi account spec](https://github.com/PeterSR/claude-code-multi-account-spec): where
several Claude Code accounts live on one machine (managed homes with any number of names, or plain
`~/.claude-<name>` directories), which one applies in a directory, and building blocks such as
session lookup, handover between accounts and limit records. Requires Node.js 22 or newer.

```sh
npm install claude-code-multi-account-core
```

Which account applies here, and the environment to launch it with:

```ts
import { fromProcess, resolve } from "claude-code-multi-account-core";

const res = await resolve(fromProcess());
console.log(res.account, res.configDir);   // e.g. "personal" and the path of its home
console.log(res.launchEnv);                // { set: {...}, unset: [...] }
```

Every operation that takes an account takes a reference: a name, a home id (`h.7f3a9c2e41b0`), or the ids of a
login (`<accountUuid>.<organizationUuid>`). `create` makes a managed home, and names are aliases of it that can change
without moving anything (on macOS an alias is a small file, not a link):

```ts
import { addAlias, create, fromProcess, homes, removeAlias, renameAlias, resolveReference } from "claude-code-multi-account-core";

const inputs = fromProcess();
const { home } = await create(inputs, "work");               // home is the id, "work" its first alias
await addAlias(inputs, home, "caterflow");
await renameAlias(inputs, "caterflow", "cf");
console.log(await resolveReference(inputs, home));           // { homes: ["cf"], login: ... }
console.log(await homes(inputs));                            // every home once, with its aliases and login
await removeAlias(inputs, "cf");
```

`confirmLogin(inputs, ref)` records who is signed in as the login a home is meant for, so that a marker or claim
refuses the home when someone else is signed in there.

Find a session in every account, and the accounts that hold one:

```ts
import { fromProcess, locateSession } from "claude-code-multi-account-core";

for (const hit of await locateSession(fromProcess(), "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10")) {
  console.log(hit.account ?? hit.configDir, hit.cwd, hit.status);
}
```

Plan and perform a hop of a session to another account, then read where it came from (B8):

```ts
import { ancestors, moveSession, planMove, fromProcess } from "claude-code-multi-account-core";

const inputs = fromProcess();
const ref = "work:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10";
const plan = await planMove(inputs, ref, "personal");   // changes nothing
if (plan.crossesOrg === false) await moveSession(inputs, ref, "personal");
console.log(await ancestors(inputs, "personal:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"));
```

Every operation takes an `inputs` object (environment, working directory, home, platform,
filesystem, clock, process table), so it can run against a fake filesystem in tests (`FakeFs`).
`fromProcess()` fills it from the running process. The full list of operations is in the spec and
in [PARITY.md](../PARITY.md).

For a ready-made switcher and launcher built on the Go library, see
[claude-code-multi-account](https://github.com/PeterSR/claude-code-multi-account).

To develop, run `npm ci`, `npm run build` and `npm test` in this directory. MIT licensed, see
[LICENSE](LICENSE).
