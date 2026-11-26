"""Run python -m app.admin to generate a password hash; no account is created remotely."""
import getpass
from argon2 import PasswordHasher

if __name__ == "__main__":
    password = getpass.getpass("New admin password (at least 14 characters): ")
    if len(password) < 14:
        raise SystemExit("Use at least 14 characters.")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords do not match.")
    print(PasswordHasher().hash(password))
