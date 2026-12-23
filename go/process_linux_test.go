package multiaccount

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"testing"
	"time"
)

// A process in a chroot has the namespaces of the caller, and its paths mean something else.
func TestAccountOfProcessInChroot(t *testing.T) {
	home := resolved(t, t.TempDir())
	if err := os.Mkdir(filepath.Join(home, ".claude"), 0o700); err != nil {
		t.Fatal(err)
	}
	write(t, filepath.Join(home, ".claude.json"), "{}")
	in, err := FromProcess()
	if err != nil {
		t.Fatal(err)
	}
	in.Home, in.Cwd, in.Env = home, home, map[string]string{"HOME": home}
	for root, want := range map[string]bool{"/": true, "/usr": false} { // /usr has a bin and libraries of its own on most systems
		cmd := exec.Command("/bin/sleep", "60")
		cmd.Env = []string{"HOME=" + home}
		cmd.SysProcAttr = &syscall.SysProcAttr{Chroot: root, Cloneflags: syscall.CLONE_NEWUSER,
			UidMappings: []syscall.SysProcIDMap{{HostID: os.Getuid(), Size: 1}}, GidMappings: []syscall.SysProcIDMap{{HostID: os.Getgid(), Size: 1}}}
		if err := cmd.Start(); err != nil {
			t.Skip("no chroot here: ", err)
		}
		proc := "/proc/" + fmtInt(cmd.Process.Pid)
		ready := false
		for wait := 0; wait < 200 && !ready; wait++ {
			b, _ := os.ReadFile(proc + "/environ")
			at, _ := os.Readlink(proc + "/root")
			if ready = len(b) > 0 && at == root; !ready {
				time.Sleep(10 * time.Millisecond)
			}
		}
		got, err := AccountOfProcess(in, cmd.Process.Pid, DetectOptions{})
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
		if !ready {
			t.Skip("a program does not run in ", root)
		}
		if err != nil || (got.Account != nil) != want || !want && got.Reason != ReasonNoRecord {
			t.Errorf("with the root %s: %+v, %v", root, got, err)
		}
	}
}

// A process can have a variable twice, and nobody knows which one it goes by.
func TestAccountOfProcessWithAVariableTwice(t *testing.T) {
	in := machine(t, ".claude.json", "{}", ".claude-work/.claude.json", "{}")
	in.Processes = OSProcessTable{}
	work := "CLAUDE_CONFIG_DIR=" + filepath.Join(in.Home, ".claude-work")
	for second, want := range map[string]string{work: "", "CLAUDE_CONFIG_DIR=" + in.Home: ReasonNoRecord} {
		p, err := os.StartProcess("/bin/sleep", []string{"sleep", "60"}, &os.ProcAttr{Env: []string{"HOME=" + in.Home, work, second}}) // exec.Command would drop one
		if err != nil {
			t.Fatal(err)
		}
		for wait := 0; wait < 200; wait++ {
			if b, _ := os.ReadFile("/proc/" + fmtInt(p.Pid) + "/environ"); len(b) > 0 {
				break
			}
			time.Sleep(10 * time.Millisecond)
		}
		got, err := AccountOfProcess(in, p.Pid, DetectOptions{})
		_ = p.Kill()
		_, _ = p.Wait()
		if err != nil || got.Reason != want || (got.Account != nil) != (want == "") {
			t.Errorf("with %s: %+v, %v", second, got, err)
		}
	}
}
