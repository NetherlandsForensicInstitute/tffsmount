"""`block_shift` unrolls the driver's loop into four ternaries, so it is checked
against the loop over every geometry a volume can declare; the available images
only reach the first arm.
"""

import io
import struct
from typing import Tuple

import pytest
from kaitaistruct import KaitaiStream

from tffsmount.parser import Parser
from tffsmount.interface import TFFS

PAGE_SHIFT = 12
#: Field offsets in the boot sector, from the .ksy's seq.
SECTOR_SHIFT_AT, CLUSTER_SHIFT_AT, CAM_BITS_AT, RESERVED_PLUS_CAM_AT = 65, 66, 67, 76


def bootsector(sector_shift: int, cluster_shift: int, reserved_plus_cam_sectors: int) -> Parser.Bootsector:
    raw = bytearray(0x200)
    raw[0] = 0xE9
    raw[3:11] = b"TFFS    "
    raw[SECTOR_SHIFT_AT] = sector_shift
    raw[CLUSTER_SHIFT_AT] = cluster_shift
    raw[CAM_BITS_AT] = 32
    struct.pack_into("<I", raw, RESERVED_PLUS_CAM_AT, reserved_plus_cam_sectors)
    return Parser.Bootsector(KaitaiStream(io.BytesIO(bytes(raw))))


def driver_block_shift(boot: Parser.Bootsector) -> int:
    shift = min(boot.bytes_per_sector_shift + boot.sectors_per_cluster_shift, PAGE_SHIFT)
    while boot.data_start & ((1 << shift) - 1):
        shift -= 1
    return shift


@pytest.mark.parametrize("sector_shift", [9, 10, 11, 12])
@pytest.mark.parametrize("cluster_shift", [0, 1, 2, 3, 4, 8])
@pytest.mark.parametrize("reserved_plus_cam_sectors", [1, 2, 3, 4, 5, 6, 7, 8, 2048, 4095])
def test_block_shift_matches_the_drivers_loop(sector_shift: int, cluster_shift: int, reserved_plus_cam_sectors: int):
    boot = bootsector(sector_shift, cluster_shift, reserved_plus_cam_sectors)
    assert boot.block_shift == driver_block_shift(boot)
    assert boot.block_size == 1 << boot.block_shift


def test_block_shift_never_falls_below_the_sector_shift():
    for sector_shift in (9, 10, 11, 12):
        for sectors in (1, 3, 5, 7, 4095):
            boot = bootsector(sector_shift, 8, sectors)
            assert boot.block_shift >= sector_shift
            assert boot.block_shift <= PAGE_SHIFT


def geometry_image(reserved: int, data_start_sector: int, declared_sectors: int, physical_sectors: int) -> bytes:
    raw = bytearray(512 * physical_sectors)
    raw[0] = 0xE9
    raw[3:11] = b"TFFS    "
    raw[SECTOR_SHIFT_AT] = 9
    raw[CAM_BITS_AT] = 32
    struct.pack_into("<IIQ", raw, 72, reserved, data_start_sector, declared_sectors)
    return bytes(raw)


@pytest.mark.parametrize("geometry", [(3, 2, 8, 8), (1, 9, 8, 10), (1, 9, 10, 8)])
def test_invalid_geometry_is_refused_before_reading_the_cam_or_root(geometry: Tuple[int, int, int, int]):
    raw = geometry_image(*geometry)
    boot = Parser(KaitaiStream(io.BytesIO(raw))).boot
    assert not boot.has_valid_geometry
    assert boot.cam is None
    with pytest.raises(ValueError, match="Invalid volume geometry"):
        TFFS(KaitaiStream(io.BytesIO(raw)))


@pytest.mark.parametrize("declared,physical", [(8, 10), (10, 8)])
def test_geometry_uses_the_smaller_of_declared_and_physical_volume(declared: int, physical: int):
    boot = Parser(KaitaiStream(io.BytesIO(geometry_image(1, 2, declared, physical)))).boot
    assert boot.has_valid_geometry
    assert boot.usable_sector_count == 8


def test_data_area_may_be_empty_at_the_end_of_the_usable_volume():
    boot = Parser(KaitaiStream(io.BytesIO(geometry_image(1, 8, 8, 8)))).boot
    assert boot.has_valid_geometry
    assert boot.num_clusters == 0
