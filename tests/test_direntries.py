"""A directory's cluster is parsed on its own, so a directory can be written by
hand into a `BytesIO` instead of patched into a copy of a real image.
"""

import io
import struct

import pytest
from kaitaistruct import KaitaiStream

from tffsmount.parser import Parser

RECORD_SIZE = 0x200
SLOT_SIZE = 0x20
NAME_OFFSET = 0x60 - 3  #: name_raw, measured from the start of the `entry` substream
IN_USE = 0x8000
#: Real sets carry a checksum and so one slot more than their name needs: three
#: 160-byte sets and a 1-slot pad fill a record.
REAL_SLOTS = 5


def header(slots: int, flags: int = IN_USE) -> bytes:
    """`slots` is a claim; it need not be honest."""
    return struct.pack("<HB", flags, slots)


def entry_set(name: bytes, slots: int = REAL_SLOTS, flags: int = IN_USE) -> bytes:
    """A name too long for `slots` is truncated rather than growing the set, so a
    set without room for its name can be written."""
    assert len(name) <= 0xFF
    body = bytearray(slots * SLOT_SIZE - 3)
    body[0] = len(name)
    written = name[: max(0, len(body) - NAME_OFFSET)]
    body[NAME_OFFSET : NAME_OFFSET + len(written)] = written
    return header(slots, flags) + bytes(body)


def padding(slots: int) -> bytes:
    """A not-in-use set, which is how the allocator fills out the tail of a record."""
    return header(slots, flags=0x0000) + bytes(slots * SLOT_SIZE - 3)


TERMINATOR = header(0, flags=0x0000)


def record(**sets: bytes) -> bytes:
    """One 512-byte record with sets placed at given offsets, e.g. ``record(o0=..., o160=...)``."""
    out = bytearray(RECORD_SIZE)
    for key, data in sets.items():
        offset = int(key[1:])
        assert offset + len(data) <= RECORD_SIZE, "a test set would straddle the record"
        out[offset : offset + len(data)] = data
    return bytes(out)


def walk(data: bytes) -> list:
    """Mirrors interface._entry_sets."""
    out = []
    entry: Parser.DirentrySet
    for entry in Parser.DirentrySets(KaitaiStream(io.BytesIO(data))).entries:
        if entry.num_slots == 0:
            break
        if not entry.fits_in_record:
            raise ValueError(f"set at {entry.offset_in_cluster} crosses a record boundary")
        if not entry.has_room_for_name:
            raise ValueError(f"set at {entry.offset_in_cluster} has too few slots for its name")
        if entry.flags.in_use:
            out.append(entry.entry.name_raw.decode())
    return out


def dirent_type(mode: int) -> Parser.DirentType:
    return Parser.DirentType(KaitaiStream(io.BytesIO(struct.pack("<H", mode))))


@pytest.mark.parametrize(
    "mode, kind",
    [(0o040755, "is_dir"), (0o100644, "is_regular"), (0o120777, "is_symlink"),
     (0o020600, "is_chardev"), (0o060600, "is_blockdev"), (0o010644, "is_fifo")],
)
def test_the_mode_word_says_what_kind_of_inode_it_is(mode: int, kind: str):
    t = dirent_type(mode)
    assert getattr(t, kind), f"{mode:#o} is not {kind}"
    assert t.permissions == mode & 0o7777
    assert t.is_device == (kind in ("is_chardev", "is_blockdev"))


def test_a_type_the_enum_does_not_name_answers_false_to_every_kind():
    """An unknown mode must not stop a listing; 0x3000 is not one of POSIX's seven."""
    t = dirent_type(0o030644)
    assert t.file_type == 0x3000
    assert not any((t.is_fifo, t.is_chardev, t.is_dir, t.is_blockdev,
                    t.is_regular, t.is_symlink, t.is_device))


def test_a_socket_is_named_even_though_nothing_asks_for_one():
    assert dirent_type(0o140644).file_type == Parser.PosixFileType.socket


