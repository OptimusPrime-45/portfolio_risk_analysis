from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    create_access_token,
    verify_password,
)
from app.models.user import User


class AuthService:

    @staticmethod
    async def authenticate(
        db: AsyncSession,
        email: str,
        password: str,
    ) -> tuple[User, str] | None:

        result = await db.execute(
            select(User).where(
                User.email == email,
                User.is_active.is_(True),
            )
        )

        user = result.scalar_one_or_none()

        if user is None:
            return None

        if not verify_password(
            password,
            user.password_hash,
        ):
            return None

        token = create_access_token(
            user_id=str(user.id),
            role=user.role,
        )

        return user, token