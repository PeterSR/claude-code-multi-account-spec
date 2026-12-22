//go:build !windows

package multiaccount

import (
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"syscall"
)

const (
	sysNoFollow = syscall.O_NOFOLLOW
	sysNonBlock = syscall.O_NONBLOCK
)

func isJunction(string) bool { return false }

func identityOf(fi os.FileInfo, _ string, _ bool) (dev, ino uint64, err error) {
	if st, ok := fi.Sys().(*syscall.Stat_t); ok {
		return uint64(st.Dev), uint64(st.Ino), nil
	}
	return 0, 0, EIO
}

func realpathOS(path string, listings *map[string][]string) (string, error) {
	p, err := filepath.EvalSymlinks(path)
	if err != nil {
		return "", err
	}
	if p, err = filepath.Abs(p); err != nil || runtime.GOOS != "darwin" {
		return p, err
	}
	return storedCase(p, listings), nil
}

// storedCase spells every part of a path as its directory lists it. What cannot be listed stays as it is. A
// directory is listed once for a cache, which can be nil.
func storedCase(path string, cache *map[string][]string) string {
	listings := map[string][]string{}
	if cache != nil {
		listings = *cache
	}
	out := "/"
	for _, c := range strings.Split(strings.Trim(path, "/"), "/") {
		names, listed := listings[out]
		if !listed {
			names, _ = OSFS{}.ReadDir(out)
			listings[out] = names
		}
		if _, found := slices.BinarySearch(names, c); !found {
			for _, n := range names {
				if strings.EqualFold(nfc(n), nfc(c)) {
					c = n
					break
				}
			}
		}
		out = filepath.Join(out, c)
	}
	return out
}

func symlinkOS(target, path string, _ LinkKind) error { return os.Symlink(target, path) }