def full_record() -> bytes:
    """A record as the allocator fills it."""
    return record(
        o0=entry_set(b"one"), o160=entry_set(b"two"), o320=entry_set(b"three"), o480=padding(1)
    )


def test_a_record_holds_three_sets_and_a_pad():
    assert walk(full_record() + TERMINATOR) == ["one", "two", "three"]


def test_padding_is_skipped_not_stopped_at():
    assert walk(padding(2) + entry_set(b"after") + TERMINATOR) == ["after"]


def test_a_directory_ends_at_the_terminator():
    """Stale bytes after the marker are not read: the driver's walk ends there too."""
    data = full_record() + TERMINATOR + entry_set(b"deleted-but-still-there")
    assert walk(data) == ["one", "two", "three"]


def test_a_directory_packed_full_without_a_terminator_ends_at_its_last_set():
    """A legal layout, not damage: the driver ends such a directory at i_size."""
    data = full_record() + full_record()
    assert len(data) == 2 * RECORD_SIZE
    assert walk(data) == ["one", "two", "three"] * 2


def test_a_set_crossing_a_record_boundary_is_refused():
    """Not recovered from: everything after it would be read at the wrong offset."""
    damaged = record(o0=entry_set(b"kept"), o160=header(20), o320=entry_set(b"after"))
    with pytest.raises(ValueError, match="crosses a record boundary"):
        walk(damaged + full_record() + TERMINATOR)


def test_an_in_use_set_with_too_few_slots_for_its_name_is_refused():
    """Refused before `entry` is parsed, rather than with an EndOfStreamError from
    inside the name."""
    starved = record(o0=entry_set(b"kept"), o160=entry_set(b"x" * 40, slots=2))
    with pytest.raises(ValueError, match="too few slots for its name"):
        walk(starved + TERMINATOR)


def test_a_set_with_exactly_enough_slots_for_its_name_is_read():
    """The bound is >=, and the allocator's own grant is one slot above it."""
    name = b"x" * 40  # (40 + 0x7f) >> 5 == 5 slots for the header and the name
    assert walk(record(o0=entry_set(name, slots=5)) + TERMINATOR) == [name.decode()]


def test_the_last_set_of_a_record_may_end_exactly_on_the_boundary():
    """fits_in_record is <=, not <: a set ending exactly at the boundary is valid."""
    exact = record(o0=entry_set(b"a" * 0xFF, slots=16))
    assert 16 * SLOT_SIZE == RECORD_SIZE
    assert walk(exact + TERMINATOR) == ["a" * 0xFF]


@pytest.mark.parametrize("slots", [3, 4, 5, 11, 16])
def test_a_set_is_contained_by_its_record_at_every_size_the_allocator_grants(slots: int):
    """Three slots is the smallest an in-use set can be: 0x60 bytes of header and
    no name. Sixteen fills a whole record."""
    name = b"n" * min(0xFF, slots * SLOT_SIZE - 0x60)
    data = record(o0=entry_set(name, slots=slots))
    first: Parser.DirentrySet = Parser.DirentrySets(KaitaiStream(io.BytesIO(data))).entries[0]
    assert first.fits_in_record


@pytest.mark.parametrize("data", [
    header(0, flags=0x8C00),
    entry_set(b"x" * 40, slots=2, flags=0x8C00),
    padding(15) + header(2, flags=0x8C00),
], ids=["terminator", "short-name-area", "record-overrun"])
def test_invalid_sets_have_no_readable_entry_checksum_or_context(data: bytes):
    entry: Parser.DirentrySet = Parser.DirentrySets(KaitaiStream(io.BytesIO(data))).entries[-1]
    assert not entry.is_readable
    assert not hasattr(entry, "entry")
    assert entry.raw is None
    assert entry.crc is None
    assert entry.inline_crypto_context is None


def test_stale_flags_on_a_free_set_do_not_expose_a_context_or_checksum():
    entry = Parser.DirentrySet(KaitaiStream(io.BytesIO(padding(1))))
    entry.flags.val = 0x0C00
    assert entry.inline_crypto_context is None
    assert entry.crc is None
