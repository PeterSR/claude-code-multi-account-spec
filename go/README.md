# Go library for several Claude Code accounts

Some people have two Claude Code accounts on one machine, `~/.claude` and `~/.claude-work`. This package finds them, starts
Claude Code as the right one, and finds the sessions of all of them. With one account the same code works, and nothing has to be
set up.

```sh
go get github.com/PeterSR/claude-code-multi-account-spec/go@latest
```

Go 1.25 or newer, standard library only. The import path ends in `go` and the package is named `multiaccount`:

```go
import multiaccount "github.com/PeterSR/claude-code-multi-account-spec/go"
```

Every example below is the body of a function that returns an error, and `in` is what the program knows about the machine:

<!-- example: inputs -->
```go
in, err := multiaccount.FromProcess()
if err != nil {
	return err
}
```

## The three usual jobs

### List the accounts

<!-- example: list -->
```go
claude, err := multiaccount.Detect(in, multiaccount.DetectOptions{})
if err != nil {
	return err // CLAUDE_NOT_FOUND: Claude Code has not been used here
}
for _, account := range claude.Accounts {
	fmt.Println(account.Label, account.ConfigDir)
}
for _, other := range claude.Unavailable {
	fmt.Println(other.Label, "is", other.State)
}
```

Show `Label` to people. `Unavailable` has the others: `unreadable`, such as one on a drive that is not mounted, `gone`, a link that
is left of a deleted account, or `conflict`.
`Complete` is false when something may be missing. Show both, or the user looks for sessions that you left out.

### Start Claude Code

As the account that applies in this directory:

<!-- example: start-here -->
```go
launch, err := multiaccount.LaunchEnv(in, multiaccount.ResolveOptions{})
if err != nil {
	return err // do not start it: it would run on the wrong account
}
cmd := exec.Command("claude")
cmd.Env = multiaccount.ApplyEnv(in.Platform, os.Environ(), launch.EnvDelta)
cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
return cmd.Run()
```

Show `launch.Warnings` to the user. One can say, for example, that an account could not be read and may
have claimed this directory.

As the account that the user chose:

<!-- example: start-chosen -->
```go
accounts, err := multiaccount.SelectAccounts(in, []string{"work"}, multiaccount.DetectOptions{})
if err != nil {
	return err // ACCOUNT_NOT_FOUND: there is no such account
}
if by := accounts[0].OverriddenBy; len(by) > 0 {
	fmt.Println("another login is used, because of", by) // such as ANTHROPIC_API_KEY
}
cmd := exec.Command("claude")
cmd.Env = multiaccount.ApplyEnv(in.Platform, os.Environ(), accounts[0].LaunchEnv)
cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
return cmd.Run()
```

Always apply the whole change with `ApplyEnv`. Do not set `CLAUDE_CONFIG_DIR` yourself: for `~/.claude` it has to be unset, or
Claude Code looks signed out.

### Find the sessions of all accounts

<!-- example: sessions -->
```go
found, err := multiaccount.AllSessions(in)
if err != nil {
	return err
}
for _, session := range found.Sessions { // newest first
	transcript, err := os.ReadFile(session.TranscriptPath)
	if err != nil {
		return err
	}
	fmt.Println(session.Account, session.ID, bytes.Count(transcript, []byte("\n")))
}
for _, path := range found.Unread {
	fmt.Println("there may be more sessions in", path)
}
```

`SessionsForAll(in, in.Cwd)` gives those of one project, and `LocateSession(in, id)` finds one by its id. `Account` is empty for a
directory without a name. Show `ConfigDir` then.

## Which function do I want?

| You want to | Use |
|---|---|
| Know every account on this machine | `Detect` |
| Know which account this program runs on | `Detect`, field `Current` |
| Get the accounts that have a name, or those that the user named | `SelectAccounts` |
| Start Claude Code in this directory | `LaunchEnv`, `ApplyEnv` |
| Get an account back from a path that you stored | `AccountAt` |
| Know which account a transcript belongs to | `AccountOfFile` |
| List sessions | `AllSessions`, `SessionsForAll` |
| Find a session by its id, and go on with it | `FindSession` |
| See every copy of a session, with who had it | `LocateSession` |
| Know whether another organization would get to read it | `OrganizationsFor` |
| Know which account a running Claude Code works on | `AccountOfProcess` |
| See how much is used | `UsageFor` |
| Remember a limit, and pick another account | `MarkLimitedFor`, `NextFrom` |
| Go on with a session on another account | `PlanMove`, `MoveSession` |
| Make an account, or tie a directory to one | `Create`, `Claim` |

