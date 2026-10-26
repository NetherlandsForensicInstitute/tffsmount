"""Ciphertext stealing is the one primitive with no library implementation to
lean on, so it is checked against a reference built only from CBC and ECB, and
against CS3's defining property.
"""

import io
import errno
import json
import os
import struct
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, Optional, Tuple

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from kaitaistruct import KaitaiStream

from tffsmount.crypto import (
    AES_BLOCK_SIZE,
    DecryptionError,
    InodeCrypto,
    InodeKeys,
    KeyStore,
    MissingKey,
    UnsupportedPolicy,
    block_iv,
    cts_cbc_decrypt,
    derive_key,
    encode_nokey_name,
)
from tffsmount.interface import TFFS
from tffsmount.parser import Parser
from tffsmount.stream import Stream

TEST_DATA = Path(__file__).parent / "test_data"
KEY = bytes.fromhex("636869636b656e207465726979616b69")
ZERO_IV = bytes(AES_BLOCK_SIZE)


def cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return encryptor.update(data) + encryptor.finalize()


def ecb_encrypt(key: bytes, block: bytes) -> bytes:
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return encryptor.update(block) + encryptor.finalize()


def xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def reference_cts_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    """Built only from CBC and ECB, independently of the code under test."""
    block = AES_BLOCK_SIZE
    assert len(plaintext) >= block
    if len(plaintext) == block:
        return cbc_encrypt(key, iv, plaintext)
    tail = len(plaintext) % block or block
    full = len(plaintext) - tail
    cbc = cbc_encrypt(key, iv, plaintext[:full])
    previous = cbc[-block:]
    padded = plaintext[full:] + bytes(block - tail)
    stolen_from = ecb_encrypt(key, xor(padded, previous))
    return cbc[:-block] + stolen_from + previous[:tail]


@pytest.mark.parametrize("length", [16, 17, 23, 31, 32, 33, 47, 48, 64, 65, 100, 255])
def test_cts_cbc_decrypt_inverts_reference_encryption(length: int):
    plaintext = bytes(range(256))[:length]
    ciphertext = reference_cts_encrypt(KEY, ZERO_IV, plaintext)
    assert len(ciphertext) == length
    assert cts_cbc_decrypt(KEY, ZERO_IV, ciphertext) == plaintext


@pytest.mark.parametrize("blocks", [2, 3, 4, 8])
def test_cts_is_cbc_with_the_last_two_blocks_swapped(blocks: int):
    """The defining property of CS3, anchored on a real CBC implementation."""
    plaintext = bytes(range(256))[: blocks * AES_BLOCK_SIZE]
    cbc = cbc_encrypt(KEY, ZERO_IV, plaintext)
    swapped = cbc[: -2 * AES_BLOCK_SIZE] + cbc[-AES_BLOCK_SIZE:] + cbc[-2 * AES_BLOCK_SIZE : -AES_BLOCK_SIZE]
    assert cts_cbc_decrypt(KEY, ZERO_IV, swapped) == plaintext


def test_cts_needs_a_full_block():
    with pytest.raises(Exception):
        cts_cbc_decrypt(KEY, ZERO_IV, b"too short")


def test_cts_single_block_is_plain_cbc():
    plaintext = bytes(range(AES_BLOCK_SIZE))
    assert cts_cbc_decrypt(KEY, ZERO_IV, cbc_encrypt(KEY, ZERO_IV, plaintext)) == plaintext


def test_derive_key_is_ecb_over_the_master_key():
    nonce = bytes(range(16))
    master_key = bytes(range(64))
    assert derive_key(nonce, master_key) == ecb_encrypt(nonce, master_key)
    assert len(derive_key(nonce, master_key)) == 64


def test_block_iv_is_little_endian_and_zero_padded():
    assert block_iv(0) == bytes(16)
    assert block_iv(1) == b"\x01" + bytes(15)
    assert block_iv(0x0102030405060708) == bytes.fromhex("08070605040302010000000000000000")


