import io
from typing import TYPE_CHECKING, Optional, Union

from tffsmount.clusters import ReadOnlyFile
from tffsmount.crypto import InodeCrypto

if TYPE_CHECKING:
    from _typeshed import WriteableBuffer


class InodeIO(ReadOnlyFile):
    """A layer over the chain rather than part of it, because only the inode
    knows where its contents end and its data unit size. Takes ownership of
    `contents`.
    """

    def __init__(
        self,
        contents: Union[io.RawIOBase, io.BufferedIOBase],
        size: int,
        crypto: Optional[InodeCrypto],
        inode_number: int,
    ):
        self._contents = contents
        self._size = size
        self._crypto = crypto
        self._inode_number = inode_number
        self._pos = 0

    @property
    def length(self) -> int:
        return self._size

    def close(self) -> None:
        if not self.closed:
            try:
                self._contents.close()
            finally:
                super().close()

    def readall(self) -> bytes:
        self._check_open()
        # Overridden because RawIOBase would step through `readinto` in 8 KiB
        # pieces, and each piece of an encrypted file is a separate decryption.
        return self.read(max(0, self.length - self._pos))

    def readinto(self, buffer: "WriteableBuffer") -> int:
        self._check_open()
        view = memoryview(buffer)
        want = min(len(view), self.length - self._pos)
        if want <= 0:
            return 0
        if self._crypto is None:
            view[:want] = self._read_exact(self._pos, want)
        else:
            # Whole data units, from the one holding the first byte wanted to the
            # one holding the last, since each is encrypted under its own index.
            unit = self._crypto.block_size
            first, inside = divmod(self._pos, unit)
            last = (self._pos + want - 1) // unit
            ciphertext = self._read_exact(first * unit, (last - first + 1) * unit)
            plaintext = self._crypto.decrypt_contents(ciphertext, first)
            view[:want] = plaintext[inside : inside + want]
        self._pos += want
        return want

    def _read_exact(self, offset: int, length: int) -> bytes:
        self._contents.seek(offset)
        data = self._contents.read(length)
        if len(data) < length:
            raise ValueError(
                f"inode {self._inode_number}: read of {length} bytes at {offset} runs past "
                f"the {len(data)} bytes its cluster chain holds there"
            )
        return data
