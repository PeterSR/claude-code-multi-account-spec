package multiaccount

import (
	"fmt"
	"slices"
	"strings"
)

// Slot states (B7).
const (
	SlotUnmanaged   = "unmanaged"
	SlotManaged     = "managed"
	SlotBroken      = "broken"
	SlotUnsupported = "unsupported"
)

// SlotInfo is the result of Slot, Adopt and Activate. Name is set only for a managed slot.
type SlotInfo struct {
	State string  `json:"state"`
	Name  *string `json:"name"`
	// Home is the id of the managed home in the slot, nil for another.
	Home *string `json:"home"`
}

// SlotOptions are the options of Adopt and Activate.
type SlotOptions struct {
	// Force proceeds although B3 reports an unknown session. It never overrides a live one.
	Force bool
	// ExemptPids lists pids whose session records the live-session check skips. The caller asserts that those
	// processes run with CLAUDE_CONFIG_DIR set to an account directory, or otherwise do not follow the slot,
	// such as a helper that only receives messages and keeps a session record for that.
	ExemptPids []int
}

// withoutPids drops the sessions whose pid is in pids.
func withoutPids(sessions []Session, pids []int) []Session {
	if len(pids) == 0 {
		return sessions
	}
	out := make([]Session, 0, len(sessions))
	for _, s := range sessions {
		if !slices.Contains(pids, s.PID) {
			out = append(out, s)
		}
	}
	return out
}

func (w *world) slotPaths() (l, j string) {
	return w.p.join(w.in.Home, ".claude"), w.p.join(w.in.Home, ".claude.json")
}

// linkTarget resolves a link's stored target: absolute as is, relative against $HOME.
func (w *world) linkTarget(target string) string {
	if w.p.isAbs(target) {
		return w.p.normalize(target)
	}
	return w.p.join(w.in.Home, target)
}

func (w *world) slot() SlotInfo {
	l, j := w.slotPaths()
	if w.in.Platform == PlatformDarwin ||
		(w.in.Platform == PlatformWin32 && (w.credmanInUse(j) || w.in.NoFileSymlinks)) {
		return SlotInfo{State: SlotUnsupported}
	}
	broken := SlotInfo{State: SlotBroken}
	li, err := w.fs.Lstat(l)
	if err != nil {
		if isErrno(err, ENOENT, ENOTDIR) {
			return SlotInfo{State: SlotUnmanaged}
		}
		return broken
	}
	if li.Type == TypeDir {
		return SlotInfo{State: SlotUnmanaged}
	}
	if !li.Type.IsLink() {
		return broken
	}
	tg, err := w.fs.Readlink(l)
	if err != nil {
		return broken
	}
	t := w.linkTarget(tg)
	name, _ := strings.CutPrefix(t, w.p.join(w.in.Home, ".claude-"))
	if id, ok := w.managedHome(t); ok {
		// straight to a managed home, so that a new name for it changes nothing here
		name = id
		if names := w.namesOfHome(id); len(names) > 0 {
			name = names[0]
		} else if w.dirState(t) == StateOK {
			w.extra(id, t)
		}
	} else if !ValidName(name) || name == DefaultName || w.p.join(w.in.Home, ".claude-"+name) != t {
		return broken
	}
	if ti, err := w.fs.Stat(t); err != nil || ti.Type != TypeDir {
		return broken
	}
	ji, err := w.fs.Lstat(j)
	if err != nil || ji.Type != TypeSymlink {
		return broken
	}
	jt, err := w.fs.Readlink(j)
	if err != nil {
		return broken
	}
	want := w.p.join(t, ".claude.json")
	jt = w.linkTarget(jt)
	if jt != want {
		return broken
	}
	if fi, err := w.fs.Lstat(jt); err != nil {
		if !isErrno(err, ENOENT, ENOTDIR) {
			return broken
		}
	} else if fi.Type != TypeFile {
		return broken
	}
	if ci, err := w.fs.Lstat(w.p.join(t, ".credentials.json")); err == nil && ci.Type.IsLink() {
		return broken
	}
	info := SlotInfo{State: SlotManaged, Name: strp(name)}
	if a := w.account(name); a != nil {
		info.Home = optStr(a.home)
	}
	return info
}

