import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.models.investor import Investor
from app.models.portfolio import Portfolio
from app.models.user import User


security = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(security),
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    token = None
    if credentials:
        token = credentials.credentials
    elif "access_token" in request.cookies:
        token = request.cookies.get("access_token")

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )

        user_id_str = payload.get("sub")

        if not user_id_str:
            raise credentials_exception

        user_id = uuid.UUID(user_id_str)

    except (JWTError, ValueError):
        raise credentials_exception

    stmt = select(User).where(
        User.id == user_id,
        User.is_active.is_(True),
    )

    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None:
        raise credentials_exception

    return user


def require_role(allowed_roles: list[str]):

    async def role_checker(
        current_user: Annotated[
            User,
            Depends(get_current_user),
        ],
    ) -> User:

        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operation not permitted for this role",
            )

        return current_user

    return role_checker


require_admin = require_role(["admin"])
require_advisor = require_role(["advisor"])
require_investor = require_role(["investor"])
require_any_role = require_role(["admin", "advisor"])
require_any_user_role = require_role(["admin", "advisor", "investor"])


async def get_current_investor(
    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    db: Annotated[
        AsyncSession,
        Depends(get_db),
    ],
) -> Investor:
    """
    Resolve the Investor profile belonging to the current user (by email).
    """
    if current_user.role != "investor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation requires investor role",
        )

    stmt = select(Investor).where(
        Investor.email == current_user.email,
        Investor.is_active.is_(True),
    )
    result = await db.execute(stmt)
    investor = result.scalar_one_or_none()

    if investor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active investor profile linked to this user account",
        )

    return investor



async def require_investor_access(
    id: uuid.UUID,
    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    db: Annotated[
        AsyncSession,
        Depends(get_db),
    ],
) -> Investor:
    if current_user.role not in {"admin", "advisor", "investor"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation not permitted for this role",
        )

    stmt = select(Investor).where(
        Investor.id == id,
        Investor.is_active.is_(True),
    )

    result = await db.execute(stmt)
    investor = result.scalar_one_or_none()

    if investor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Investor not found",
        )

    # Investor can only access their own linked profile.
    if current_user.role == "investor":
        if investor.email != current_user.email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: you can only access your own investor profile",
            )

    # Advisor can only access investors in their assigned book.
    elif (
        current_user.role == "advisor"
        and investor.advisor_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: investor is not in your assigned book",
        )

    return investor


async def require_portfolio_access(
    id: uuid.UUID,
    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    db: Annotated[
        AsyncSession,
        Depends(get_db),
    ],
) -> Portfolio:

    stmt = select(Portfolio).where(
        Portfolio.id == id,
    )

    result = await db.execute(stmt)
    portfolio = result.scalar_one_or_none()

    if portfolio is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Portfolio not found",
        )

    await require_investor_access(
        id=portfolio.investor_id,
        current_user=current_user,
        db=db,
    )

    return portfolio
