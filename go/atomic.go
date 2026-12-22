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

// tryLock takes a proper-lockfile compatible lock once: mkdir <path>. A lock more than 10 s old is
// stale and is taken over by removing it and trying mkdir once more. Anything else that holds the
// lock, including a lost takeover race, is LOCK_BUSY.
func (w *world) tryLock(path string) error {
	err := w.fs.Mkdir(path, 0o700)
	if err == nil {
		return nil
	}
	if ErrnoOf(err) != EEXIST {
		return err
	}
	busy := newError(CodeLockBusy, path, "lock is held")
	fi, serr := w.fs.Lstat(path)
	if serr != nil || w.in.Clock.Now().Sub(fi.Mtime) <= lockStaleAfter {
		return busy
	}
	if err := w.fs.Rmdir(path); err != nil && ErrnoOf(err) != ENOENT {
		return err
	}
	if err := w.fs.Mkdir(path, 0o700); err != nil {
		if ErrnoOf(err) == EEXIST {
			return busy
		}
		return err
	}
	return nil
}

// lock takes the lock, retrying a held lock for at most Inputs.LockWait through the clock's
// [Sleeper], then gives up with LOCK_BUSY.
func (w *world) lock(path string) error {
	if err := w.needClock(); err != nil {
		return err
	}
	sleeper, _ := w.in.Clock.(Sleeper)
	var waited time.Duration
	for {
		err := w.tryLock(path)
		if err == nil {
			return nil
		}
		if e, ok := err.(*Error); !ok || e.Code != CodeLockBusy || sleeper == nil || waited >= w.in.LockWait {
			return err
		}
		sleeper.Sleep(lockPoll)
		waited += lockPoll
	}
}

// planned is what an operation is going to do: the lock it needs, "" for none, and the changes, made with it held.
type planned struct {
	lock string
	do   func() error
}

// maxPlans bounds how often an operation starts again because it belongs under another lock by now.
const maxPlans = 10

// locked runs an operation that takes a lock (A3, "look again under the lock"). plan makes every check and says what
// to do. It runs before the lock is taken, and again with a new world once it is held, since whatever was seen before
// can be different by then. Only the second plan is carried out, so plan must not keep anything outside.
func locked(in Inputs, plan func(w *world) (planned, error)) error {
	var last string
	for range maxPlans {
		w := newWorld(in)
		p, err := plan(w)
		if err != nil {
			return err
		}
		last = p.lock
		done := false
		err = w.inAccountDir(w.p.dirname(p.lock), func() error {
			if p.lock != "" {
				if err := w.lock(p.lock); err != nil {
					return err
				}
				defer w.unlock(p.lock)
			}
			now, err := plan(newWorld(in))
			if err != nil || now.lock != p.lock {
				return err
			}
			done = true
			return now.do()
		})
		if done || err != nil {
			return err
		}
	}
	return newError(CodeLockBusy, last, "what this lock is for changes all the time")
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
	lock := path + ".lock"
	if err := w.lock(lock); err != nil {
		return err
	}
	defer w.unlock(lock)
	return w.writeUnderLock(path, data)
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
