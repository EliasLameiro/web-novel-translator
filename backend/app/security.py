"""Cifrado de API keys y cookies. La clave se genera en el directorio de datos."""

import os

from cryptography.fernet import Fernet

from app.config import settings


def _load_key() -> bytes:
    path = settings.data_dir / "secret.key"
    if path.exists():
        return path.read_bytes()
    key = Fernet.generate_key()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(key)
    return key


_fernet = Fernet(_load_key())


def encrypt(value: str) -> str:
    return _fernet.encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet.decrypt(value.encode()).decode()
