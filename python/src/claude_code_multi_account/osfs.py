"""Real filesystem adapter. This is the only module that talks to the operating system."""

from __future__ import annotations

import copy
import errno
import io
import os
import posixpath
import stat as stat_mod
import sys
from collections.abc import Callable
from typing import TypeVar

from .fs import DEVICE, DIR, FIFO, FILE, JUNCTION, SYMLINK, FsError, ReadHandle, Stat
from .nfc import nfc

_T = TypeVar("_T")


def _code(exc: OSError) -> str:
    if exc.errno is None:
        return "EIO"
    return errno.errorcode.get(exc.errno, "EIO")


def _call(path: str, fn: Callable[[], _T], op: str = "") -> _T:
    try:
        return fn()
    except OSError as exc:
        code = _code(exc)
        raise FsError(code, path, f"{op} {path}: {code}" if op else None) from exc
    except ValueError as exc:  # a NUL or a lone surrogate, which no file system path holds
        raise FsError("EINVAL", path) from exc


_Listings = dict[str, tuple[set[str], dict[str, str]]]  # the names of a directory, and each by its folded form


def _stored_case(path: str, listings: _Listings) -> str:
    """Spell every part of an absolute POSIX path as its directory lists it (macOS). What cannot be listed stays
    as it is."""
    out = "/"
    for part in filter(None, path.split("/")):
        found = listings.get(out)
        if found is None:
            try:
                listed = os.listdir(out)
            except OSError:
                listed = []
            folded: dict[str, str] = {}
            for n in listed:
                folded.setdefault(nfc(n).casefold(), n)
            found = listings[out] = set(listed), folded
        names, folded = found
        if part not in names:
            part = folded.get(nfc(part).casefold(), part)
        out = posixpath.join(out, part)
    return out


