package multiaccount

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestKeyThroughJunction(t *testing.T) {
	home, err := OSFS{}.Realpath(t.TempDir())
	if err != nil || strings.HasPrefix(home, `\\?\`) {
		t.Fatalf("Realpath(temporary directory) = %q, %v", home, err)
	}
	real := filepath.Join(home, "Real")
	if err := os.Mkdir(real, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(real, ".claude.json"), []byte("{}"), 0o600); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(home, ".claude-work")
	if err := (OSFS{}).Symlink(real, link, LinkDir); err != nil {
		t.Fatal(err)
	}
	gone := filepath.Join(home, ".claude-gone")
	if err := (OSFS{}).Symlink(filepath.Join(home, "None"), gone, LinkDir); err != nil {
		t.Fatal(err)
	}
	in := Inputs{Env: map[string]string{}, Cwd: home, Home: home, Platform: PlatformWin32, CaseInsensitive: true, FS: OSFS{}, Clock: SystemClock{}}
	for dir, want := range map[string]string{link: real, strings.ToUpper(link): real, gone: filepath.Join(home, "None"), filepath.Join(link, "x"): filepath.Join(real, "x")} {
		if got, err := ConfigDirKey(in, dir); err != nil || got != want {
			t.Errorf("ConfigDirKey(%q) = %q, %v, want %q", dir, got, err, want)
		}
	}
	d, err := Detect(in, DetectOptions{})
	if err != nil || len(d.Accounts) != 1 || d.Accounts[0].Key != real || len(d.Unavailable) != 1 {
		t.Errorf("Detect = %+v, %v", d, err)
	}
}
