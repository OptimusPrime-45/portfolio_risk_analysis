import asyncio

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.models.user import User


async def main():
    async with AsyncSessionLocal() as db:

        result = await db.execute(
            select(User).where(
                User.email == "admin@example.com"
            )
        )

        existing_user = result.scalar_one_or_none()

        if existing_user:
            print("User already exists.")
            return

        user = User(
            email="admin@example.com",
            password_hash=hash_password("AdminPassword123!"),
            full_name="System Administrator",
            role="admin",
            is_active=True,
        )

        db.add(user)

        await db.commit()

        print("Admin user created.")


if __name__ == "__main__":
    asyncio.run(main())