`Detect` is for everything on the machine. `SelectAccounts` is for accounts with a name.
[PARITY.md](../PARITY.md) lists every function, and the [reference](../docs/REFERENCE.md#find-an-operation) says exactly what each
one does.

## Recipes

Look once, then decide. Do not keep a result while you wait for something: the user can switch accounts meanwhile.

### Show the usage of all accounts

<!-- example: usage -->
```go
claude, err := multiaccount.Detect(in, multiaccount.DetectOptions{})
if err != nil {
	return err
}
for _, account := range claude.Accounts {
	usage, err := multiaccount.UsageFor(in, account)
	if err != nil {
		return err
	}
	if usage == nil || usage.Windows["five_hour"].Utilization == nil {
		fmt.Println(account.Label, "unknown")
		continue
	}
	fmt.Println(account.Label, *usage.Windows["five_hour"].Utilization, "percent, old:", usage.Stale)
}
```

Run all of it again for each poll, so that new accounts show up. The library asks no server. It gives what Claude Code or another
tool wrote down last. A tool that has newer numbers shares them with `PublishUsage`. Two accounts with the same `Login` share one
limit, so do not add them up.

### A status line or a hook

<!-- example: status-line -->
```go
claude, err := multiaccount.Detect(in, multiaccount.DetectOptions{NoLogins: true})
if err != nil {
	return err
}
if claude.Current != nil {
	fmt.Println(claude.Current.Label)
}
```

`NoLogins` skips the files that say who is signed in. Use it for whatever runs often. `Login` and `OverriddenBy` are nil then.

### Store something about an account

To remember which account the user chose, store its `ConfigDir`, and get the account back with `AccountAt`. Never store `LaunchEnv`: the right
one can change. To group data that belongs to the directory, such as sessions or a cache, use the `Key`. Do not start an account by
its `Key`: that is the real path, and on macOS the login belongs to the path as it is written. Use the `Login` for what belongs to
the person, such as limits.

<!-- example: store -->
```go
accounts, err := multiaccount.SelectAccounts(in, nil, multiaccount.DetectOptions{})
if err != nil {
	return err
}
if len(accounts) == 0 {
	return nil
}
stored := accounts[len(accounts)-1].ConfigDir // write this to your settings

// later, in another run
account, err := multiaccount.AccountAt(in, stored, multiaccount.DetectOptions{})
if err != nil {
	return err
}
fmt.Println(account.Label, account.State, account.ConfigDir) // start it with account.LaunchEnv
```

`State` is `ok`, `gone` or `unreadable`. `gone` is normal for `default` and for an account that has not been used yet. Else the directory was
deleted, so pass over it. `unreadable` means that nobody can tell now, for example because a drive is not mounted: stop, and keep what
you stored.

### Go on with a session

`FindSession` looks in every account. Give it the `ConfigDir` that the session last ran on when you stored it, else leave `LastOn` empty.

<!-- example: resume -->
```go
id := "4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"
found, err := multiaccount.FindSession(in, id, multiaccount.FindSessionOptions{})
if err != nil {
	return err // also when the account it last ran on cannot be read now: do not take another one
}
if found == nil {
	fmt.Println("no account has it")
	return nil
}
fmt.Println(found.Account.Label, len(found.Others))
if found.Status == multiaccount.SessionLive || found.Status == multiaccount.SessionUnknown {
	fmt.Println("it is running already, or may be: ask the user first")
	return nil
}
dir := found.Session.Cwd // Claude Code finds the session only from there
if dir == nil {
	fmt.Println("nobody knows in which directory it ran")
	return nil
}
if info, err := os.Stat(*dir); err != nil || !info.IsDir() {
	fmt.Println("its directory is not there any more:", *dir)
	return nil
}
cmd := exec.Command("claude", "--resume", id)
cmd.Dir = *dir
cmd.Env = multiaccount.ApplyEnv(in.Platform, os.Environ(), found.Account.LaunchEnv)
cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
return cmd.Run()
```

`found.Status` is about every account that has the session. That of `found.Session` is about this one only, and a session that was started
before `~/.claude` was switched can run in another one.

An account whose settings send its sessions elsewhere is never the answer
([Accounts that send their sessions elsewhere](../docs/REFERENCE.md#accounts-that-send-their-sessions-elsewhere)).

To go on with it on another account, ask the user first unless `OrganizationsFor(in, found.Session, account)` has `Crosses` false: the
admins of the other organization can read it then. `From` and `To` have the names to ask with. Then
[move it there](#go-on-with-a-session-on-another-account), since that account does not have it yet. That needs an account with a `Name`. For
one without, there is no move. Until the first message there, Claude Code refuses to resume it without `--allow-account-switch`. `Resume.Args` of
the move has that.

`AccountOfProcess(in, pid, multiaccount.DetectOptions{})` says on which account a running Claude Code works. It is nil when that cannot be
told. On macOS and Windows it can be wrong after a link was changed, and while `~/.claude` is a link it answers only for sessions on the account
that the link leads to now ([What is not seen](../docs/REFERENCE.md#what-is-not-seen)).

### Put files of your own in every account

For a tool that installs a skill or a command. It leaves out `custom` accounts, which are directories that the user keeps somewhere
else. On a new machine it takes the place where Claude Code will look.

<!-- example: own-files -->
```go
var dirs []string
claude, err := multiaccount.Detect(in, multiaccount.DetectOptions{NoLogins: true})
var known *multiaccount.Error
if errors.As(err, &known) && known.Code == multiaccount.CodeClaudeNotFound {
	dir, err := multiaccount.CanonicalPath(in, multiaccount.DefaultName)
	if err != nil {
		return err
	}
	dirs = append(dirs, dir)
} else if err != nil {
	return err
} else {
	for _, account := range claude.Accounts {
		if account.Kind != multiaccount.KindCustom {
			dirs = append(dirs, account.ConfigDir)
		}
	}
}
fmt.Println(strings.Join(dirs, " "))
```

[SPEC.md, section 10](../SPEC.md#10-what-a-tool-must-never-do) lists the files that a tool must not copy between accounts.

### React to a limit

A status line gets the limits from Claude Code. Write them down, and every tool on the machine knows:

<!-- example: limit-record -->
```go
var payload any
if err := json.NewDecoder(os.Stdin).Decode(&payload); err != nil {
	return err
}
limits := multiaccount.LimitFromStatusLine(payload, time.Now())
if len(limits) == 0 {
	return nil // the usual case, and nothing was read
}
claude, err := multiaccount.Detect(in, multiaccount.DetectOptions{})
if err != nil {
	return err
}
_, elsewhere := in.Env["CLAUDE_SECURESTORAGE_CONFIG_DIR"]
if claude.Current == nil || elsewhere || len(claude.Current.OverriddenBy) > 0 {
	return nil // an API key or the login of another directory was used, so it is not the limit of this login
}
for _, limit := range limits {
	limit.UpdatedBy = "my-tool"
	if _, err := multiaccount.MarkLimitedFor(in, claude.Current, limit); err != nil {
		return err
	}
	fmt.Println(claude.Current.Label, "is limited until", limit.Until.Year())
}
```

Then find another account that has no limit now:

<!-- example: limit-next -->
```go
accounts, err := multiaccount.SelectAccounts(in, nil, multiaccount.DetectOptions{NoLogins: true})
if err != nil {
	return err
}
var names []string
for _, account := range accounts {
	names = append(names, account.Name)
}
next, err := multiaccount.NextFrom(in, names, "default", time.Now(), "")
if err != nil {
	return err
}
if next.Account == nil {
	fmt.Println("every account has a limit")
} else {
	fmt.Println("go on with", *next.Account)
}
```

With one account that is not limited, the answer is that account.

### Go on with a session on another account

<!-- example: move -->
```go
session := "default:4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10"
plan, err := multiaccount.PlanMove(in, session, "work") // changes nothing
if err != nil {
	return err
}
if plan.CrossesOrg != multiaccount.TriFalse {
	return errors.New("ask the user: the admins of the other organization can read it")
}
moved, err := multiaccount.MoveSession(in, session, "work", multiaccount.MoveOptions{})
if err != nil {
	return err // SESSION_LIVE: it still runs
}
accounts, err := multiaccount.SelectAccounts(in, []string{"work"}, multiaccount.DetectOptions{})
if err != nil {
	return err
}
cmd := exec.Command("claude", moved.Resume.Args...)
if moved.Resume.Cwd != nil {
	cmd.Dir = *moved.Resume.Cwd
}
cmd.Env = multiaccount.ApplyEnv(in.Platform, os.Environ(), accounts[0].LaunchEnv)
cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
return cmd.Run()
```

The original stays where it was.

## Only in Go

- **Errors** are `*multiaccount.Error`, with a `Code` such as `multiaccount.CodeAccountNotFound`. Use `errors.As`.
- **Two functions instead of one.** `Usage(in, "work")` takes a name, and `UsageFor(in, account)` an account from `Detect`. Prefer the
  second. It also works for an account without a name.
- **Tests.** `Inputs` is a plain struct. Take that of `FromProcess` and replace `Home`, `Cwd` and `Env`, and your test does not see
  the accounts of the person who runs it.

[MIT](LICENSE)
