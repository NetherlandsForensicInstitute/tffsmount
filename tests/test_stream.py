import io
from array import array
from pathlib import Path
from typing import Optional

import pytest
from kaitaistruct import KaitaiStream

from tffsmount.interface import TFFS
from tffsmount.stream import OffsetStream, Stream

TEST_IMAGE = Path(__file__).parent / "test_data" / "test_image.bin"


def test_view_starts_at_offset_and_preserves_source_position_on_construction():
    source = io.BytesIO(b"prefix:data")
    source.seek(2)
    view = OffsetStream(source, 7)
    assert source.tell() == 2
    assert view.tell() == 0
    assert view.read() == b"data"
    assert view.tell() == 4
    assert view.read(1) == b""


def test_relative_seek_modes_and_readinto():
    view = OffsetStream(io.BytesIO(b"prefix:abcdef"), 7)
    assert view.seek(1) == 1
    assert view.seek(2, io.SEEK_CUR) == 3
    buffer = bytearray(2)
    assert view.readinto(buffer) == 2
    assert buffer == b"de"
    assert view.seek(-2, io.SEEK_END) == 4
    assert view.read(100) == b"ef"
    assert view.seek(100) == 100
    assert view.read() == b""
    assert view.readinto(bytearray(1)) == 0


@pytest.mark.parametrize("size", [-1, None, 100])
def test_read_all_is_bounded_by_the_view(size: Optional[int]):
    view = OffsetStream(io.BytesIO(b"prefix:data"), 7)
    assert view.read(0) == b""
    assert view.tell() == 0
    assert view.read(size) == b"data"
    assert view.read(size) == b""


def test_views_over_one_source_have_independent_positions():
    source = io.BytesIO(b"prefix:abcdef")
    one, two = OffsetStream(source, 7), OffsetStream(source, 9)
    assert one.read(2) == b"ab"
    assert two.read(2) == b"cd"
    assert one.read(2) == b"cd"
    one.close()
    assert two.readall() == b"ef"


def test_readinto_counts_bytes_for_typed_buffers():
    view = OffsetStream(io.BytesIO(b"abcd"))
    buffer = array("I", [0])
    assert view.readinto(buffer) == 4
    assert memoryview(buffer).cast("B").tobytes() == b"abcd"


@pytest.mark.parametrize("offset", [-1, 5])
def test_invalid_view_offsets_are_refused(offset: int):
    source = io.BytesIO(b"data")
    source.seek(2)
    with pytest.raises(ValueError):
        OffsetStream(source, offset)
    assert source.tell() == 2
    assert not source.closed


def test_offset_at_end_creates_an_empty_view():
    view = OffsetStream(io.BytesIO(b"data"), 4)
    assert view.read() == b""
    assert view.seek(0, io.SEEK_END) == 0


@pytest.mark.parametrize("whence", [io.SEEK_SET, io.SEEK_CUR, io.SEEK_END])
def test_negative_seeks_leave_position_unchanged(whence: int):
    view = OffsetStream(io.BytesIO(b"prefix:data"), 7)
    view.seek(2)
    with pytest.raises(ValueError, match="negative seek"):
        view.seek(-5, whence)
    assert view.tell() == 2


def test_invalid_whence_leaves_position_unchanged():
    view = OffsetStream(io.BytesIO(b"data"))
    view.seek(2)
    with pytest.raises(ValueError, match="whence"):
        view.seek(0, 99)
    assert view.tell() == 2


@pytest.mark.parametrize("method,args", [
    ("read", (1,)), ("readinto", (bytearray(1),)), ("tell", ()),
    ("seek", (0,)), ("readable", ()), ("seekable", ()),
])
def test_closed_view_refuses_io_without_closing_source(method: str, args: tuple):
    source = io.BytesIO(b"data")
    view = OffsetStream(source)
    view.close()
    with pytest.raises(ValueError, match="closed"):
        getattr(view, method)(*args)
    assert source.read() == b"data"


def test_view_is_read_only():
    view = OffsetStream(io.BytesIO(b"data"))
    assert view.readable() and view.seekable() and not view.writable()
    with pytest.raises(NotImplementedError):
        view.write(b"x")


def test_kaitai_seeks_and_size_are_relative_to_partition():
    source = io.BytesIO(b"prefix:data")
    with KaitaiStream(OffsetStream(source, 7)) as stream:
        assert stream.size() == 4
        assert stream.pos() == 0
        stream.seek(1)
        assert stream.read_bytes(3) == b"ata"
        assert stream.is_eof()
    assert not source.closed


@pytest.mark.parametrize("offset", [0, 1, 7, 513, 4097])
def test_partition_at_any_offset_matches_original_image(tmp_path: Path, offset: int):
    image = tmp_path / "prefixed.bin"
    image.write_bytes(bytes(offset) + TEST_IMAGE.read_bytes())
    path = Path("/this_file_is_large")
    with Stream(TEST_IMAGE) as original, Stream(image, offset) as prefixed:
        expected, actual = TFFS(original), TFFS(prefixed)
        assert original.size() == prefixed.size()
        assert list(name for name, _ in expected.read_dir(expected.root)) == list(
            name for name, _ in actual.read_dir(actual.root)
        )
        assert actual.read_file(actual.get_dir_entry_from_path(path)) == expected.read_file(
            expected.get_dir_entry_from_path(path)
        )


@pytest.mark.parametrize("fail", [False, True])
def test_image_context_closes_file_on_normal_and_exceptional_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: bool
):
    image = tmp_path / "image.bin"
    image.write_bytes(b"data")
    source = image.open("rb")
    monkeypatch.setattr("builtins.open", lambda *args, **kwargs: source)
    if fail:
        with pytest.raises(RuntimeError):
            with Stream(image):
                raise RuntimeError("test failure")
    else:
        with Stream(image) as stream:
            assert stream.read_bytes(4) == b"data"
    assert source.closed


def test_invalid_offset_closes_file_when_context_entry_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    image = tmp_path / "image.bin"
    image.write_bytes(b"data")
    source = image.open("rb")
    monkeypatch.setattr("builtins.open", lambda *args, **kwargs: source)
    with pytest.raises(ValueError):
        with Stream(image, 5):
            pytest.fail("invalid offset was accepted")
    assert source.closed
