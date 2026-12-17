"""Session handling for the demo shop."""
import hashlib
import secrets


def verify_password(stored_hash: str, password: str) -> bool:
    return hashlib.sha256(password.encode()).hexdigest() == stored_hash


def issue_session_token() -> str:
    return secrets.token_urlsafe(24)
