package multiaccount

import (
	"crypto/rand"
	"encoding/hex"
	"os"
	"strconv"
	"time"
)

const (
	lockStaleAfter = 10 * time.Second
	lockPoll       = 50 * time.Millisecond
)

func (w *world) tempSuffix() string {
	if w.in.TempSuffix != nil {
		return w.in.TempSuffix()
	}
	var b [6]byte
	_, _ = rand.Read(b[:])
	return strconv.Itoa(os.Getpid()) + "." + hex.EncodeToString(b[:])
}

// tryLock takes a proper-lockfile compatible lock once: mkdir <path>. A lock more than 10 s old is stale and is taken
// over. Anything else that holds the lock, including a lost takeover race, is LOCK_BUSY.
func (w *world) tryLock(path string) error {
	busy := newError(CodeLockBusy, path, "lock is held")
	if ok, err := w.makeLock(path); ok || err != nil {
		return err
	}
	if !w.isStale(path) {
		return busy
	}
	// Under a lock of its own, else the fresh lock of somebody who took it over since the look is removed.
	takeover := path + ".takeover"
	if ok, err := w.makeLock(takeover); err != nil {
		return err
	} else if !ok {
		if w.isStale(takeover) {
			w.unlock(takeover)
		}
		return busy
	}
	defer w.unlock(takeover)
	if !w.isStale(path) {
		return busy
	}
	if err := w.fs.Rmdir(path); err != nil && ErrnoOf(err) != ENOENT {
		return err
	}
	if ok, err := w.makeLock(path); ok || err != nil {
		return err
	}
	return busy
}

// makeLock makes the directory of a lock. It is false when it is there already.
func (w *world) makeLock(path string) (bool, error) {
	err := w.fs.Mkdir(path, 0o700)
	if ErrnoOf(err) == EEXIST {
		return false, nil
	}
	return err == nil, err
}

func (w *world) isStale(lock string) bool {
	fi, err := w.fs.Lstat(lock)
	return err == nil && w.in.Clock.Now().Sub(fi.Mtime) > lockStaleAfter
}

// lock takes the lock, retrying a held lock through the clock's [Sleeper], then gives up with LOCK_BUSY. waited is how
// long the operation has waited so far, at most Inputs.LockWait for all its locks.
func (w *world) lock(path string, waited *time.Duration) error {
	if err := w.needClock(); err != nil {
		return err
	}
	sleeper, _ := w.in.Clock.(Sleeper)
	for {
		err := w.tryLock(path)
		if err == nil {
			return nil
		}
		if !isBusy(err) || sleeper == nil || *waited >= w.in.LockWait {
			return err
		}
		sleeper.Sleep(lockPoll)
		*waited += lockPoll
	}
}

// under runs fn with a lock held, "" for none.
func (w *world) under(lock string, waited *time.Duration, fn func() error) error {
	if lock == "" {
		return fn()
	}
	if err := w.lock(lock, waited); err != nil {
		return err
	}
	defer w.unlock(lock)
	return fn()
}

// planned is what an operation is going to do: the lock it needs, "" for none, and the changes, made with it held.
type planned struct {
	lock string
	do   func() error
}

// maxPlans is how often an operation starts at most, when it turns out each time that it belongs under another lock by now.
const maxPlans = 10

// locked runs an operation that takes a lock (A3, "look again under the lock"). plan makes every check and says what
// to do. It runs before the lock is taken, and again with a new world once it is held, since whatever was seen before
// can be different by then. Only the second plan is carried out, so plan must not keep anything outside.
//
// A first plan that fails and names its lock all the same is not believed, since it can have seen the middle of somebody
// else's change. Its error counts only when the lock cannot be made at all, as in a directory that is not writable.
func locked(in Inputs, plan func(w *world) (planned, error)) error {
	var last string
	var waited time.Duration
	for range maxPlans {
		w := newWorld(in)
		p, first := plan(w)
		if first != nil && p.lock == "" {
			return first
		}
		last = p.lock
		looked, done := false, false
		err := w.underSlotLock(p.lock, &waited, func() error {
			return w.inAccountDir(w.p.dirname(p.lock), func() error {
				return w.under(p.lock, &waited, func() error {
					looked = true
					now, err := plan(newWorld(in))
					if err != nil || now.lock != p.lock {
						return err
					}
					done = true
					return now.do()
				})
			})
		})
		if first != nil && !looked && !isBusy(err) {
			return first
		}
		if done || err != nil {
			return err
		}
	}
	return newError(CodeLockBusy, last, "what this lock is for changes all the time")
}