def test_nokey_name_encoding():
    alphabet = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+,")
    # A short name encodes the whole ciphertext: 16 bytes -> ceil(128/6) = 22 chars.
    assert encode_nokey_name(bytes(16)) == "A" * 22
    assert set(encode_nokey_name(bytes(range(32)))) <= alphabet
    # Longer names become a 24-byte digest, so 32 characters plus the underscore.
    long_name = encode_nokey_name(bytes(range(48)))
    assert long_name.startswith("_")
    assert len(long_name) == 33
    assert set(long_name[1:]) <= alphabet
    assert encode_nokey_name(bytes(range(48))) == long_name
    assert encode_nokey_name(bytes(range(1, 49))) != long_name


def context(
    contents: int = 1,
    filenames: int = 4,
    flags: int = 0,
    format_: int = 1,
    nonce: bytes = bytes(range(16)),
    descriptor: bytes = bytes(8),
) -> Parser.FscryptContext:
    """Parsed rather than faked, so what a policy means comes from the .ksy."""
    raw = struct.pack("<BBBB", format_, contents, filenames, flags) + descriptor + nonce
    assert len(raw) == 0x1C
    return Parser.FscryptContext(KaitaiStream(io.BytesIO(raw)))


def test_inode_crypto_splits_the_derived_key_per_mode():
    master_key = bytes(range(64))
    crypto = InodeCrypto(context(), master_key, block_size=4096)
    derived = derive_key(bytes(range(16)), master_key)
    assert crypto.contents_key == derived[:64]  # AES-256-XTS
    assert crypto.filenames_key == derived[:32]  # AES-256-CTS-CBC
    assert crypto.essiv_key is None


def test_inode_crypto_rejects_unsupported_policies():
    master_key = bytes(range(64))
    with pytest.raises(UnsupportedPolicy, match="context format"):
        InodeCrypto(context(format_=2), master_key, 4096)
    with pytest.raises(UnsupportedPolicy, match="policy flags"):
        InodeCrypto(context(flags=0x04), master_key, 4096)
    with pytest.raises(UnsupportedPolicy, match="aes_256_xts.*aes_128_cts"):
        InodeCrypto(context(contents=1, filenames=6), master_key, 4096)
    with pytest.raises(UnsupportedPolicy, match="contents 9"):
        InodeCrypto(context(contents=9, filenames=4), master_key, 4096)


def test_equivalent_contexts_share_one_crypto_object():
    keys = InodeKeys(KeyStore({bytes(8): bytes(range(64))}), 4096)
    first = keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=context()))
    again = keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=context()))
    assert first is again


def test_reused_nonce_does_not_reuse_another_descriptors_key():
    one, two = bytes(8), bytes(range(8))
    keys = InodeKeys(KeyStore({one: bytes(range(64)), two: bytes(range(64, 128))}), 4096)
    first = keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=context(descriptor=one)))
    second = keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=context(descriptor=two)))
    assert first.contents_key != second.contents_key
    assert second.contents_key == derive_key(bytes(range(16)), bytes(range(64, 128)))


def test_reused_nonce_does_not_hide_a_missing_master_key():
    keys = InodeKeys(KeyStore({bytes(8): bytes(range(64))}), 4096)
    keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=context()))
    with pytest.raises(MissingKey):
        keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=context(descriptor=bytes(range(8)))))


@pytest.mark.parametrize("policy", [{"format_": 2}, {"flags": 4}, {"filenames": 6}, {"contents": 5}])
def test_reused_nonce_does_not_bypass_policy_validation(policy: Dict[str, int]):
    keys = InodeKeys(KeyStore({bytes(8): bytes(range(64))}), 4096)
    keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=context()))
    with pytest.raises(UnsupportedPolicy):
        keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=context(**policy)))


