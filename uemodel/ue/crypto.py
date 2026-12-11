import base64
import binascii

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

BLOCK = 16
KEY_BYTES = 32


class KeyError_(ValueError):
    pass


def parse_key(text):
    cleaned = (text or "").strip()
    if cleaned.lower().startswith("0x"):
        cleaned = cleaned[2:]
    try:
        raw = bytes.fromhex(cleaned)
        if len(raw) == KEY_BYTES:
            return raw
    except ValueError:
        pass
    try:
        raw = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError):
        raise KeyError_("chave AES invalida: use 64 caracteres hexadecimais ou base64 de 32 bytes")
    if len(raw) != KEY_BYTES:
        raise KeyError_("chave AES invalida: precisa ter 32 bytes")
    return raw


def normalize_guid(text):
    cleaned = (text or "").strip().replace("-", "").lower()
    if not cleaned:
        return "0" * 32
    if len(cleaned) != 32 or any(char not in "0123456789abcdef" for char in cleaned):
        raise KeyError_("GUID invalido: use 32 caracteres hexadecimais")
    return cleaned


def align(size):
    return (size + BLOCK - 1) // BLOCK * BLOCK


def decrypt(key, data):
    usable = len(data) // BLOCK * BLOCK
    if usable == 0:
        return bytes(data)
    cipher = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    return cipher.update(bytes(data[:usable])) + cipher.finalize() + bytes(data[usable:])