func isBusy(err error) bool {
	e, ok := err.(*Error)
	return ok && e.Code == CodeLockBusy
}

// underSlotLock runs fn, which takes a lock, with the lock of the slot held when that lock is in ~/.claude. That
// directory can become another one while its path stays the same, and the lock of the slot prevents it. It is always taken
// first. Where the home directory is not writable fn runs without it, as in a container that mounts only ~/.claude. But not
// for a path through ~/.claude that is a link: somebody else can be able to switch it, such as a process outside a sandbox.
func (w *world) underSlotLock(lock string, waited *time.Duration, fn func() error) error {
	slot := w.slotLock()
	l, _ := w.slotPaths()
	dir := w.p.dirname(lock)
	byPath := w.samePath(dir, l) // first, since a switch between the two looks of sameDir makes one path two directories
	if lock == "" || lock == slot || !byPath && !w.sameDir(dir, l) {
		return fn()
	}
	err := w.lock(slot, waited)
	if err == nil {
		defer w.unlock(slot)
	} else if isBusy(err) || !isErrno(err, EACCES, EROFS) {
		return err
	} else if fi, no := w.lstatOrNil(l); byPath && (no != nil || fi != nil && fi.Type.IsLink()) {
		return err
	}
	return fn()
}

// inAccountDir runs fn, which writes in an account's directory. ~/.claude is made first when it is missing and
// only ~/.claude.json exists, and removed again when nothing was written.
func (w *world) inAccountDir(dir string, fn func() error) error {
	if d := w.listAccounts()[0]; dir == d.dir && w.counts(d) {
		if _, err := w.fs.Lstat(dir); isErrno(err, ENOENT) {
			switch err := w.fs.Mkdir(dir, 0o700); {
			case err == nil:
				defer func() { _ = w.fs.Rmdir(dir) }() // fails when it is not empty
			case !isErrno(err, EEXIST):
				return err
			}
		}
	}
	return fn()
}

func (w *world) unlock(path string) { _ = w.fs.Rmdir(path) }

// atomicWrite writes data to path under <path>.lock following the A3 file safety rules.
func (w *world) atomicWrite(path string, data []byte) error {
	return w.under(path+".lock", new(time.Duration), func() error { return w.writeUnderLock(path, data) })
}

// writeUnderLock writes path while the caller holds its lock: a symlink is followed one hop and
// the link kept (a link with a missing target is written through), the data goes to a temp file
// created with O_EXCL (mode 0600) in the target's directory, is synced and renamed over the
// target. The temp file is removed on error.
func (w *world) writeUnderLock(path string, data []byte) error {
	target := path
	if l, err := w.fs.Lstat(path); err == nil && l.Type.IsLink() {
		t, err := w.fs.Readlink(path)
		if err != nil {
			return err
		}
		if w.p.isAbs(t) {
			target = w.p.normalize(t)
		} else {
			target = w.p.join(w.p.dirname(path), t)
		}
	}
	tmp := target + ".tmp." + w.tempSuffix()
	f, err := w.fs.Open(tmp, OpenCreateExcl, 0o600)
	if err != nil {
		return err
	}
	if _, err = f.Write(data); err == nil {
		err = f.Sync()
	}
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err == nil {
		err = w.fs.Rename(tmp, target)
	}
	if err != nil {
		_ = w.fs.Unlink(tmp)
	}
	return err
}
