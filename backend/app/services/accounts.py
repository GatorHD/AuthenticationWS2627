"""Account logic on top of the user repository."""
from app.passwords import hash_password
from app.repositories.users import UserRepository


def ensure_admin(users: UserRepository, email: str, password: str) -> bool:
    """Create the admin account if it does not exist yet. Returns True if it was created.

    Safe to call from several backend instances at once: the insert ignores a taken email.
    """
    if users.get_by_email(email) is not None:
        return False
    return users.create(email, hash_password(password), is_admin=True, verified=True) is not None
