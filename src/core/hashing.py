import hashlib
import string

ALPHABET = string.digits + string.ascii_letters


def encode_base62(n, length=7):
    out = []
    for _ in range(length):
        n, r = divmod(n, 62)
        out.append(ALPHABET[r])
    return "".join(reversed(out))


def generate_id(longUrl, salt=0, length=7):
    digest = hashlib.sha256(f"{longUrl}{salt}".encode()).digest()
    n = int.from_bytes(digest, "big") % (62**length)
    return encode_base62(n, length)
