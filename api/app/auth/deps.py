from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.session import InvalidSession, verify_session_token
from app.db.deps import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.services.tenant_repo import TenantContext

SESSION_COOKIE_NAME = "zionhq_session"

_ROLE_RANK = {UserRole.viewer: 0, UserRole.operator: 1, UserRole.admin: 2}


async def load_session(db: AsyncSession, token: str | None) -> TenantContext:
    """Raises InvalidSession. The role is read from the database, not from the
    token, so changing or removing a user takes effect at once and not when
    the session runs out."""
    if not token:
        raise InvalidSession("not authenticated")
    claims = verify_session_token(token)
    user = (
        await db.execute(
            select(User.role).where(
                User.id == UUID(claims["sub"]), User.tenant_id == UUID(claims["tenant_id"])
            )
        )
    ).one_or_none()
    if user is None:
        raise InvalidSession("session user no longer exists")
    return TenantContext(
        tenant_id=UUID(claims["tenant_id"]), user_id=UUID(claims["sub"]), role=user.role.value
    )


async def get_current_context(
    request: Request, db: AsyncSession = Depends(get_db)
) -> TenantContext:
    try:
        return await load_session(db, request.cookies.get(SESSION_COOKIE_NAME))
    except InvalidSession as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


def require_role(minimum: UserRole):
    """Dependency factory: 401 if unauthenticated, 403 if role too low.

    Role permission matrix is IMPLEMENTATION_PLAN §1.2's table -- routers
    pick the minimum role per action from that table, this just enforces
    the ordering (viewer < operator < admin).
    """

    async def _dep(ctx: TenantContext = Depends(get_current_context)) -> TenantContext:
        try:
            actual = UserRole(ctx.role)
        except ValueError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "unknown role") from exc
        if _ROLE_RANK[actual] < _ROLE_RANK[minimum]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"requires {minimum.value} role")
        return ctx

    return _dep