// Slot reports the state of the active slot, ~/.claude and ~/.claude.json as links (B7).
func Slot(in Inputs) (res *SlotInfo, err error) {
	defer func() { err = ioErr(err) }()
	s := newWorld(in).slot()
	return &s, nil
}

// lstatOrNil is Lstat where a missing entry is (nil, nil).
func (w *world) lstatOrNil(path string) (*FileInfo, error) {
	fi, err := w.fs.Lstat(path)
	if err != nil {
		if isErrno(err, ENOENT, ENOTDIR) {
			return nil, nil
		}
		return nil, err
	}
	return &fi, nil
}

// probeSymlinks checks that links can be created, before anything is moved.
func (w *world) probeSymlinks() error {
	p := w.p.join(w.in.Home, ".claude-slot-probe.tmp."+w.tempSuffix())
	if err := w.fs.Symlink("probe-target", p, LinkFile); err != nil {
		if w.p.win {
			return newError(CodeSlotUnsupported, "", "cannot create symlinks: %v", err)
		}
		return &Error{Code: CodeIOError, Path: p, Message: "cannot create symlinks: " + err.Error(), cause: err}
	}
	return w.fs.Unlink(p)
}

// Adopt turns an unmanaged slot into a managed one: it moves ~/.claude to a new managed home
// (or creates one when ~/.claude does not exist) and ~/.claude.json into it, then creates the alias name and
// both links (B7). It runs under ~/.claude-slot.lock, refuses while default has a live (or
// unknown, unless forced) session, verifies that links can be created before moving anything and
// rolls every step back if a later one fails. What cannot go back is IO_ERROR, and the error says where it is. All
// checks are made again once the lock is held. No credential is rewritten. It returns the
// recomputed slot.
func Adopt(in Inputs, name string, opts SlotOptions) (res *SlotInfo, err error) {
	defer func() { err = ioErr(err) }()
	err = locked(in, func(w *world) (planned, error) {
		had, err := w.adoptable(name)
		return planned{w.slotLockUnless(err), func() error {
			if err := w.notInUse(w.configHome(DefaultName), opts.Force, opts.ExemptPids, nil); err != nil {
				return err
			}
			if err := w.probeSymlinks(); err != nil {
				return err
			}
			if err := w.adopt(name, had); err != nil {
				return err
			}
			now := newWorld(in).slot()
			res = &now
			return nil
		}}, err
	})
	if err != nil {
		return nil, err
	}
	return res, nil
}

func (w *world) slotLock() string { return w.p.join(w.in.Home, ".claude-slot.lock") }

// slotLockUnless is the lock of the slot, or "" for an error that would be the same at any other moment.
func (w *world) slotLockUnless(err error) string {
	if e, ok := err.(*Error); ok && slices.Contains([]string{CodeSlotUnsupported, CodeInvalidName, CodeReservedName}, e.Code) {
		return ""
	}
	return w.slotLock()
}

// slotHas says which of ~/.claude and ~/.claude.json are there.
type slotHas struct{ dir, config bool }

// adoptable makes the checks of Adopt.
func (w *world) adoptable(name string) (had slotHas, err error) {
	s := w.slot()
	if s.State == SlotUnsupported {
		return had, newError(CodeSlotUnsupported, "", "the login does not follow a link on this platform")
	}
	if err := w.checkSlotName(name); err != nil {
		return had, err
	}
	if err := w.checkNewName(name); err != nil {
		return had, err
	}
	if s.State != SlotUnmanaged {
		return had, newError(CodeSlotState, "", "slot is %s, want %s", s.State, SlotUnmanaged)
	}
	if p, err := w.taken(name); err != nil {
		return had, err
	} else if p != "" {
		return had, newError(CodeAccountExists, p, "account %q exists", name)
	}
	l, j := w.slotPaths()
	li, err := w.lstatOrNil(l)
	if err != nil {
		return had, err
	}
	ji, err := w.lstatOrNil(j)
	if err != nil {
		return had, err
	}
	had = slotHas{li != nil, ji != nil}
	inner := w.p.join(l, ".claude.json")
	var ii *FileInfo
	if li != nil {
		if ii, err = w.lstatOrNil(inner); err != nil {
			return had, err
		}
	}
	if ji != nil && ii != nil {
		return had, newError(CodeSlotConflict, inner, "both %s and %s exist", j, inner)
	}
	if ji != nil && ji.Type != TypeFile {
		return had, newError(CodeSlotTargetInvalid, j, "%s is not a regular file", j)
	}
	if ji == nil && ii != nil && ii.Type != TypeFile {
		return had, newError(CodeSlotTargetInvalid, inner, "%s is not a regular file", inner)
	}
	if li != nil {
		cred := w.p.join(l, ".credentials.json")
		if ci, err := w.lstatOrNil(cred); err != nil {
			return had, err
		} else if ci != nil && ci.Type.IsLink() {
			return had, newError(CodeSlotTargetInvalid, cred, "%s is a link", cred)
		}
	}
	return had, nil
}

