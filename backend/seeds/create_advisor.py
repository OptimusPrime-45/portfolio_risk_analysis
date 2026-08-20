import asyncio

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.models.user import User


async def main():
    async with AsyncSessionLocal() as db:

        result = await db.execute(
            select(User).where(
                User.email == "advisor2@example.com"
            )
        )

        existing_user = result.scalar_one_or_none()

        if existing_user:
            print("User already exists.")
            return

        user = User(
            email="advisor2@example.com",
            password_hash=hash_password("AdvisorPassword123!"),
            full_name="System Advisor",
            role="advisor",
            is_active=True,
        )

        db.add(user)

        await db.commit()

        print("Advisor user created.")


if __name__ == "__main__":
    asyncio.run(main())