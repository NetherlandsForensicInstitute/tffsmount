import io
import operator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Iterator, Optional

from kaitaistruct import KaitaiStream

if TYPE_CHECKING:
    from _typeshed import WriteableBuffer


class OffsetStream(io.RawIOBase):
    """Closing the view leaves the source open; the source must stay open, and
    give blocking reads, while the view is used.
    """

    def __init__(self, source: BinaryIO, offset: int = 0):
        super().__init__()
        offset = operator.index(offset)
        if offset < 0:
            raise ValueError("offset must be nonnegative")
        position = source.tell()
        try:
            size = source.seek(0, io.SEEK_END)
        finally:
            source.seek(position)
        if offset > size:
            raise ValueError("offset runs past the source")
        self._source = source
        self._offset = offset
        self._length = size - offset
        self._pos = 0

    def _check_open(self) -> None:
        if self.closed:
            raise ValueError("I/O operation on closed file")

    def readable(self) -> bool:
        self._check_open()
        return True

    def seekable(self) -> bool:
        self._check_open()
        return True

    def tell(self) -> int:
        self._check_open()
        return self._pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        self._check_open()
        offset = operator.index(offset)
        whence = operator.index(whence)
        if whence == io.SEEK_SET:
            position = offset
        elif whence == io.SEEK_CUR:
            position = self._pos + offset
        elif whence == io.SEEK_END:
            position = self._length + offset
        else:
            raise ValueError(f"unsupported whence {whence!r}")
        if position < 0:
            raise ValueError(f"negative seek position {position}")
        self._pos = position
        return position

    def read(self, size: Optional[int] = -1) -> bytes:
        self._check_open()
        size = -1 if size is None else operator.index(size)
        remaining = max(0, self._length - self._pos)
        count = remaining if size < 0 else min(size, remaining)
        if count == 0:
            return b""
        self._source.seek(self._offset + self._pos)
        data = self._source.read(count)
        self._pos += len(data)
        return data

    def readinto(self, buffer: "WriteableBuffer") -> int:
        self._check_open()
        view = memoryview(buffer).cast("B")
        data = self.read(len(view))
        view[:len(data)] = data
        return len(data)


@contextmanager
def Stream(path: Path, offset: int = 0) -> Iterator[KaitaiStream]:
    with open(path, "rb") as source:
        with OffsetStream(source, offset) as view:
            with KaitaiStream(view) as stream:
                yield stream
