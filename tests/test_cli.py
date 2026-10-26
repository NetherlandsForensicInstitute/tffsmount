"""Bad paths are usage errors: exit status 2 with a message, before anything mounts."""

from pathlib import Path
from typing import List

import pytest

from tffsmount.__main__ import parse_args

TEST_IMAGE = Path(__file__).parent / "test_data" / "test_image.bin"


@pytest.mark.parametrize(
    "argv, message",
    [
        (["/absent/image.bin", "."], "image file /absent/image.bin not found"),
        ([str(TEST_IMAGE), "/absent/mountpoint"], "mount point /absent/mountpoint not found"),
        ([str(TEST_IMAGE), ".", "--keys", "/absent/keys.json"], "key file /absent/keys.json not found"),
    ],
)
def test_a_missing_path_is_a_usage_error(argv: List[str], message: str, capsys: pytest.CaptureFixture):
    with pytest.raises(SystemExit) as exit_:
        parse_args(argv)
    assert exit_.value.code == 2
    assert message in capsys.readouterr().err


def test_offsets_are_accepted_in_any_base(tmp_path: Path):
    args = parse_args([str(TEST_IMAGE), str(tmp_path), "-o", "0x1000"])
    assert args.offset == 4096 and args.keys is None
