import errno
import logging
import os
from itertools import count
from pathlib import Path
from typing import Dict, Iterator, Optional

from fuse import FUSE, FuseOSError, Operations
from kaitaistruct import KaitaiStream

from tffsmount.crypto import DecryptionError, KeyStore
from tffsmount.interface import TFFS
from tffsmount.inode import InodeIO
from tffsmount.parser import Parser
from tffsmount.stream import Stream

LOGGER = logging.getLogger(__name__)

#: stat(2) counts st_blocks in 512-byte units, whatever the volume's block size.
STAT_BLOCK_SIZE = 512


class FuseTFFS(Operations):
    def __init__(self, stream: KaitaiStream, keys: Optional[KeyStore] = None):
        self.tffs = TFFS(stream, keys)
        self._handles: Dict[int, InodeIO] = {}
        self._handle_numbers = count(1)

    def _dir_entry(self, path: str) -> Parser.Direntry:
        dir_entry = self.tffs.get_dir_entry_from_path(Path(path))
        if dir_entry is None:
            raise FuseOSError(errno.ENOENT)
        return dir_entry

    def getattr(self, path: str, fh: Optional[int] = None) -> Dict[str, int]:
        LOGGER.debug(f"getattr({path})")
        dir_entry = self._dir_entry(path)
        result = dict(
            st_size=self.tffs.size(dir_entry),
            st_nlink=dir_entry.nlink,
            st_mode=dir_entry.type.mode,
            st_ctime=dir_entry.ctime_s,
            st_mtime=dir_entry.mtime_s,
            st_atime=dir_entry.atime_s,
            st_uid=dir_entry.uid,
            st_gid=dir_entry.gid,
            st_blksize=self.tffs.boot.cluster_size,
            st_blocks=self.tffs.allocated_size(dir_entry) // STAT_BLOCK_SIZE,
        )
        if dir_entry.type.is_device:
            result["st_rdev"] = os.makedev(dir_entry.rdev_major, dir_entry.rdev_minor)
        return result

    def readdir(self, path: str, fh: int) -> Iterator[str]:
        LOGGER.debug(f"readdir({path})")
        # Not stored on disk; the driver synthesises them too.
        yield "."
        yield ".."
        for name, entry in self.tffs.read_dir(self._dir_entry(path)):
            if entry.hidden_from_listing:
                continue
            if name:
                yield name

    def open(self, path: str, flags: int) -> int:
        LOGGER.debug(f"open({path}, {flags})")
        if (flags & os.O_ACCMODE) != os.O_RDONLY or flags & (os.O_TRUNC | os.O_APPEND | os.O_CREAT):
            raise FuseOSError(errno.EROFS)
        entry = self._dir_entry(path)
        if entry.is_dir:
            raise FuseOSError(errno.EISDIR)
        if not entry.type.is_regular:
            raise FuseOSError(errno.EINVAL)
        try:
            contents = self.tffs.open_file(entry)
        except DecryptionError as exc:
            LOGGER.error(f"open({path}): {exc}")
            raise FuseOSError(errno.ENOKEY) from None
        fh = next(self._handle_numbers)
        self._handles[fh] = contents
        return fh

    def read(self, path: str, size: int, offset: int, fh: int) -> bytes:
        LOGGER.debug(f"read({path}, {size}, {offset}, {fh})")
        try:
            contents = self._handles[fh]
        except KeyError:
            raise FuseOSError(errno.EBADF) from None
        # Seeking per request is safe because the mount is single-threaded.
        contents.seek(offset)
        return contents.read(min(size, max(0, contents.length - offset)))

    def release(self, path: str, fh: int) -> int:
        LOGGER.debug(f"release({path}, {fh})")
        try:
            contents = self._handles.pop(fh)
        except KeyError:
            raise FuseOSError(errno.EBADF) from None
        contents.close()
        return 0

    def destroy(self, path: str) -> None:
        for contents in self._handles.values():
            contents.close()
        self._handles.clear()

    def readlink(self, path: str) -> str:
        LOGGER.debug(f"readlink({path})")
        return self.tffs.read_link(self._dir_entry(path)).decode("utf-8", errors="surrogateescape")


def mount(image: Path, mount_point: Path, offset: int, keys: Optional[KeyStore] = None) -> None:
    with Stream(image, offset) as stream:
        tffs = FuseTFFS(stream, keys)
        # direct_io keeps a failed read's errno rather than the page cache's EIO,
        # and avoids caching cluster contents a second time.
        FUSE(tffs, str(mount_point), nothreads=True, foreground=True, direct_io=True)