// adopt makes the changes of Adopt, or none. When something cannot go back, the error says where it is.
func (w *world) adopt(name string, had slotHas) error {
	l, j := w.slotPaths()
	id, a, err := w.newHomeDir()
	if err != nil {
		return err
	}
	aj := w.p.join(a, ".claude.json")
	configMoved, named, linked := false, false, false
	fail := func(cause error) error {
		if linked {
			w.removeLinkTo(l, a)
		}
		if named {
			_ = w.dropLink(name)
		}
		configBack := !configMoved || w.renameBack(aj, j) == nil
		var paths, left []string
		if !had.dir {
			_ = w.fs.Rmdir(a) // fails when it is not empty
		} else if w.renameBack(a, l) != nil {
			paths, left = append(paths, a), append(left, l+" is now "+a)
		} else {
			aj = w.p.join(l, ".claude.json")
		}
		if !configBack {
			paths, left = append(paths, aj), append(left, j+" is now "+aj)
		}
		if left == nil {
			return cause
		}
		return &Error{Code: CodeIOError, Path: paths[0], Message: strings.Join(left, " and ") + ", and could not be put back: " + cause.Error(), cause: cause}
	}
	if had.dir {
		err = w.fs.Rename(l, a)
	} else {
		err = w.fs.Mkdir(a, 0o700)
	}
	if err != nil {
		return err
	}
	// What was moved must be what was looked at. When this process stood still for longer than its lock lasts, both can be
	// links into the home that somebody else has made meanwhile, and moving the second would replace the real file there.
	if fi, err := w.fs.Lstat(a); err != nil || fi.Type != TypeDir {
		return fail(changed())
	}
	if had.config {
		if fi, err := w.lookAt(aj); err != nil {
			return fail(err)
		} else if fi != nil {
			inner := w.p.join(l, ".claude.json")
			return fail(newError(CodeSlotConflict, inner, "both %s and %s exist", j, inner))
		}
		if fi, err := w.fs.Lstat(j); err != nil || fi.Type != TypeFile {
			return fail(changed())
		}
		if err := w.fs.Rename(j, aj); err != nil {
			return fail(err)
		}
		configMoved = true
	}
	if err := w.writeAlias(id, a, name); err != nil {
		return fail(err)
	}
	named = true
	if err := w.fs.Symlink(a, l, LinkDir); isErrno(err, EEXIST) {
		return fail(changed())
	} else if err != nil {
		return fail(err)
	}
	linked = true
	if err := w.fs.Symlink(aj, j, LinkFile); isErrno(err, EEXIST) {
		return fail(changed())
	} else if err != nil {
		return fail(err)
	}
	return nil
}

func changed() error { return newError(CodeSlotState, "", "the slot was changed by somebody else") }

// renameBack undoes a rename, never over what somebody has made there in the meantime.
func (w *world) renameBack(from, to string) error {
	fi, err := w.lookAt(to)
	if err != nil {
		return err
	}
	if fi != nil {
		return fsErr("rename", to, EEXIST)
	}
	return w.fs.Rename(from, to)
}

// linksTo says whether path is a link to target.
func (w *world) linksTo(path, target string) bool {
	t, err := w.fs.Readlink(path)
	return err == nil && w.linkTarget(t) == target
}

// removeLinkTo removes a link that was made here, unless something else has taken its place.
func (w *world) removeLinkTo(path, target string) {
	if w.linksTo(path, target) {
		_ = w.removeLink(path)
	}
}

// removeLink removes a symlink or junction, never its target.
func (w *world) removeLink(path string) error {
	if fi, err := w.fs.Lstat(path); err == nil && fi.Type == TypeJunction {
		return w.fs.Rmdir(path)
	}
	return w.fs.Unlink(path)
}