@pytest.mark.parametrize("policy", [{"flags": 1}, {"contents": 5, "filenames": 6}])
def test_reused_nonce_keeps_distinct_supported_policies(policy: Dict[str, int]):
    keys = InodeKeys(KeyStore({bytes(8): bytes(range(64))}), 4096)
    first = keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=context()))
    other = context(**policy)
    second = keys.for_inode(SimpleNamespace(is_encrypted=True, crypto_context=other))
    assert second is not first
    assert second.context is other


def test_contents_round_trip_xts():
    master_key = bytes(range(64))
    crypto = InodeCrypto(context(), master_key, block_size=4096)
    plaintext = bytes((i * 7) & 0xFF for i in range(4096 * 3))
    ciphertext = b"".join(
        Cipher(algorithms.AES(crypto.contents_key), modes.XTS(block_iv(5 + i))).encryptor().update(block)
        for i, block in enumerate(
            plaintext[i : i + 4096] for i in range(0, len(plaintext), 4096)
        )
    )
    assert crypto.decrypt_contents(ciphertext, 5) == plaintext
    # Each block is keyed to its own index.
    assert crypto.decrypt_contents(ciphertext, 6) != plaintext


def test_contents_round_trip_cbc_essiv():
    """No available image uses mode pair (5, 6), so this is all that exercises it."""
    master_key = bytes(range(64))
    crypto = InodeCrypto(context(contents=5, filenames=6), master_key, block_size=4096)
    assert crypto.contents_key == derive_key(bytes(range(16)), master_key)[:16]
    assert crypto.essiv_key == sha256(crypto.contents_key).digest()

    plaintext = bytes((i * 11) & 0xFF for i in range(4096 * 2))
    blocks = [plaintext[i : i + 4096] for i in range(0, len(plaintext), 4096)]
    ciphertext = b"".join(
        cbc_encrypt(crypto.contents_key, ecb_encrypt(crypto.essiv_key, block_iv(3 + i)), block)
        for i, block in enumerate(blocks)
    )
    assert crypto.decrypt_contents(ciphertext, 3) == plaintext
    # The ESSIV IV is derived from the block index.
    assert crypto.decrypt_contents(ciphertext, 4) != plaintext


def test_contents_must_be_whole_blocks():
    crypto = InodeCrypto(context(), bytes(range(64)), block_size=4096)
    with pytest.raises(Exception):
        crypto.decrypt_contents(bytes(100), 0)


def test_filename_round_trip_and_padding_is_stripped():
    crypto = InodeCrypto(context(), bytes(range(64)), block_size=4096)
    name = b"a_rather_long_file_name.txt"
    padded = name + bytes(-len(name) % 4)  # FS_POLICY_FLAGS_PAD_4
    stored = reference_cts_encrypt(crypto.filenames_key, ZERO_IV, padded)
    assert crypto.decrypt_filename(stored) == name


def test_keystore_from_json(tmp_path: Path):
    descriptor, key = "a1b2c3d4e5f60708", "00112233445566778899aabbccddeeff" * 4
    path = tmp_path / "keys.json"
    path.write_text(json.dumps({descriptor: key}))
    store = KeyStore.from_json(path)
    assert len(store) == 1
    assert bytes.fromhex(descriptor) in store
    assert store.get(bytes.fromhex(descriptor)) == bytes.fromhex(key)
    assert store.get(bytes(8)) is None


@pytest.mark.parametrize(
    "content",
    [
        '["not", "an", "object"]',
        '{"tooshort": "00112233445566778899aabbccddeeff"}',
        '{"a1b2c3d4e5f60708": "0011"}',  # key length not a multiple of 16
        '{"a1b2c3d4e5f60708": 1234}',  # not a string
        '{"nothex!!!!!!!!!": "00112233445566778899aabbccddeeff"}',
    ],
)
def test_keystore_rejects_malformed_input(tmp_path: Path, content: str):
    path = tmp_path / "keys.json"
    path.write_text(content)
    with pytest.raises(ValueError):
        KeyStore.from_json(path)


