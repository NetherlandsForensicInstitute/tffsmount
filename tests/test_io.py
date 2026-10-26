"""Both file layers run off a `BytesIO`, so no image is needed. `volume()` writes
the smallest volume whose allocation map links clusters as a case says, so a
damaged chain is as easy to write as a sound one.
"""

import io
import struct
from typing import Callable, Optional

import pytest
from kaitaistruct import KaitaiStream

from tffsmount.clusters import ClusterChain, ClusterChainError, ClusterChainIO, ReadOnlyFile
from tffsmount.inode import InodeIO
from tffsmount.parser import Parser

SECTOR_SIZE = CLUSTER_SIZE = 512
CLUSTER_COUNT = 4
END_OF_CHAIN = 0xFFFFFFFE
#: Field offsets in the boot sector, from the .ksy's seq.
SECTOR_SHIFT_AT, CLUSTER_SHIFT_AT, CAM_BITS_AT = 65, 66, 67
RESERVED_AT, RESERVED_PLUS_CAM_AT, TOTAL_SECTORS_AT, CAM_ENTRIES_AT = 72, 76, 80, 88
#: One sector of boot sector, one of allocation map, then the data area.
CAM_AT, DATA_START = SECTOR_SIZE, 2 * SECTOR_SIZE
#: Each cluster is filled with a letter, so a read says which cluster it came from.
CONTENTS = b"".join(bytes([ord("a") + n]) * CLUSTER_SIZE for n in range(CLUSTER_COUNT))


