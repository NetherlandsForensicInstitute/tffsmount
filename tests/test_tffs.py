import io
import struct
import tarfile
from pathlib import Path
from stat import S_ISDIR, S_ISLNK, S_ISREG, S_ISFIFO, S_ISCHR, S_ISBLK
from typing import Callable

import pytest
from kaitaistruct import KaitaiStream

from tffsmount.interface import TFFS
from tffsmount.parser import Parser
from tffsmount.stream import Stream

TEST_DATA = Path(__file__).parent / "test_data"


def test_image():
    compare_parsing_of_image_with_tar(TEST_DATA / "test_image.bin", TEST_DATA / "test_image.tar.gz")


def test_open_files_have_independent_positions_and_lifetimes():
    with Stream(TEST_DATA / "test_image.bin") as stream:
        tffs = TFFS(stream)
        entry = tffs.get_dir_entry_from_path(Path("/this_file_is_large"))
        expected = tffs.read_file(entry)
        with tffs.open_file(entry) as one, tffs.open_file(entry) as two:
            one.seek(4095)
            assert one.read(17) == expected[4095:4112]
            assert two.read(17) == expected[:17]
            one.close()
            assert two.read(17) == expected[17:34]
        with tffs.open_file(entry) as again:
            assert again.read(17) == expected[:17]


def test_open_file_refuses_other_inode_types_and_symlinks_still_resolve():
    with Stream(TEST_DATA / "test_image.bin") as stream, tarfile.open(TEST_DATA / "test_image.tar.gz") as archive:
        tffs = TFFS(stream)
        for member in archive:
            if member.isreg():
                continue
            entry = tffs.get_dir_entry_from_path(Path(member.name))
            with pytest.raises(ValueError, match="regular file"):
                tffs.open_file(entry)
            if member.issym():
                assert tffs.read_link(entry) == member.linkname.encode()


def compare_parsing_of_image_with_tar(image_path: Path, tar_path: Path) -> None:
    with Stream(image_path) as stream, tarfile.open(tar_path) as tffs_tar:
        tffs_image = TFFS(stream)
        for member in tffs_tar.getmembers():
            dir_entry = tffs_image.get_dir_entry_from_path(Path(member.name))

            assert_inode_contents_equal(member, tffs_image, dir_entry)
            if member.isreg():
                assert tffs_tar.extractfile(member).read() == tffs_image.read_file(dir_entry)


def assert_inode_contents_equal(tar_inode: tarfile.TarInfo, tffs: TFFS, dir_entry: Parser.Direntry) -> None:
    assert tar_inode.uid == dir_entry.uid
    assert tar_inode.gid == dir_entry.gid
    assert tar_inode.mtime == dir_entry.mtime_s
    mode = dir_entry.type.mode
    assert tar_inode.isdir() == S_ISDIR(mode)
    assert tar_inode.issym() == S_ISLNK(mode)
    assert tar_inode.isreg() == S_ISREG(mode)
    assert tar_inode.isfifo() == S_ISFIFO(mode)
    assert tar_inode.isblk() == S_ISBLK(mode)
    assert tar_inode.ischr() == S_ISCHR(mode)
    # tar stores the file type outside its mode field:
    # https://www.gnu.org/software/tar/manual/html_node/Standard.html
    assert tar_inode.mode & 0o7777 == mode & 0o7777


def patched_image(patch: Callable[[bytearray, int], None]) -> KaitaiStream:
    """`patch` gets the image bytes and the offset of the root's entry set."""
    raw = bytearray((TEST_DATA / "test_image.bin").read_bytes())
    patch(raw, Parser(KaitaiStream(io.BytesIO(bytes(raw)))).boot.root_dirent_offset)
    return KaitaiStream(io.BytesIO(bytes(raw)))


def test_a_volume_whose_root_entry_set_is_not_in_use_is_refused():
    """A raise and not an assert, which `python -O` would remove."""

    def clear_in_use(raw: bytearray, offset: int) -> None:
        struct.pack_into("<H", raw, offset, struct.unpack_from("<H", raw, offset)[0] & ~0x8000)

    with pytest.raises(ValueError, match="not in use"):
        TFFS(patched_image(clear_in_use))


def test_a_root_entry_carrying_another_inode_number_is_refused():
    def renumber(raw: bytearray, offset: int) -> None:
        # inode_number lies 8 bytes into the set: 3 of header, then len_name_raw,
        # name_hash and type.
        struct.pack_into("<Q", raw, offset + 8, 99)

    with pytest.raises(ValueError, match="inode 99 is not the root inode"):
        TFFS(patched_image(renumber))


@pytest.mark.parametrize("slots", [0, 2, 255])
def test_an_invalid_root_entry_set_is_refused_by_name(slots: int):
    def change_slots(raw: bytearray, offset: int) -> None:
        raw[offset + 2] = slots

    with pytest.raises(ValueError, match="entry set is not readable"):
        TFFS(patched_image(change_slots))


@pytest.mark.parametrize("method", ["size", "read_link"])
@pytest.mark.parametrize("stored_size", range(4))
def test_invalid_symlink_size_is_refused_before_reading_its_chain(method: str, stored_size: int):
    with Stream(TEST_DATA / "test_image.bin") as stream:
        tffs = TFFS(stream)
        entry = tffs.get_dir_entry_from_path(Path("/this_file_is_small"))
        entry.type.mode = 0o120777
        entry.extended_flags.val |= 8
        entry.size = stored_size
        assert not entry.has_valid_symlink_size
        assert entry.stat_size is None
        with pytest.raises(ValueError, match="symlink size is too small"):
            getattr(tffs, method)(entry)


def test_the_allocation_map_has_an_entry_for_every_cluster():
    """Not through ksc's eager `_fetch_instances()`, which would parse every
    cluster as a directory and follow what it finds there for ever."""
    with Stream(TEST_DATA / "test_image.bin") as stream:
        parser = Parser(stream)
        assert len(parser.boot.cam.entries) == parser.boot.num_clusters
