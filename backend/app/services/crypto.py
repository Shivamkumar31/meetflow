import base64
import hashlib
import json

from cryptography.fernet import Fernet

from ..config import settings


def _fernet() -> Fernet:
    key = settings.encryption_key or base64.urlsafe_b64encode(hashlib.sha256(settings.jwt_secret.encode()).digest()).decode()
    return Fernet(key.encode())


def encrypt_json(data: dict) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def decrypt_json(token: str) -> dict:
    return json.loads(_fernet().decrypt(token.encode()).decode())
