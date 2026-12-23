package multiaccount

import (
	"context"
	"errors"
	"io/fs"
	"os"
	"os/exec"
	"os/user"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
)

// FromProcess fills [Inputs] from the running process: its environment, physical working
// directory, home directory (Node's os.homedir rules: $HOME if set and non-empty, else the
// password database; %USERPROFILE% on Windows), platform, user name from the OS user database,
// the real filesystem, clock and process table. On Windows it also probes whether file symlinks
// can be created, and gives the variables that the library reads their usual spelling. It also sets a short lock retry. A working directory that has been deleted is an empty Cwd. It is
// the only place the library reads process globals.
func FromProcess() (Inputs, error) {
	cwd, err := os.Getwd()
	if err != nil {
		cwd = ""
	} else if real, err := (OSFS{}).Realpath(cwd); err == nil {
		cwd = real
	}
	platform := PlatformLinux
	switch runtime.GOOS {
	case "darwin":
		platform = PlatformDarwin
	case "windows":
		platform = PlatformWin32
	}
	env := envMap(platform, os.Environ())
	home := env["HOME"]
	if platform == PlatformWin32 {
		home = env["USERPROFILE"]
	}
	userName := ""
	if u, err := user.Current(); err == nil {
		userName = u.Username
		if home == "" {
			home = u.HomeDir
		}
	}
	if home == "" {
		return Inputs{}, os.ErrNotExist
	}
	in := Inputs{
		Env: env, Cwd: cwd, Home: home, Platform: platform,
		CaseInsensitive: platform != PlatformLinux,
		FS:              OSFS{}, Clock: SystemClock{}, Processes: OSProcessTable{},
		UserName: userName, LockWait: 2 * time.Second,
	}
	if platform == PlatformWin32 {
		in.NoFileSymlinks = !canCreateFileSymlink(home)
	}
	return in, nil
}

// readVariables are the variables the library reads, and the one that names the home directory on Windows (A4).
var readVariables = []string{
	"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "APPDATA", "CLAUDECODE", "CLAUDE_CODE_CUSTOM_OAUTH_URL",
	"CLAUDE_CODE_FORCE_WINDOWS_CREDMAN", EnvMultiAccount, EnvSource, "CLAUDE_CODE_OAUTH_TOKEN",
	"CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD", "CLAUDE_CODE_USE_BEDROCK",
	"CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_VERTEX", EnvConfigDir, EnvSecureStorageConfigDir, "LOCALAPPDATA", "USER",
	"USERPROFILE", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
}

// envMap is an environment in the form of [os.Environ] as a map. Windows finds a variable whatever its case, so there
// the variables that the library reads get their usual spelling. Of several spellings the usual one wins, then the first.
func envMap(platform string, environ []string) map[string]string {
	usual := map[string]string{}
	if platform == PlatformWin32 {
		for _, k := range readVariables {
			usual[fold(k)] = k
		}
	}
	env := map[string]string{}
	for _, kv := range environ {
		k, v, ok := strings.Cut(kv, "=")
		if !ok || k == "" {
			continue
		}
		name := k
		if u := usual[fold(k)]; u != "" {
			name = u
		}
		if _, has := env[name]; !has || name == k {
			env[name] = v
		}
	}
	return env
}

// canCreateFileSymlink creates and removes a file symlink in dir.
func canCreateFileSymlink(dir string) bool {
	probe := filepath.Join(dir, ".claude-symlink-probe.tmp."+strconv.Itoa(os.Getpid()))
	_ = os.Remove(probe)
	if err := os.Symlink("probe-target", probe); err != nil {
		return false
	}
	_ = os.Remove(probe)
	return true
}

// OSProcessTable reads the real process table and computes the pid domain and process start
// markers exactly as Claude Code does (SPEC B3).
type OSProcessTable struct{}

// PidDomain returns "linux:<trim(/etc/machine-id)>:<readlink(/proc/self/ns/pid)>" on Linux and
// WSL (an unreadable part is empty, as in Claude Code), "linux:<lower-cased host name>" on
// Windows and the literal "linux" otherwise.
func (OSProcessTable) PidDomain() string {
	switch runtime.GOOS {
	case "windows":
		h, _ := os.Hostname()
		return "linux:" + strings.ToLower(h)
	case "linux":
		id, _ := os.ReadFile("/etc/machine-id")
		ns, _ := os.Readlink("/proc/self/ns/pid")
		return "linux:" + strings.TrimSpace(string(id)) + ":" + ns
	}
	return "linux"
}