def volume(*chain: int) -> Parser:
    """A four-cluster volume whose allocation map links `chain` in that order."""
    raw = bytearray(DATA_START) + CONTENTS
    raw[0] = 0xE9
    raw[3:11] = b"TFFS    "
    raw[SECTOR_SHIFT_AT] = SECTOR_SIZE.bit_length() - 1
    raw[CLUSTER_SHIFT_AT] = 0  # one sector to a cluster
    raw[CAM_BITS_AT] = 32
    struct.pack_into("<I", raw, RESERVED_AT, CAM_AT // SECTOR_SIZE)
    struct.pack_into("<I", raw, RESERVED_PLUS_CAM_AT, DATA_START // SECTOR_SIZE)
    struct.pack_into("<Q", raw, TOTAL_SECTORS_AT, len(raw) // SECTOR_SIZE)
    struct.pack_into("<Q", raw, CAM_ENTRIES_AT, CLUSTER_COUNT)
    links = dict(zip(chain, chain[1:]))
    for number in range(CLUSTER_COUNT):
        struct.pack_into("<I", raw, CAM_AT + number * 4, links.get(number, END_OF_CHAIN))
    return Parser(KaitaiStream(io.BytesIO(bytes(raw))))


def cluster(parser: Parser, number: int) -> Parser.Cluster:
    """Clusters are only ever parsed from the four bytes naming them."""
    return Parser.Cluster(KaitaiStream(io.BytesIO(struct.pack("<I", number))), _root=parser)


def chain(*numbers: int) -> ClusterChainIO:
    parser = volume(*numbers)
    return ClusterChainIO(ClusterChain(cluster(parser, numbers[0])))


def letters(*names: str) -> bytes:
    return b"".join(name.encode() * CLUSTER_SIZE for name in names)


def test_a_chain_reads_its_clusters_in_chain_order_not_disk_order():
    assert chain(2, 0, 3).read() == letters("c", "a", "d")


def test_a_number_that_is_not_a_cluster_has_no_bytes_and_no_link():
    """Most of the allocation map is numbers that end a chain rather than name
    one, and asking those for their bytes would seek far outside the volume."""
    terminator = cluster(volume(0, 1), END_OF_CHAIN)
    assert not terminator.is_in_volume
    assert terminator.data is None and terminator.next is None
    assert terminator.is_end_of_chain and not terminator.is_unallocated


def test_a_chain_starting_outside_the_volume_is_refused():
    with pytest.raises(ClusterChainError, match="not one this volume has"):
        ClusterChain(cluster(volume(0, 1), CLUSTER_COUNT))


def test_a_chain_is_followed_only_as_far_as_it_is_asked():
    """What keeps a small read of a large file small."""
    followed = ClusterChain(cluster(volume(0, 1, 2, 3), 0))
    assert len(followed._followed) == 1
    assert followed.cluster_at(2).number == 2 and len(followed._followed) == 3
    assert followed.cluster_count == 4
    assert followed.cluster_at(4) is None


def test_negative_cluster_indices_are_refused_without_following():
    followed = ClusterChain(cluster(volume(0, 1, 0), 0))
    with pytest.raises(ValueError, match="nonnegative"):
        followed.cluster_at(-1)
    assert len(followed._followed) == 1


def test_two_files_over_one_chain_share_the_follow_and_not_the_position():
    """interface keeps one chain per inode, and a file is a position over it."""
    followed = ClusterChain(cluster(volume(0, 1, 2, 3), 0))
    one, two = ClusterChainIO(followed), ClusterChainIO(followed)
    one.seek(2 * CLUSTER_SIZE)
    assert one.read(CLUSTER_SIZE) == letters("c")
    assert two.read(CLUSTER_SIZE) == letters("a")


def test_a_chain_that_loops_back_is_refused():
    """Followed lazily, so the read reaching the second visit refuses it, not the open."""
    with pytest.raises(ClusterChainError, match="loops back to cluster 0"):
        chain(0, 1, 0).read()


def test_a_chain_gives_up_what_it_holds_before_the_damage():
    """On a damaged volume the clusters before a bad link must stay recoverable."""
    fh = chain(0, 1, 0)
    assert fh.read(2 * CLUSTER_SIZE) == letters("a", "b")
    with pytest.raises(ClusterChainError):
        fh.read(CLUSTER_SIZE)


@pytest.mark.parametrize("bad_link", [0, CLUSTER_COUNT, 0xFFFFFFFF])
def test_chain_damage_remains_visible_to_every_reader(bad_link: int):
    followed = ClusterChain(cluster(volume(0, 1, bad_link), 0))
    readers = [ClusterChainIO(followed), ClusterChainIO(followed)]
    for reader in readers * 2:
        reader.seek(2 * CLUSTER_SIZE)
        with pytest.raises(ClusterChainError):
            reader.read(1)
    for _ in range(2):
        with pytest.raises(ClusterChainError):
            _ = followed.cluster_count
    assert followed.cluster_at(0).data == letters("a")
    assert followed.cluster_at(1).data == letters("b")


def test_damage_found_while_counting_is_preserved_for_later_reads():
    followed = ClusterChain(cluster(volume(0, 1, 0), 0))
    with pytest.raises(ClusterChainError):
        _ = followed.cluster_count
    assert [followed.cluster_at(i).number for i in (0, 1)] == [0, 1]
    with pytest.raises(ClusterChainError):
        followed.cluster_at(2)


def test_a_read_spanning_a_cluster_boundary_is_stitched_together():
    fh = chain(3, 1)
    fh.seek(CLUSTER_SIZE - 2)
    assert fh.read(4) == b"dd" + b"bb"


def test_seek_whence_and_tell():
    fh = chain(0, 1)
    assert fh.seek(4) == 4 and fh.tell() == 4
    assert fh.seek(2, io.SEEK_CUR) == 6
    assert fh.seek(-3, io.SEEK_END) == 2 * CLUSTER_SIZE - 3
    assert fh.read() == b"bbb"


def test_a_chain_ends_at_its_allocation():
    fh = chain(0)
    assert len(fh.read()) == CLUSTER_SIZE
    assert fh.read(1) == b"" and fh.read() == b""
    fh.seek(CLUSTER_SIZE + 10)
    assert fh.read(5) == b""


@pytest.mark.parametrize("fh", [chain(0), InodeIO(io.BytesIO(b"x"), 1, None, 7)], ids=["chain", "inode"])
def test_both_layers_are_read_only_and_say_so(fh: ReadOnlyFile):
    assert fh.readable() and fh.seekable() and not fh.writable()
    # Neither defines write, so the attempt reaches RawIOBase and stops there.
    with pytest.raises(NotImplementedError):
        fh.write(b"x")


def test_readinto_fills_a_caller_buffer():
    buffer = bytearray(CLUSTER_SIZE + 4)
    assert chain(1, 2).readinto(buffer) == CLUSTER_SIZE + 4
    assert bytes(buffer) == b"b" * CLUSTER_SIZE + b"c" * 4


class Unit16:
    """Stands in for InodeCrypto. XORing each 16-byte unit with its index catches a
    read widened or trimmed wrongly, or decrypted under the wrong index.
    """

    block_size = 16

    def decrypt_contents(self, data: bytes, first_block_number: int) -> bytes:
        assert len(data) % self.block_size == 0, "a partial data unit reached the cipher"
        out = bytearray()
        for n in range(len(data) // self.block_size):
            unit = data[n * self.block_size : (n + 1) * self.block_size]
            out += bytes(byte ^ (first_block_number + n) for byte in unit)
        return bytes(out)

    def encrypt(self, plaintext: bytes) -> bytes:
        """XOR is its own inverse."""
        return bytes(byte ^ (index // self.block_size) for index, byte in enumerate(plaintext))


PLAINTEXT = bytes(range(64)) * 2  # 128 bytes, 8 data units
CIPHERTEXT = Unit16().encrypt(PLAINTEXT)


def plain(size: Optional[int] = None) -> InodeIO:
    return InodeIO(io.BytesIO(PLAINTEXT), len(PLAINTEXT) if size is None else size, None, 7)


def encrypted(size: Optional[int] = None) -> InodeIO:
    return InodeIO(io.BytesIO(CIPHERTEXT), len(PLAINTEXT) if size is None else size, Unit16(), 7)


def test_an_unencrypted_inode_reads_straight_through():
    assert plain().read() == PLAINTEXT


def test_closing_an_inode_closes_its_owned_contents():
    contents = io.BytesIO(PLAINTEXT)
    fh = InodeIO(contents, len(PLAINTEXT), None, 7)
    fh.close()
    fh.close()
    assert contents.closed


def test_an_encrypted_inode_reads_as_plaintext():
    assert encrypted().read() == PLAINTEXT


def test_an_inode_ends_at_its_size_not_at_its_allocation():
    """The trailing cluster holds whatever it held before; i_size is the bound."""
    assert plain(size=20).read() == PLAINTEXT[:20]
    assert encrypted(size=20).read() == PLAINTEXT[:20]


@pytest.mark.parametrize("offset", [0, 1, 15, 16, 17, 63, 112, 127])
@pytest.mark.parametrize("size", [1, 5, 16, 17, 48, 1000])
def test_every_unaligned_read_matches_the_plaintext(offset: int, size: int):
    fh = encrypted()
    fh.seek(offset)
    assert fh.read(size) == PLAINTEXT[offset : offset + size]


def test_reading_past_the_end_gives_nothing():
    for fh in (plain(), encrypted()):
        fh.seek(len(PLAINTEXT))
        assert fh.read() == b"" and fh.read(10) == b""
        fh.seek(10 ** 6)
        assert fh.read(10) == b""


def test_readall_decrypts_in_one_pass():
    """RawIOBase would otherwise step through in 8 KiB reads, decrypting each."""
    calls = []
    crypto = Unit16()
    decrypt = crypto.decrypt_contents
    crypto.decrypt_contents = lambda data, first: calls.append((len(data), first)) or decrypt(data, first)
    fh = InodeIO(io.BytesIO(CIPHERTEXT), len(PLAINTEXT), crypto, 7)
    assert fh.readall() == PLAINTEXT
    assert calls == [(128, 0)]


def test_an_inode_claiming_more_than_its_chain_holds_says_so():
    fh = plain(size=len(PLAINTEXT) + 64)
    with pytest.raises(ValueError, match="inode 7: read of .* runs past"):
        fh.read()


def test_chunked_reads_agree_with_the_whole_file():
    for chunk in (1, 7, 16, 48, 128):
        fh = encrypted()
        out = b""
        while True:
            data = fh.read(chunk)
            if not data:
                break
            out += data
        assert out == PLAINTEXT, f"chunk size {chunk}"


@pytest.mark.parametrize("factory", [lambda: chain(0), plain, encrypted], ids=["chain", "plain", "encrypted"])
@pytest.mark.parametrize("whence", [io.SEEK_SET, io.SEEK_CUR, io.SEEK_END])
def test_seeks_before_the_start_are_refused_without_moving(factory: Callable[[], ReadOnlyFile], whence: int):
    fh = factory()
    fh.seek(3)
    offset = -(fh.length + 1) if whence == io.SEEK_END else -4
    with pytest.raises(ValueError, match="negative seek"):
        fh.seek(offset, whence)
    assert fh.tell() == 3


@pytest.mark.parametrize("factory", [lambda: chain(0), plain, encrypted], ids=["chain", "plain", "encrypted"])
@pytest.mark.parametrize("method,args", [
    ("read", ()), ("read", (0,)), ("readall", ()),
    ("readinto", (bytearray(1),)), ("seek", (0,)), ("tell", ()),
    ("readable", ()), ("seekable", ()),
])
def test_closed_files_refuse_io(factory: Callable[[], ReadOnlyFile], method: str, args: tuple):
    fh = factory()
    fh.close()
    with pytest.raises(ValueError, match="closed"):
        getattr(fh, method)(*args)
