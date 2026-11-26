"""At-rest encryption for the optional subscriber signing credentials."""

import json
import os
import stat
import uuid

from pac_webhook_worker import read_owner_secret


class CredentialUnavailable(PermissionError):
    """A subscriber signing credential could not be used safely."""


def require_private_database(path):
    """The host owns the database directory and controls its path."""
    try:
        _check_database_files(path)
        return
    except OSError as error:
        if isinstance(error, CredentialUnavailable):
            raise
    raise CredentialUnavailable("Subscriber credential storage unavailable")


def _check_database_files(path):
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            info = os.lstat(path + suffix)
        except FileNotFoundError:
            if suffix:
                continue
            raise
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600):
            raise CredentialUnavailable("Subscriber credential storage unavailable")


def _cipher(key_file):
    # Keep the crypto dependency out of the standalone keyway and PAC runtime.
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not hasattr(os, "O_NOFOLLOW"):
        raise CredentialUnavailable("Subscriber credential storage unavailable")
    return AESGCM(read_owner_secret(key_file, exact_length=32))


def _binding(tenant, subscriber, key_id):
    return json.dumps(["PAC subscriber signing v1", tenant, subscriber, key_id]).encode("ascii")


def seal(key_file, tenant, subscriber, key_id, secret):
    try:
        nonce = os.urandom(12)
        return b"\x01" + nonce + _cipher(key_file).encrypt(
            nonce, secret, _binding(tenant, subscriber, key_id)
        )
    except Exception:
        pass
    raise CredentialUnavailable("Subscriber credential storage unavailable")


def unseal(key_file, tenant, subscriber, key_id, envelope):
    # Version byte, 96-bit nonce, 32-byte secret, 128-bit authentication tag.
    try:
        if (str(uuid.UUID(key_id)) == key_id and isinstance(envelope, bytes)
                and len(envelope) == 61 and envelope[0] == 1):
            return _cipher(key_file).decrypt(
                envelope[1:13], envelope[13:], _binding(tenant, subscriber, key_id)
            )
    except Exception:
        pass
    raise CredentialUnavailable("Subscriber credential unavailable")
