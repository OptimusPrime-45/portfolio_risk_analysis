"""
Shared helpers for the seed scripts.

Every seeder is IDEMPOTENT: it looks for what it would create and skips if it is
already there. Re-running the full seed must produce identical data rather than
duplicates - that is what makes the demo repeatable instead of lucky.
"""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.user import User


SYSTEM_ADMIN_EMAIL = "admin@example.com"
SYSTEM_ADMIN_PASSWORD = "AdminPassword123!"


async def get_or_create_admin(db: AsyncSession) -> User:
    """
    The actor recorded as `created_by` on every seeded governance row.

    Config, model portfolios and assumption sets all require an owning user;
    seeding under the system admin keeps the audit trail honest about where the
    baseline came from.
    """
    result = await db.execute(select(User).where(User.email == SYSTEM_ADMIN_EMAIL))
    admin = result.scalar_one_or_none()
    if admin:
        return admin

    admin = User(
        email=SYSTEM_ADMIN_EMAIL,
        password_hash=hash_password(SYSTEM_ADMIN_PASSWORD),
        full_name="System Administrator",
        role="admin",
        is_active=True,
    )
    db.add(admin)
    await db.flush()
    return admin


async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


def log(message: str) -> None:
    print(f"  {message}")
