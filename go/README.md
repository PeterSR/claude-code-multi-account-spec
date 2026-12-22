# claude-code-multi-account-spec/go

Go library for version 0.4.0 of the
[Claude Code multi account spec](https://github.com/PeterSR/claude-code-multi-account-spec): where
several Claude Code accounts live on one machine (`~/.claude-<name>`), which one applies in a
directory, and building blocks such as session lookup, handover between accounts, the active slot
and limit records. Go 1.25 or newer, standard library only.

```sh
go get github.com/PeterSR/claude-code-multi-account-spec/go@v0.4.0
```

```go
package main

import (
	"fmt"

	multiaccount "github.com/PeterSR/claude-code-multi-account-spec/go"
)

func main() {
	in, err := multiaccount.FromProcess()
	if err != nil {
		panic(err)
	}
	res, err := multiaccount.Resolve(in, multiaccount.ResolveOptions{})
	if err != nil {
		panic(err)
	}
	fmt.Println(*res.Account, *res.ConfigDir)

	hits, err := multiaccount.LocateSession(in, "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10")
	if err != nil {
		panic(err)
	}
	for _, h := range hits {
		fmt.Println(h.Account, h.ConfigDir, h.Status) // Account is empty for a directory without a name
	}

	// hop a session to another account, keeping its id, and record the hop (B8)
	plan, err := multiaccount.PlanMove(in, "work:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10", "personal")
	if err != nil {
		fmt.Println(err) // for example SESSION_NOT_FOUND
		return
	}
	fmt.Println(plan.TargetHolds, plan.CrossesOrg, plan.Resume.Args)
}
```

`Detect` gives every account with a `Label` to show, `AllSessions` every session of every account, and `AccountOfFile` the account that a
transcript belongs to.

`MoveSession(in, ref, to, MoveOptions{})` performs the hop, `HopsOf` reads the records and `Ancestors` walks
a session back through hops and `derived-from` records.

Every operation takes an `Inputs` value (environment, working directory, home, platform,
filesystem, clock, process table), so it can run against the in-memory filesystem in tests.
`FromProcess` fills it from the running process. The full list of operations is in the spec and in
[PARITY.md](../PARITY.md).

For a ready-made switcher and launcher built on this library, see
[claude-code-multi-account](https://github.com/PeterSR/claude-code-multi-account).

MIT licensed, see [LICENSE](LICENSE).
