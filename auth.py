"""Admin authentication for PulseStream.

Very small on purpose: ONE admin account, passwords stored as salted PBKDF2
hashes (Python standard library only). This is suitable for a local academic
prototype, not for production use.
"""

import hashlib
import hmac
import secrets

import config
import database


# ----------------------------------------------------------------------------
# Password hashing
# ----------------------------------------------------------------------------
def hash_password(password):
    """Return 'pbkdf2_sha256$iterations$salt$hash' for the given password."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), config.PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${config.PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password, stored_hash):
    """Check a password against a stored hash (constant-time comparison)."""
    try:
        algorithm, iterations, salt, expected = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, AttributeError):
        return False


# ----------------------------------------------------------------------------
# Account operations
# ----------------------------------------------------------------------------
def ensure_admin_exists():
    """Create the default admin on first run only."""
    if database.get_admin() is None:
        database.save_admin(
            config.DEFAULT_ADMIN_USERNAME, hash_password(config.DEFAULT_ADMIN_PASSWORD)
        )


def verify_login(username, password):
    """True only if both username and password are correct."""
    admin = database.get_admin()
    if admin is None:
        return False
    username_ok = hmac.compare_digest(username.strip().encode(), admin["username"].encode())
    password_ok = verify_password(password, admin["password_hash"])  # always run the hash
    return username_ok and password_ok


def change_password(username, current_password, new_password, confirm_password):
    """Validate and change the admin password. Returns (success, message)."""
    admin = database.get_admin()
    if admin is None or admin["username"] != username:
        return False, "Admin account not found."
    if not current_password or not new_password or not confirm_password:
        return False, "Please fill in all password fields."
    if not verify_password(current_password, admin["password_hash"]):
        return False, "Current password is incorrect."
    if new_password != confirm_password:
        return False, "New password and confirmation do not match."
    if len(new_password) < config.MIN_PASSWORD_LENGTH:
        return False, f"New password must be at least {config.MIN_PASSWORD_LENGTH} characters long."
    if new_password == current_password:
        return False, "New password must be different from the current password."

    database.save_admin(admin["username"], hash_password(new_password))
    return True, "Password changed successfully. Please log in again."