ENCRYPTED_FILE = "this_file_is_large"
# Non-repeating: ECB derivation turns repeating 16-byte blocks into an XTS key
# with identical halves, which the cipher rejects.
MASTER_KEY = bytes(range(0x40, 0x80))
DESCRIPTOR = bytes.fromhex("0123456789abcdef")
NONCE = bytes.fromhex("fedcba98765432100123456789abcdef")
#: The patched image, and the plaintext of the file encrypted inside it.
EncryptedImage = Tuple[Path, bytes]


def absolute_offset(tffs: TFFS, dir_entry: Parser.Direntry, offset: int) -> int:
    cluster_size = tffs.boot.cluster_size
    cluster = tffs.chains(dir_entry.first_cluster).cluster_at(offset // cluster_size)
    return tffs.boot.data_start + cluster.number * cluster_size + offset % cluster_size


@pytest.fixture
def encrypted_image(tmp_path: Path) -> EncryptedImage:
    """No encrypted test image ships, so one file of the plain one is encrypted
    in place, as the driver would."""
    source = (TEST_DATA / "test_image.bin").read_bytes()
    image = tmp_path / "encrypted.bin"
    image.write_bytes(source)

    with Stream(image) as stream:
        tffs = TFFS(stream)
        root = tffs.root
        target, dirent_offset, num_slots = None, None, None
        for offset, entry_set in tffs._entry_sets(root):
            if entry_set.entry.name_raw == ENCRYPTED_FILE.encode():
                target = entry_set.entry
                dirent_offset = absolute_offset(tffs, root, offset)
                num_slots = entry_set.num_slots
        assert target is not None, f"{ENCRYPTED_FILE} not found in the test image"
        plaintext = tffs.read_file(target)
        block_size = tffs.boot.block_size
        data_offsets = [absolute_offset(tffs, target, o) for o in range(0, target.size, block_size)]

    raw = bytearray(image.read_bytes())

    contents_key = derive_key(NONCE, MASTER_KEY)[:64]
    for index, where in enumerate(data_offsets):
        block = plaintext[index * block_size : (index + 1) * block_size]
        encryptor = Cipher(algorithms.AES(contents_key), modes.XTS(block_iv(index))).encryptor()
        raw[where : where + block_size] = encryptor.update(block) + encryptor.finalize()

    context = struct.pack("<BBBB", 1, 1, 4, 0) + DESCRIPTOR + NONCE
    assert len(context) == 0x1C
    last_slot = dirent_offset + (num_slots - 1) * 0x20
    raw[last_slot : last_slot + 0x1C] = context
    flags = struct.unpack_from("<H", raw, dirent_offset)[0] | 0x1800
    struct.pack_into("<H", raw, dirent_offset, flags)

    # The entry checksum covers everything up to the last four bytes of the slot.
    from tffsmount.interface import CRC

    struct.pack_into("<I", raw, last_slot + 0x1C, CRC(bytes(raw[dirent_offset : last_slot + 0x1C])))

    image.write_bytes(bytes(raw))
    return image, plaintext


def test_encrypted_file_is_decrypted_with_the_right_key(encrypted_image: EncryptedImage):
    image, plaintext = encrypted_image
    keys = KeyStore({DESCRIPTOR: MASTER_KEY})
    with Stream(image) as stream:
        tffs = TFFS(stream, keys)
        entry = tffs.get_dir_entry_from_path(Path("/") / ENCRYPTED_FILE)
        assert entry.is_encrypted
        crypto_context: Optional[Parser.FscryptContext] = entry.crypto_context
        assert crypto_context is not None
        assert crypto_context.master_key_descriptor == DESCRIPTOR
        assert tffs.read_file(entry) == plaintext


@pytest.mark.parametrize("offset,size", [(0, 10), (1, 4095), (4095, 2), (4096, 4096), (65000, 1000), (65535, 1)])
def test_encrypted_ranged_reads_match_a_full_read(encrypted_image: EncryptedImage, offset: int, size: int):
    image, plaintext = encrypted_image
    with Stream(image) as stream:
        tffs = TFFS(stream, KeyStore({DESCRIPTOR: MASTER_KEY}))
        entry = tffs.get_dir_entry_from_path(Path("/") / ENCRYPTED_FILE)
        assert tffs.read_file(entry, offset, size) == plaintext[offset : offset + size]


def test_encrypted_file_without_a_key_is_refused(encrypted_image: EncryptedImage):
    image, _ = encrypted_image
    with Stream(image) as stream:
        tffs = TFFS(stream)
        entry = tffs.get_dir_entry_from_path(Path("/") / ENCRYPTED_FILE)
        with pytest.raises(MissingKey):
            tffs.read_file(entry)


def test_fuse_handle_decrypts_ranged_reads(encrypted_image: EncryptedImage):
    from tffsmount.mount import FuseTFFS

    image, plaintext = encrypted_image
    path = "/" + ENCRYPTED_FILE
    with Stream(image) as stream:
        mounted = FuseTFFS(stream, KeyStore({DESCRIPTOR: MASTER_KEY}))
        fh = mounted.open(path, os.O_RDONLY)
        try:
            for offset, size in [(4095, 17), (0, 1000), (65530, 100), (1, 4096)]:
                assert mounted.read(path, size, offset, fh) == plaintext[offset:offset + size]
        finally:
            mounted.release(path, fh)


def test_fuse_missing_key_fails_at_open_without_creating_a_handle(encrypted_image: EncryptedImage):
    from fuse import FuseOSError
    from tffsmount.mount import FuseTFFS

    image, _ = encrypted_image
    with Stream(image) as stream:
        mounted = FuseTFFS(stream)
        with pytest.raises(FuseOSError) as error:
            mounted.open("/" + ENCRYPTED_FILE, os.O_RDONLY)
        assert error.value.errno == errno.ENOKEY
        assert not mounted._handles


@pytest.mark.parametrize("empty", [False, True])
def test_missing_key_is_refused_on_open_even_for_an_empty_file(encrypted_image: EncryptedImage, empty: bool):
    image, _ = encrypted_image
    with Stream(image) as stream:
        tffs = TFFS(stream)
        entry = tffs.get_dir_entry_from_path(Path("/") / ENCRYPTED_FILE)
        if empty:
            entry.size = 0
        with pytest.raises(MissingKey):
            tffs.open_file(entry)


def test_wrong_key_does_not_yield_the_plaintext(encrypted_image: EncryptedImage):
    image, plaintext = encrypted_image
    with Stream(image) as stream:
        tffs = TFFS(stream, KeyStore({DESCRIPTOR: bytes(range(0x80, 0xC0))}))
        entry = tffs.get_dir_entry_from_path(Path("/") / ENCRYPTED_FILE)
        assert tffs.read_file(entry) != plaintext


def test_degenerate_key_is_reported_clearly(encrypted_image: EncryptedImage):
    """An all-zero or otherwise repeating key derives to an illegal XTS key."""
    image, _ = encrypted_image
    with Stream(image) as stream:
        tffs = TFFS(stream, KeyStore({DESCRIPTOR: bytes(64)}))
        entry = tffs.get_dir_entry_from_path(Path("/") / ENCRYPTED_FILE)
        with pytest.raises(DecryptionError, match="halves are identical"):
            tffs.read_file(entry)


def test_unencrypted_entries_are_unaffected(encrypted_image: EncryptedImage):
    image, _ = encrypted_image
    with Stream(image) as stream, Stream(TEST_DATA / "test_image.bin") as original:
        patched, pristine = TFFS(stream), TFFS(original)
        assert [name for name, _ in patched.read_dir(patched.root)] == [
            name for name, _ in pristine.read_dir(pristine.root)
        ]
        for name in ("this_file_is_small", "this_file_is_a_copy", "this_file_is_renamed"):
            path = Path("/") / name
            assert patched.read_file(patched.get_dir_entry_from_path(path)) == pristine.read_file(
                pristine.get_dir_entry_from_path(path)
            )
