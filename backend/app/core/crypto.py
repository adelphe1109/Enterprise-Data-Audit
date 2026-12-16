from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class CryptoError(Exception):
    """Clé Fernet absente, invalide, ou ciphertext corrompu."""


def _get_fernet() -> Fernet:
    key = get_settings().fernet_key
    if not key:
        raise CryptoError(
            "FERNET_KEY vide. Génère-en une et place-la dans .env : "
            "python -c \"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\""
        )
    try:
        return Fernet(key)
    except Exception as e:
        raise CryptoError(f"FERNET_KEY invalide : {e}") from e


def encrypt_secret(plaintext: str) -> str:
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    try:
        return _get_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as e:
        raise CryptoError("Chiffrement corrompu ou clé changée.") from e


def mask_secret(plaintext: str | None) -> str:
    """Masque pour logs/réponses. Ne remplace pas le chiffrement."""
    if not plaintext:
        return "***"
    return "***"