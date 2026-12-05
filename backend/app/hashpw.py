"""Print a DASH_PASSWORD_HASH value: python -m app.hashpw"""
import getpass

from .auth import hash_password

if __name__ == "__main__":
    pw = getpass.getpass("Dashboard password: ")
    if pw != getpass.getpass("Again: "):
        raise SystemExit("passwords differ")
    print(hash_password(pw))
