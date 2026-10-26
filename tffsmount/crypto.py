"""What the on-disk mode values mean -- key sizes, and which pairs fscrypt
accepts -- lives in the .ksy, on fscrypt_context.
"""

import json
import logging
from hashlib import sha256
from pathlib import Path
from typing import Dict, Optional, Tuple, Union

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from tffsmount.parser import Parser

LOGGER = logging.getLogger(__name__)

AES_BLOCK_SIZE = 16
IV_SIZE = 16
DESCRIPTOR_SIZE = 8
MAX_KEY_SIZE = 64

NOKEY_ALPHABET = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+,"
NOKEY_DIGEST_THRESHOLD = 32


class DecryptionError(Exception):
    pass


class UnsupportedPolicy(DecryptionError):
    pass


class MissingKey(DecryptionError):
    def __init__(self, descriptor: bytes):
        self.descriptor = descriptor
        super().__init__(f"no master key for descriptor {descriptor.hex()}")


class KeyStore:
    def __init__(self, keys: Optional[Dict[bytes, bytes]] = None):
        self.keys = dict(keys or {})

    @classmethod
    def from_json(cls, path: Path) -> "KeyStore":
        with open(path, "rb") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raise ValueError(f"{path}: expected a JSON object mapping key descriptors to master keys")

        keys = {}
        for descriptor_hex, key_hex in raw.items():
            descriptor = cls._parse_hex(path, "key descriptor", descriptor_hex)
            key = cls._parse_hex(path, f"master key for {descriptor_hex}", key_hex)
            if len(descriptor) != DESCRIPTOR_SIZE:
                raise ValueError(
                    f"{path}: key descriptor {descriptor_hex!r} is {len(descriptor)} bytes, "
                    f"expected {DESCRIPTOR_SIZE}"
                )
            # The same bounds fscrypt places on a key added to the keyring.
            if not 0 < len(key) <= MAX_KEY_SIZE or len(key) % AES_BLOCK_SIZE:
                raise ValueError(
                    f"{path}: master key for {descriptor_hex} is {len(key)} bytes, expected a "
                    f"non-zero multiple of {AES_BLOCK_SIZE} up to {MAX_KEY_SIZE}"
                )
            keys[descriptor] = key
        LOGGER.info(f"Loaded {len(keys)} master key(s) from {path}")
        return cls(keys)

    @staticmethod
    def _parse_hex(path: Path, what: str, value: object) -> bytes:
        if not isinstance(value, str):
            raise ValueError(f"{path}: {what} must be a hex string, got {type(value).__name__}")
        try:
            return bytes.fromhex(value.strip())
        except ValueError as exc:
            raise ValueError(f"{path}: {what} is not valid hex: {exc}") from None

    def __len__(self) -> int:
        return len(self.keys)

    def __contains__(self, descriptor: bytes) -> bool:
        return descriptor in self.keys

    def get(self, descriptor: bytes) -> Optional[bytes]:
        return self.keys.get(descriptor)


def _aes_decrypt(key: bytes, mode: Union[modes.CBC, modes.ECB, modes.XTS], data: bytes) -> bytes:
    decryptor = Cipher(algorithms.AES(key), mode).decryptor()
    return decryptor.update(data) + decryptor.finalize()


def _aes_encrypt(key: bytes, mode: Union[modes.CBC, modes.ECB, modes.XTS], data: bytes) -> bytes:
    encryptor = Cipher(algorithms.AES(key), mode).encryptor()
    return encryptor.update(data) + encryptor.finalize()


def derive_key(nonce: bytes, master_key: bytes) -> bytes:
    """The nonce is the AES key and the master key the plaintext; easy to get backwards."""
    return _aes_encrypt(nonce, modes.ECB(), master_key)


def block_iv(logical_block_number: int) -> bytes:
    return logical_block_number.to_bytes(8, "little") + bytes(IV_SIZE - 8)


def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def cts_cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    """As the kernel's cts(cbc(aes)): RFC 3962's CS3, where the last two blocks
    arrive swapped.
    """
    length = len(ciphertext)
    if length < AES_BLOCK_SIZE:
        raise DecryptionError(f"CTS needs at least one full block, got {length} bytes")
    if length == AES_BLOCK_SIZE:
        return _aes_decrypt(key, modes.CBC(iv), ciphertext)

    tail_size = length % AES_BLOCK_SIZE or AES_BLOCK_SIZE
    split = length - AES_BLOCK_SIZE - tail_size
    head = ciphertext[:split]
    last_block = ciphertext[split : split + AES_BLOCK_SIZE]
    penultimate_prefix = ciphertext[split + AES_BLOCK_SIZE :]

    plain_head = _aes_decrypt(key, modes.CBC(iv), head) if head else b""
    previous = head[-AES_BLOCK_SIZE:] if head else iv

    # last_block decrypts to the zero-padded tail XORed with the penultimate
    # ciphertext block, so the bytes stolen from that block are in its tail.
    unmasked = _aes_decrypt(key, modes.ECB(), last_block)
    penultimate = penultimate_prefix + unmasked[tail_size:]
    plain_tail = _xor(unmasked[:tail_size], penultimate_prefix)
    plain_penultimate = _xor(_aes_decrypt(key, modes.ECB(), penultimate), previous)
    return plain_head + plain_penultimate + plain_tail


