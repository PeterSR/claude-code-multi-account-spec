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
		fmt.Println(account.ConfigDir)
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
