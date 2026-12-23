import hashlib, hmac, secrets
def hash_pw(p):
    s = secrets.token_hex(16)
    return s + "$" + hashlib.pbkdf2_hmac("sha256", p.encode(), s.encode(), 200_000).hex()
def check_pw(p, stored):
    s, h = stored.split("$")
    return hmac.compare_digest(h, hashlib.pbkdf2_hmac("sha256", p.encode(), s.encode(), 200_000).hex())
