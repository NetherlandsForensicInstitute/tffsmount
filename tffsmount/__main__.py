import logging
from argparse import ArgumentParser, Namespace
from pathlib import Path
from typing import Optional, Sequence

from tffsmount.crypto import KeyStore
from tffsmount.logger import setup_logging
from tffsmount.mount import mount

LOGGER = logging.getLogger("tffsmount")

KEYS_HELP = """\
Path to a JSON file holding one object that maps each fscrypt key descriptor
(8 bytes) to its master key (up to 64 bytes), both as hex strings, e.g.
{"a1b2c3d4e5f60708": "00112233..."}.
"""


def parse_args(argv: Optional[Sequence[str]] = None) -> Namespace:
    parser = ArgumentParser(prog="tffsmount")
    parser.add_argument("image", type=Path, help="Path to image containing tffs file system")
    parser.add_argument("mount_point", type=Path, help="Path to mount point")
    parser.add_argument("-o", "--offset", type=lambda x: int(x, 0), help="Offset of tffs partition in image", default=0)
    parser.add_argument("-k", "--keys", type=Path, help=KEYS_HELP, default=None)
    args = parser.parse_args(argv)
    if not args.image.exists():
        parser.error(f"image file {args.image} not found")
    if not args.mount_point.exists():
        parser.error(f"mount point {args.mount_point} not found")
    if args.keys and not args.keys.exists():
        parser.error(f"key file {args.keys} not found")
    return args


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = parse_args(argv)
    setup_logging(LOGGER, loglevel=logging.DEBUG)
    keys = KeyStore.from_json(args.keys) if args.keys else KeyStore()
    if not keys:
        LOGGER.info("No master keys supplied; encrypted files will not be readable")
    LOGGER.info(f"Mounting image {args.image} on mount point {args.mount_point}")
    mount(args.image, args.mount_point, args.offset, keys)
    LOGGER.info(f"Unmounting image {args.image} from mount point {args.mount_point}")


if __name__ == "__main__":
    main()