_MOUNT_POINT_TAG = getattr(stat_mod, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
# Windows opens a file in text mode unless asked otherwise, which rewrites line ends and stops at Ctrl-Z. POSIX has no such flag.
_BINARY = getattr(os, "O_BINARY", 0)
_EXTENDED_PREFIX = "\\\\?\\"
_EXTENDED_UNC = "\\\\?\\UNC\\"


def _kind(st: os.stat_result, follow: bool) -> str:
    mode = st.st_mode
    attrs = getattr(st, "st_file_attributes", 0)
    reparse = getattr(stat_mod, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if not follow and attrs & reparse and getattr(st, "st_reparse_tag", 0) == _MOUNT_POINT_TAG:
        return JUNCTION  # only a mount point reparse tag is a junction (not OneDrive placeholders)
    if stat_mod.S_ISLNK(mode):
        return SYMLINK
    if stat_mod.S_ISDIR(mode):
        return DIR
    if stat_mod.S_ISREG(mode):
        return FILE
    if stat_mod.S_ISFIFO(mode):
        return FIFO
    return DEVICE


def _to_stat(st: os.stat_result, path: str, follow: bool) -> Stat:
    mtime = (st.st_mtime_ns // 1_000_000) / 1000  # finer digits are dropped, never rounded up
    return Stat(_kind(st, follow), st.st_dev, st.st_ino, st.st_size, stat_mod.S_IMODE(st.st_mode), mtime)


class _OsFile:
    def __init__(self, path: str, fd: int) -> None:
        self.path, self.fd = path, fd

    def read(self, size: int) -> bytes:
        try:
            return _call(self.path, lambda: os.read(self.fd, size))
        except FsError as e:
            if e.code == "EAGAIN":  # empty non-blocking FIFO: no data
                return b""
            raise

    def close(self) -> None:
        _call(self.path, lambda: os.close(self.fd), "close")


class OsFs:
    """`Fs` implementation over the real filesystem."""

    _listings: _Listings | None = None

    def for_operation(self) -> OsFs:
        """One for the calls of a single operation, which remembers what it has listed for the spelling of paths
        (macOS). Without it `realpath` of many paths would list their parents again for each."""
        one = copy.copy(self)
        one._listings = {}
        return one

    def lstat(self, path: str) -> Stat:
        return _to_stat(_call(path, lambda: os.lstat(path), "lstat"), path, False)

    def stat(self, path: str) -> Stat:
        return _to_stat(_call(path, lambda: os.stat(path), "stat"), path, True)

    def readlink(self, path: str) -> str:
        target = _call(path, lambda: os.readlink(path), "readlink")
        if sys.platform != "win32":
            return target
        # a junction stores the target as `\\?\C:\x`, which no one wrote and no path comparison expects
        if target.startswith(_EXTENDED_UNC):
            return "\\\\" + target[len(_EXTENDED_UNC):]
        return target[len(_EXTENDED_PREFIX):] if target.startswith(_EXTENDED_PREFIX) else target

    def readdir(self, path: str) -> list[str]:
        return sorted(_call(path, lambda: os.listdir(path), "readdir"))

    def realpath(self, path: str) -> str:
        """Links and junctions followed; on macOS and Windows every part is spelled as it is stored."""
        try:
            real = os.path.realpath(path, strict=True)
        except RuntimeError as exc:  # a loop, or more links than can be followed
            raise FsError("ELOOP", path) from exc
        except OSError as exc:
            raise FsError(_code(exc), path) from exc
        except ValueError as exc:
            raise FsError("EINVAL", path) from exc
        if sys.platform != "darwin":
            return real
        return _stored_case(real, {} if self._listings is None else self._listings)

    def open_read(self, path: str, *, nofollow: bool = False) -> ReadHandle:
        if self._reads_its_own_way():  # a subclass from 0.4: what it does to reading holds for these too
            return io.BytesIO(self.read_file(path, nofollow=nofollow))
        return self._open(path, nofollow=nofollow)

    def _reads_its_own_way(self) -> bool:
        return getattr(self.read_file, "__func__", None) is not OsFs.read_file

    def _open(self, path: str, *, nofollow: bool) -> _OsFile:
        flags = os.O_RDONLY | _BINARY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
        if nofollow:
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            elif stat_mod.S_ISLNK(_call(path, lambda: os.lstat(path)).st_mode):
                raise FsError("ELOOP", path)
        return _OsFile(path, _call(path, lambda: os.open(path, flags), "open"))

    def read_file(self, path: str, cap: int | None = None, *, nofollow: bool = False) -> bytes:
        # not `open_read` of a subclass that overrides this method and calls it: that one would call back here
        handle = (self._open if self._reads_its_own_way() else self.open_read)(path, nofollow=nofollow)
        try:
            chunks: list[bytes] = []
            left = cap
            while left is None or left > 0:
                chunk = handle.read(65536 if left is None else min(65536, left))
                if not chunk:
                    break
                chunks.append(chunk)
                if left is not None:
                    left -= len(chunk)
            return b"".join(chunks)
        finally:
            handle.close()

    def mkdir(self, path: str, mode: int) -> None:
        _call(path, lambda: os.mkdir(path, mode), "mkdir")
        _call(path, lambda: os.chmod(path, mode))

    def write_new(self, path: str, data: bytes, mode: int) -> None:
        fd = _call(path, lambda: os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _BINARY | getattr(os, "O_CLOEXEC", 0), mode))
        try:
            view = memoryview(data)
            while view:
                n = _call(path, lambda: os.write(fd, view))
                view = view[n:]
            if hasattr(os, "fchmod"):
                _call(path, lambda: os.fchmod(fd, mode), "chmod")
            _call(path, lambda: os.fsync(fd), "fsync")
        finally:
            _call(path, lambda: os.close(fd), "close")

    def rename(self, src: str, dst: str) -> None:
        _call(src, lambda: os.replace(src, dst), "rename")  # replace semantics on every OS (os.rename fails on Windows)

    def symlink(self, target: str, path: str, kind: str) -> None:
        if kind == "dir" and sys.platform == "win32":
            import _winapi

            _call(path, lambda: _winapi.CreateJunction(target, path))
            return
        _call(path, lambda: os.symlink(target, path, target_is_directory=(kind == "dir")))

    def rmdir(self, path: str) -> None:
        _call(path, lambda: os.rmdir(path), "rmdir")

    def unlink(self, path: str) -> None:
        _call(path, lambda: os.unlink(path), "unlink")


__all__ = ["OsFs"]
