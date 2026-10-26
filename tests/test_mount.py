import errno
import os
from pathlib import Path
from typing import Iterator, NoReturn

import pytest
from fuse import FuseOSError

from tffsmount.mount import FuseTFFS
from tffsmount.stream import Stream

TEST_IMAGE = Path(__file__).parent / 'test_data' / 'test_image.bin'
FILE = '/this_file_is_large'


@pytest.fixture
def mounted() -> Iterator[FuseTFFS]:
    with Stream(TEST_IMAGE) as stream:
        operations = FuseTFFS(stream)
        try:
            yield operations
        finally:
            operations.destroy('/')


def test_open_handles_read_independently_and_survive_another_release(mounted: FuseTFFS):
    expected = mounted.tffs.read_file(mounted._dir_entry(FILE))
    one = mounted.open(FILE, os.O_RDONLY)
    two = mounted.open(FILE, os.O_RDONLY)
    assert one != two
    assert mounted.read(FILE, 17, 4095, one) == expected[4095:4112]
    assert mounted.read(FILE, 17, 0, two) == expected[:17]
    assert mounted.read(FILE, 17, 1, one) == expected[1:18]
    assert mounted.release(FILE, one) == 0
    assert mounted.read(FILE, 17, 17, two) == expected[17:34]
    assert mounted.read(FILE, 100, len(expected) + 1, two) == b''


def test_read_uses_the_open_stream_without_resolving_the_path_again(mounted: FuseTFFS, monkeypatch: pytest.MonkeyPatch):
    fh = mounted.open(FILE, os.O_RDONLY)
    expected = mounted.read(FILE, 17, 0, fh)

    def unexpected_lookup(path: str) -> NoReturn:
        pytest.fail('read resolved the path again')

    monkeypatch.setattr(mounted, '_dir_entry', unexpected_lookup)
    assert mounted.read(FILE, 17, 0, fh) == expected


@pytest.mark.parametrize('released', [False, True])
def test_unknown_and_released_handles_return_ebadf(mounted: FuseTFFS, released: bool):
    fh = mounted.open(FILE, os.O_RDONLY) if released else 999
    if released:
        mounted.release(FILE, fh)
    for operation in (lambda: mounted.read(FILE, 1, 0, fh), lambda: mounted.release(FILE, fh)):
        with pytest.raises(FuseOSError) as error:
            operation()
        assert error.value.errno == errno.EBADF


@pytest.mark.parametrize('flags', [os.O_WRONLY, os.O_RDWR, os.O_RDONLY | os.O_TRUNC,
                                  os.O_RDONLY | os.O_APPEND, os.O_RDONLY | os.O_CREAT])
def test_write_opens_are_refused(mounted: FuseTFFS, flags: int):
    with pytest.raises(FuseOSError) as error:
        mounted.open(FILE, flags)
    assert error.value.errno == errno.EROFS


@pytest.mark.parametrize('path, expected_errno', [('/', errno.EISDIR),
                                                 ('/absent-test-file', errno.ENOENT)])
def test_open_path_errors(mounted: FuseTFFS, path: str, expected_errno: int):
    with pytest.raises(FuseOSError) as error:
        mounted.open(path, os.O_RDONLY)
    assert error.value.errno == expected_errno


def test_release_and_destroy_close_owned_streams(mounted: FuseTFFS):
    one = mounted.open(FILE, os.O_RDONLY)
    two = mounted.open(FILE, os.O_RDONLY)
    first, second = mounted._handles[one], mounted._handles[two]
    mounted.release(FILE, one)
    assert first.closed and not second.closed
    mounted.destroy('/')
    assert second.closed and not mounted._handles
