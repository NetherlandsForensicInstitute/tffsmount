import io
import logging
from functools import cached_property, lru_cache
from pathlib import PurePath
from typing import Dict, Iterator, Optional, Tuple

import crcengine
from kaitaistruct import KaitaiStream

from tffsmount.clusters import ClusterChain, ClusterChainIO
from tffsmount.crypto import DecryptionError, InodeKeys, KeyStore, encode_nokey_name
from tffsmount.inode import InodeIO
from tffsmount.parser import Parser

LOGGER = logging.getLogger(__name__)
# CRC-32C's polynomial, but with a zero seed and no final XOR, so crcengine's
# named "crc32-c" gives different values.
CRC = crcengine.create_from_params(
    crcengine.CrcParams(polynomial=0x1EDC6F41, width=32, seed=0, reflect_in=True, reflect_out=True, xor_out=0)
)


def name_hash(name: bytes) -> int:
    """FNV-1a over the on-disk name bytes with a non-standard seed, folded to 16 bits."""
    val = 0x8E113957
    for d in name:
        val = (val ^ d) * 0x1000193
        val = val & 0xFFFFFFFF
    return (val >> 0x10) ^ (val & 0xFFFF)


class TFFS:
    def __init__(self, stream: KaitaiStream, keys: Optional[KeyStore] = None):
        self.stream = stream
        self.parser = Parser(self.stream)
        self.boot: Parser.Bootsector = self.parser.boot
        if not self.boot.has_valid_geometry:
            raise ValueError("Invalid volume geometry: reserved sectors and CAM must fit within the usable volume")
        if not self.boot.volume_flags.is_supported:
            raise ValueError(f"Unsupported volume flags 0x{self.boot.volume_flags.val:x}")
        if self.boot.has_boot_sector_crc and CRC(self.boot.checksummed_bytes) != self.boot.crc:
            # The driver falls back to the backup boot sector; staying on the
            # primary keeps a damaged volume inspectable.
            LOGGER.warning(
                "Boot sector checksum is invalid; "
                f"a backup boot sector is at sector {self.boot.backup_boot_sector_number}"
            )
        # Validate image data even under python -O.
        if not self.boot.root.flags.in_use:
            raise ValueError("Invalid root dir/volume label: its entry set is not in use")
        if not self.boot.root.is_readable:
            raise ValueError("Invalid root dir/volume label: its entry set is not readable")
        self.root: Parser.Direntry = self.boot.root.entry
        if not self.root.is_root:
            raise ValueError(
                f"Invalid root dir/volume label: inode {self.root.inode_number} is not the root inode"
            )
        # Wrapped per volume rather than decorated: an `lru_cache` on a method
        # keys on `self` and would keep the volume's parsed data alive for the
        # life of the process. Chains are cached because every read reopens its
        # inode, and following a chain from its head each time is quadratic.
        self.chains = lru_cache(maxsize=4096)(ClusterChain)
        self.get_dir_entry_from_path = lru_cache(maxsize=4096)(self.get_dir_entry_from_path)
        self.keys = InodeKeys(keys, self.boot.block_size)

    def _entry_sets(self, dir_entry: Parser.Direntry) -> Iterator[Tuple[int, Parser.DirentrySet]]:
        """`offset` is directory-relative, as a hard link records it.

        Parsing cluster by cluster is sound because no set straddles a record and
        a cluster is a whole number of records. A bad set raises rather than
        resynchronising, which the driver only does when mounted to tolerate bad
        checksums: a quietly short listing must not happen in a forensic reader.
        """
        assert dir_entry.is_dir, "Directory entry is not a directory"
        if not dir_entry.has_allocation:
            return
        entry_set: Parser.DirentrySet
        for index, cluster in enumerate(self.chains(dir_entry.first_cluster)):
            for entry_set in cluster.as_direntry_sets.entries:
                if entry_set.num_slots == 0:
                    return
                offset = index * cluster.size + entry_set.offset_in_cluster
                if not entry_set.fits_in_record:
                    raise ValueError(
                        f"Directory entry at offset {offset} claims "
                        f"{entry_set.num_slots} slots, which crosses a "
                        f"{entry_set.record_size}-byte record boundary"
                    )
                if not entry_set.has_room_for_name:
                    raise ValueError(
                        f"Directory entry at offset {offset} claims "
                        f"{entry_set.num_slots} slots, too few for a name of "
                        f"{entry_set.entry_len_name_raw} bytes"
                    )
                if not entry_set.flags.in_use:
                    continue
                # Without checksums enabled on the volume the driver zeroes these bytes.
                if entry_set.flags.has_checksum and self.boot.checksums_enabled:
                    if entry_set.crc != CRC(entry_set.raw):
                        raise ValueError(f"Invalid entry set crc at offset {offset}")
                # The driver only uses name_hash to speed up lookups and never
                # validates it. Real entries in $TFFS_Indirect_Inodes have no name.
                entry = entry_set.entry
                if entry.len_name_raw and entry.name_hash != name_hash(entry.name_raw):
                    LOGGER.warning(f"Name hash mismatch for {entry.name_raw!r} at offset {offset}")
                yield offset, entry_set

    def read_dir(self, dir_entry: Parser.Direntry) -> Iterator[Tuple[str, Parser.Direntry]]:
        """Names are decrypted here because they take the directory's key. Without
        it they get fscrypt's "nokey" form, so the directory still lists.
        """
        try:
            inode_crypto = self.keys.for_inode(dir_entry)
        except DecryptionError as exc:
            LOGGER.warning(f"Showing nokey names in inode {dir_entry.inode_number}: {exc}")
            inode_crypto = None

        for _, entry_set in self._entry_sets(dir_entry):
            entry = entry_set.entry
            # The root's entry for itself, which the driver skips too; a recursive
            # walk would not terminate.
            if entry.is_root:
                continue
            stored = entry.name_raw
            if inode_crypto is not None:
                stored = inode_crypto.decrypt_filename(stored)
            elif dir_entry.is_encrypted:
                yield encode_nokey_name(stored), entry
                continue
            yield stored.decode("utf-8", errors="surrogateescape"), entry

    @cached_property
    def indirect_entries(self) -> Dict[int, Parser.Direntry]:
        """Real entries of hard-linked inodes by indirect_offset; a link elsewhere
        is a stub holding only its name. The driver creates the store on demand,
        so its absence just means there are no hard links.
        """
        store = self._lookup_in(self.root, self.parser.indirect_inodes_dir_name)
        if store is None:
            LOGGER.debug(f"No {self.parser.indirect_inodes_dir_name} directory; volume has no hard links")
            return {}
        return {offset: s.entry for offset, s in self._entry_sets(store)}

    def _resolve_indirect(self, entry: Parser.Direntry) -> Parser.Direntry:
        if not entry.is_indirect:
            return entry
        real = self.indirect_entries.get(entry.indirect_offset)
        if real is None:
            LOGGER.warning(
                f"Entry {entry.name_raw!r} points at offset {entry.indirect_offset}, "
                f"which is not in {self.parser.indirect_inodes_dir_name}"
            )
            return entry
        return real

    def _lookup_in(self, dir_entry: Parser.Direntry, name: str) -> Optional[Parser.Direntry]:
        return next((entry for found, entry in self.read_dir(dir_entry) if found == name), None)

    def size(self, dir_entry: Parser.Direntry) -> int:
        """As stat() reports it. A directory's `size` field is always zero, so its
        chain is measured instead.
        """
        if dir_entry.is_dir:
            return self.allocated_size(dir_entry)
        if not dir_entry.has_valid_symlink_size:
            raise ValueError(f"inode {dir_entry.inode_number}: symlink size is too small for its checksum prefix")
        return dir_entry.stat_size

    def allocated_size(self, dir_entry: Parser.Direntry) -> int:
        """A directory's cluster_count is not maintained, so its chain is measured."""
        if not dir_entry.has_allocation:
            return 0
        if dir_entry.is_dir:
            return self.chains(dir_entry.first_cluster).byte_count
        return dir_entry.allocated_size

    def open_file(self, dir_entry: Parser.Direntry) -> InodeIO:
        """Keys are resolved first so that even an empty encrypted file is refused
        at open without its key.
        """
        if not dir_entry.type.is_regular:
            raise ValueError("open_file requires a regular file")
        crypto = self.keys.for_inode(dir_entry)
        contents = (
            ClusterChainIO(self.chains(dir_entry.first_cluster))
            if dir_entry.has_allocation
            else io.BytesIO()
        )
        return InodeIO(contents, dir_entry.size, crypto, dir_entry.inode_number)

    def read_file(self, dir_entry: Parser.Direntry, offset: int = 0, size: Optional[int] = None) -> bytes:
        with self.open_file(dir_entry) as contents:
            contents.seek(offset)
            if size is None:
                return contents.read()
            # Clamped so an oversized request does not allocate an oversized buffer.
            return contents.read(min(size, max(0, dir_entry.size - offset)))

    def read_link(self, dir_entry: Parser.Direntry) -> bytes:
        """fscrypt encrypts a symlink target as a filename, not as contents, so it
        is parsed off the chain rather than read through `open_file`. The crc
        prefix is checked before decrypting, as the driver does.
        """
        assert dir_entry.type.is_symlink, "Directory entry is not a symlink"
        if not dir_entry.has_valid_symlink_size:
            raise ValueError(f"inode {dir_entry.inode_number}: symlink size is too small for its checksum prefix")
        target = b""
        if dir_entry.has_allocation:
            chain = ClusterChainIO(self.chains(dir_entry.first_cluster))
            if chain.length < dir_entry.size:
                raise ValueError(
                    f"inode {dir_entry.inode_number}: a target of {dir_entry.size} bytes runs past "
                    f"the {chain.length} bytes its cluster chain holds"
                )
            stored = Parser.SymlinkTarget(
                dir_entry.size,
                dir_entry.extended_flags.has_crc_prefix,
                KaitaiStream(chain),
                _root=self.parser,
            )
            if stored.has_crc_prefix and self.boot.checksums_enabled and stored.crc != CRC(stored.target):
                LOGGER.warning(f"Invalid symlink target checksum for inode {dir_entry.inode_number}")
            target = stored.target
        if not dir_entry.is_encrypted:
            return target
        return self.keys.for_inode(dir_entry).decrypt_filename(target)

    def get_dir_entry_from_path(self, path: PurePath) -> Optional[Parser.Direntry]:
        if not path.name:
            return self.root
        parent_entry = self.get_dir_entry_from_path(path.parent)
        if parent_entry is None or not parent_entry.is_dir:
            return None
        entry = self._lookup_in(parent_entry, path.name)
        return None if entry is None else self._resolve_indirect(entry)