def encode_nokey_name(ciphertext: bytes, hash_: int = 0, minor_hash: int = 0) -> str:
    """fscrypt's "nokey" form, so names match what the driver would show. TFFS
    passes zero for both hashes.
    """
    if len(ciphertext) <= NOKEY_DIGEST_THRESHOLD:
        return _digest_encode(ciphertext)
    offset = (len(ciphertext) - (AES_BLOCK_SIZE + 1)) & ~(AES_BLOCK_SIZE - 1)
    digested = (
        hash_.to_bytes(4, "little")
        + minor_hash.to_bytes(4, "little")
        + ciphertext[offset : offset + AES_BLOCK_SIZE]
    )
    return "_" + _digest_encode(digested)


def _digest_encode(data: bytes) -> str:
    """fscrypt's little-endian base64 variant."""
    out = bytearray()
    accumulator = bits = 0
    for byte in data:
        accumulator |= byte << bits
        bits += 8
        while bits >= 6:
            out.append(NOKEY_ALPHABET[accumulator & 0x3F])
            accumulator >>= 6
            bits -= 6
    if bits:
        out.append(NOKEY_ALPHABET[accumulator & 0x3F])
    return out.decode("ascii")


def _mode_name(mode: Union[Parser.EncryptionMode, int]) -> str:
    # A mode fscrypt defines no name for stays a bare number.
    return getattr(mode, "name", str(mode))


class InodeCrypto:
    """Whether a policy is acceptable is the context's verdict; the checks here
    only name what was wrong.
    """

    def __init__(self, context: Parser.FscryptContext, master_key: bytes, block_size: int):
        if not context.is_supported_format:
            raise UnsupportedPolicy(f"unsupported encryption context format {context.format}")
        if not context.has_supported_flags:
            raise UnsupportedPolicy(f"unsupported encryption policy flags 0x{context.flags:02x}")
        if not context.is_supported_mode_pair:
            contents = _mode_name(context.contents_encryption_mode)
            filenames = _mode_name(context.filenames_encryption_mode)
            raise UnsupportedPolicy(
                f"unsupported encryption modes (contents {contents}, filenames {filenames})"
            )

        self.context = context
        self.block_size = block_size
        derived = derive_key(context.nonce, master_key)
        needed = max(context.contents_key_size, context.filenames_key_size)
        if len(derived) < needed:
            raise UnsupportedPolicy(
                f"master key yields {len(derived)} bytes but this policy's modes need {needed}"
            )
        self.contents_key = derived[: context.contents_key_size]
        self.filenames_key = derived[: context.filenames_key_size]
        self.essiv_key = sha256(self.contents_key).digest() if context.contents_is_cbc else None

        # AES-XTS forbids equal key halves, which ECB derivation produces from any
        # master key of repeating 16-byte blocks: catch such a placeholder key
        # here, with a clearer message than the cipher's.
        if context.contents_is_xts and self.contents_key[:32] == self.contents_key[32:]:
            raise DecryptionError(
                f"master key {context.master_key_descriptor.hex()} derives to an XTS key whose "
                "halves are identical, which AES-XTS does not allow; the key is almost certainly "
                "wrong (any key made of repeating 16-byte blocks derives to this)"
            )

    def __repr__(self) -> str:
        return (
            f"InodeCrypto(contents={_mode_name(self.context.contents_encryption_mode)}, "
            f"filenames={_mode_name(self.context.filenames_encryption_mode)}, "
            f"descriptor={self.context.master_key_descriptor.hex()})"
        )

    def decrypt_contents(self, data: bytes, first_block_number: int) -> bytes:
        """Whole data units only, since each is encrypted under its own IV."""
        if len(data) % self.block_size:
            raise DecryptionError(
                f"contents must be decrypted in whole {self.block_size}-byte blocks, "
                f"got {len(data)}"
            )
        out = bytearray()
        for index in range(len(data) // self.block_size):
            block = data[index * self.block_size : (index + 1) * self.block_size]
            iv = block_iv(first_block_number + index)
            out += _aes_decrypt(self.contents_key, self._contents_mode(iv), block)
        return bytes(out)

    def _contents_mode(self, iv: bytes) -> Union[modes.XTS, modes.CBC]:
        if self.context.contents_is_xts:
            return modes.XTS(iv)
        return modes.CBC(_aes_encrypt(self.essiv_key, modes.ECB(), iv))

    def decrypt_filename(self, stored: bytes) -> bytes:
        plaintext = cts_cbc_decrypt(self.filenames_key, bytes(IV_SIZE), stored)
        # As in the driver, the name ends at the first NUL.
        return plaintext.partition(b"\x00")[0]


class InodeKeys:
    def __init__(self, store: Optional[KeyStore], block_size: int):
        self.store = store if store is not None else KeyStore()
        self.block_size = block_size
        self._derived: Dict[Tuple[object, ...], InodeCrypto] = {}

    def for_inode(self, dir_entry: Parser.Direntry) -> Optional[InodeCrypto]:
        if not dir_entry.is_encrypted:
            return None
        context: Optional[Parser.FscryptContext] = dir_entry.crypto_context
        if context is None:
            raise UnsupportedPolicy(
                f"inode {dir_entry.inode_number} is encrypted but carries no inline context, so "
                "the context is in the crypto.context extended attribute, which is not supported"
            )
        context_key = (
            context.format,
            context.contents_encryption_mode,
            context.filenames_encryption_mode,
            context.flags,
            context.master_key_descriptor,
            context.nonce,
        )
        if context_key not in self._derived:
            master_key = self.store.get(context.master_key_descriptor)
            if master_key is None:
                raise MissingKey(context.master_key_descriptor)
            self._derived[context_key] = InodeCrypto(context, master_key, self.block_size)
        return self._derived[context_key]