// Lookup implements [ProcessTable]. Linux: field 22 of /proc/<pid>/stat. Windows: the creation
// FILETIME as procStartFt. Elsewhere: `ps -o lstart= -p <pid>` with LC_ALL=C and TZ=UTC, trimmed.
// A missing process is ProcNone; a read error, timeout or unparseable output is ProcError.
func (OSProcessTable) Lookup(pid int) (ProcessInfo, LookupState) {
	switch runtime.GOOS {
	case "windows":
		ft, st := procStartFt(pid)
		if st != ProcFound {
			return ProcessInfo{}, st
		}
		return ProcessInfo{StartFt: &ft}, ProcFound
	case "linux":
		b, err := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat")
		if err != nil {
			if errors.Is(err, fs.ErrNotExist) || errors.Is(err, syscall.ESRCH) {
				return ProcessInfo{}, ProcNone
			}
			return ProcessInfo{}, ProcError
		}
		s, ok := procStatStartTime(string(b))
		if !ok {
			return ProcessInfo{}, ProcError
		}
		return ProcessInfo{Start: &s}, ProcFound
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "ps", "-o", "lstart=", "-p", strconv.Itoa(pid))
	cmd.Env = append(os.Environ(), "LC_ALL=C", "TZ=UTC")
	out, err := cmd.Output()
	s := strings.TrimSpace(string(out))
	if err != nil {
		var ee *exec.ExitError
		if errors.As(err, &ee) && ee.ExitCode() == 1 && s == "" && ctx.Err() == nil {
			return ProcessInfo{}, ProcNone
		}
		return ProcessInfo{}, ProcError
	}
	if s == "" {
		return ProcessInfo{}, ProcNone
	}
	return ProcessInfo{Start: &s}, ProcFound
}

// Environ implements [ProcessEnvironment], on Linux only. A process in another mount or pid namespace, or with another root
// directory, is not read, nor is one of another user. A variable that is there twice with two values makes the whole unknown.
func (OSProcessTable) Environ(pid int) (map[string]string, bool) {
	if runtime.GOOS != "linux" {
		return nil, false
	}
	proc := "/proc/" + strconv.Itoa(pid)
	for _, ns := range []string{"/ns/mnt", "/ns/pid"} {
		own, err := os.Readlink("/proc/self" + ns)
		if its, err2 := os.Readlink(proc + ns); err != nil || err2 != nil || its != own {
			return nil, false
		}
	}
	if !sameRoot(proc) {
		return nil, false
	}
	b, err := os.ReadFile(proc + "/environ")
	if err != nil {
		return nil, false
	}
	env := map[string]string{}
	for _, kv := range strings.Split(string(b), "\x00") {
		k, v, ok := strings.Cut(kv, "=")
		if !ok || k == "" {
			continue
		}
		if had, twice := env[k]; twice && had != v {
			return nil, false
		}
		env[k] = v
	}
	return env, len(env) > 0
}

// sameRoot says whether a process has the root directory of this one. The text of the link is not enough: from inside a chroot, that
// of a process outside of it is the same.
func sameRoot(proc string) bool {
	own, err := os.Readlink("/proc/self/root")
	its, err2 := os.Readlink(proc + "/root")
	if err != nil || err2 != nil || its != own {
		return false
	}
	ownDir, err := os.Stat("/proc/self/root/")
	itsDir, err2 := os.Stat(proc + "/root/")
	return err == nil && err2 == nil && os.SameFile(ownDir, itsDir)
}

// procStatStartTime returns field 22 (starttime) of a /proc/<pid>/stat line. The command name is
// parenthesised and may contain spaces and parentheses, so fields count from after the last ")".
func procStatStartTime(stat string) (string, bool) {
	i := strings.LastIndexByte(stat, ')')
	if i < 0 {
		return "", false
	}
	// after ")" the first field is the state (field 3), so starttime (field 22) is index 19
	f := strings.Fields(stat[i+1:])
	if len(f) < 20 {
		return "", false
	}
	return f[19], true
}