// Activate re-points a managed slot at an account (B7), straight at the directory of a managed home. Under ~/.claude-slot.lock it refuses
// while the current slot account has a live (or unknown, unless forced) session, then replaces
// ~/.claude.json first and ~/.claude second. Where renames can replace a link each link is created
// under a temp name and renamed over the old one. On Windows a junction cannot be replaced by a
// rename, so ~/.claude is removed and created again, which leaves a short gap in which it does
// not exist. When ~/.claude cannot be replaced, ~/.claude.json is put back, or the error says where it has to lead.
// All checks are made again once the lock is held. It returns the recomputed slot.
func Activate(in Inputs, name string, opts SlotOptions) (res *SlotInfo, err error) {
	defer func() { err = ioErr(err) }()
	err = locked(in, func(w *world) (planned, error) {
		s, home, err := w.activatable(name)
		return planned{w.slotLockUnless(err), func() error {
			if err := w.notInUse(w.configHome(*s.Name), opts.Force, opts.ExemptPids, nil); err != nil {
				return err
			}
			if err := w.activate(home); err != nil {
				return err
			}
			now := newWorld(in).slot()
			res = &now
			return nil
		}}, err
	})
	if err != nil {
		return nil, err
	}
	return res, nil
}

// activatable makes the checks of Activate. It gives the slot as it is and the directory it is to lead to.
func (w *world) activatable(name string) (s SlotInfo, home string, err error) {
	s = w.slot()
	if s.State == SlotUnsupported {
		return s, "", newError(CodeSlotUnsupported, "", "the login does not follow a link on this platform")
	}
	if err := w.checkSlotName(name); err != nil {
		return s, "", err
	}
	target, err := w.gate(name)
	if err != nil {
		return s, "", err
	}
	if s.State != SlotManaged {
		return s, "", newError(CodeSlotState, "", "slot is %s, want %s", s.State, SlotManaged)
	}
	a := w.realDir(target)
	cred := w.p.join(a, ".credentials.json")
	if ci, err := w.lstatOrNil(cred); err != nil {
		return s, "", err
	} else if ci != nil && ci.Type.IsLink() {
		return s, "", newError(CodeSlotTargetInvalid, cred, "%s is a link", cred)
	}
	aj := w.p.join(a, ".claude.json")
	if ci, err := w.lstatOrNil(aj); err != nil {
		return s, "", err
	} else if ci != nil && ci.Type != TypeFile {
		return s, "", newError(CodeSlotTargetInvalid, aj, "%s is not a regular file", aj)
	}
	return s, a, nil
}

// activate points both links of a managed slot at a directory, or leaves both as they are.
func (w *world) activate(a string) error {
	l, j := w.slotPaths()
	aj := w.p.join(a, ".claude.json")
	was, err := w.fs.Readlink(j)
	if err != nil {
		return err
	}
	if err := w.replaceLink(aj, j, LinkFile, false); err != nil {
		return err
	}
	cause := w.replaceLink(a, l, LinkDir, w.p.win)
	if cause == nil {
		return nil
	}
	if w.linksTo(j, aj) && w.replaceLink(was, j, LinkFile, false) == nil {
		return cause
	}
	return &Error{Code: CodeIOError, Path: j, Message: fmt.Sprintf("%s could not be put back and has to be made a link to %s again: %v", j, was, cause), cause: cause}
}

// replaceLink points path at target. By default a fresh link is created under a temp name and
// renamed over path. With removeFirst (a Windows junction) path is removed and created again; if
// the create fails the old link is restored.
func (w *world) replaceLink(target, path string, kind LinkKind, removeFirst bool) error {
	if removeFirst {
		old, err := w.fs.Readlink(path)
		if err != nil {
			return err
		}
		if err := w.removeLink(path); err != nil {
			return err
		}
		err = w.fs.Symlink(target, path, kind)
		if err == nil || w.fs.Symlink(old, path, kind) == nil {
			return err
		}
		return &Error{Code: CodeIOError, Path: path, Message: fmt.Sprintf("%s was removed and has to be made a link to %s again: %v", path, old, err), cause: err}
	}
	tmp := path + ".tmp." + w.tempSuffix()
	if err := w.fs.Symlink(target, tmp, kind); err != nil {
		return err
	}
	if err := w.fs.Rename(tmp, path); err != nil {
		_ = w.removeLink(tmp)
		return err
	}
	return nil
}
