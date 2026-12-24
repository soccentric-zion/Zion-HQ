"""Ed25519 key that signs every ConfigPush.

The private key comes from the environment or a secret file and stays in this
process: never in the database, a log line or an API response. Devices get the
public half once, in PairingResult.
"""

import base64
import binascii
import hashlib
from functools import lru_cache
from pathlib import Path

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from app.config import get_settings


class SigningKeyError(Exception):
    """The key is missing or unusable. The message never contains the key."""


def _parse(text: str) -> Ed25519PrivateKey:
    text = text.strip()
    if text.startswith("-----BEGIN"):
        try:
            key = load_pem_private_key(text.encode(), password=None)
        except (ValueError, TypeError, UnsupportedAlgorithm):
            raise SigningKeyError("the config signing key is not a readable PEM key") from None
        if not isinstance(key, Ed25519PrivateKey):
            raise SigningKeyError("the config signing key is not an Ed25519 key")
        return key
    try:
        return Ed25519PrivateKey.from_private_bytes(base64.b64decode(text, validate=True))
    except (binascii.Error, ValueError):
        raise SigningKeyError(
            "the config signing key must be an Ed25519 PEM key or 32 base64-encoded bytes"
        ) from None


@lru_cache
def _private_key() -> Ed25519PrivateKey:
    settings = get_settings()
    text = settings.config_signing_key.get_secret_value()
    if not text and settings.config_signing_key_file:
        try:
            text = Path(settings.config_signing_key_file).read_text()
        except (OSError, UnicodeDecodeError):
            raise SigningKeyError(
                f"cannot read the config signing key file {settings.config_signing_key_file}"
            ) from None
    if not text.strip():
        raise SigningKeyError(
            "no config signing key: set ZIONHQ_CONFIG_SIGNING_KEY_FILE or "
            "ZIONHQ_CONFIG_SIGNING_KEY"
        )
    return _parse(text)


def sign(payload: bytes) -> bytes:
    return _private_key().sign(payload)


def public_key_bytes() -> bytes:
    """32 raw bytes, as sent in PairingResult.config_signing_public_key."""
    return _private_key().public_key().public_bytes_raw()


def public_key_fingerprint() -> str:
    return hashlib.sha256(public_key_bytes()).hexdigest()
