package multiaccount_test

import (
	"fmt"
	"os"
	"os/exec"

	multiaccount "github.com/PeterSR/claude-code-multi-account-spec/go"
)

// Read what every account on this machine holds.
func ExampleDetect() {
	in, err := multiaccount.FromProcess()
	if err != nil {
		panic(err)
	}
	claude, err := multiaccount.Detect(in, multiaccount.DetectOptions{})
	if err != nil {
		fmt.Println(err) // CLAUDE_NOT_FOUND where Claude Code has not been used
		return
	}
	for _, account := range claude.Accounts {
		fmt.Println(account.Label, account.ConfigDir)
	}
}

// Start Claude Code on the account that applies in the working directory.
func ExampleLaunchEnv() {
	in, err := multiaccount.FromProcess()
	if err != nil {
		panic(err)
	}
	launch, err := multiaccount.LaunchEnv(in, multiaccount.ResolveOptions{})
	if err != nil {
		fmt.Println(err) // do not start it: it would run on the wrong account
		return
	}
	cmd := exec.Command("claude")
	cmd.Env = multiaccount.ApplyEnv(in.Platform, os.Environ(), launch.EnvDelta)
	fmt.Println(cmd.Path)
}

// Start Claude Code on an account that the user has chosen by name.
func ExampleSelectAccounts() {
	in, err := multiaccount.FromProcess()
	if err != nil {
		panic(err)
	}
	accounts, err := multiaccount.SelectAccounts(in, []string{"work"}, multiaccount.DetectOptions{})
	if err != nil {
		fmt.Println(err) // ACCOUNT_NOT_FOUND for a name that does not exist
		return
	}
	if by := accounts[0].OverriddenBy; len(by) > 0 {
		fmt.Println("this login is replaced by", by) // such as an API key in the environment
	}
	cmd := exec.Command("claude")
	cmd.Env = multiaccount.ApplyEnv(in.Platform, os.Environ(), accounts[0].LaunchEnv)
	fmt.Println(cmd.Path)
}

// Find the sessions of the project in the working directory, in every account.
func ExampleSessionsForAll() {
	in, err := multiaccount.FromProcess()
	if err != nil {
		panic(err)
	}
	sessions, err := multiaccount.SessionsForAll(in, in.Cwd)
	if err != nil {
		fmt.Println(err)
		return
	}
	for _, s := range sessions {
		fmt.Println(s.ConfigDir, s.ID)
	}
}

// Find every session of every account.
func ExampleAllSessions() {
	in, err := multiaccount.FromProcess()
	if err != nil {
		panic(err)
	}
	all, err := multiaccount.AllSessions(in)
	if err != nil {
		fmt.Println(err)
		return
	}
	for _, s := range all.Sessions {
		fmt.Println(s.Mtime, s.TranscriptPath)
	}
	for _, path := range all.Unread {
		fmt.Println("cannot be read, so sessions may be missing:", path)
	}
}

// Tell which account each transcript of an index belongs to.
func ExampleAccountOfFile() {
	in, err := multiaccount.FromProcess()
	if err != nil {
		panic(err)
	}
	opts := multiaccount.DetectOptions{NoLogins: true}
	found, err := multiaccount.Detect(in, opts)
	if err != nil {
		fmt.Println(err)
		return
	}
	for _, path := range os.Args[1:] {
		account, err := multiaccount.AccountOfFile(in, path, multiaccount.AccountOfFileOptions{Detected: found, NoLogins: true})
		if err != nil || account == nil {
			continue // not in any account
		}
		fmt.Println(account.Label, path) // to resume it, start Claude Code with account.LaunchEnv
	}
}
