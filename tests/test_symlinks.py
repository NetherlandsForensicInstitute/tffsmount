"""Both arms are covered here because every symlink on the available images
carries the checksum prefix.
"""

import io
import struct

import pytest
from kaitaistruct import EndOfStreamError, KaitaiStream, ValidationExprError

from tffsmount.parser import Parser

TARGET = b"../usr/bin/busybox"
CRC = 0x12345678


def parse(stored: bytes, size: int, has_crc_prefix: bool) -> Parser.SymlinkTarget:
    return Parser.SymlinkTarget(size, has_crc_prefix, KaitaiStream(io.BytesIO(stored)))


def test_without_a_prefix_the_target_is_the_whole_of_what_the_inode_stores():
    assert parse(TARGET, len(TARGET), False).target == TARGET


def test_the_prefix_is_not_part_of_the_target_but_is_part_of_size():
    """`size` counts the prefix, which is why stat() reports four bytes fewer."""
    stored = parse(struct.pack("<I", CRC) + TARGET, len(TARGET) + 4, True)
    assert stored.crc == CRC
    assert stored.target == TARGET


def test_the_rest_of_the_cluster_is_not_part_of_the_target():
    """A chain is read to the end of its last cluster; `size` is the only bound."""
    assert parse(TARGET + b"\xff" * 4000, len(TARGET), False).target == TARGET


def test_a_target_running_past_what_its_chain_holds_fails_loudly():
    with pytest.raises(EndOfStreamError):
        parse(TARGET, len(TARGET) + 10, False)


@pytest.mark.parametrize("size", range(4))
def test_a_stored_size_smaller_than_the_prefix_is_refused_before_reading(size: int):
    with pytest.raises(ValidationExprError):
        parse(b"", size, True)


def test_a_prefix_can_be_followed_by_an_empty_target():
    stored = parse(struct.pack("<I", CRC), 4, True)
    assert stored.crc == CRC and stored.target == b""
