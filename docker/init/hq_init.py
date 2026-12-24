"""One-shot start-up job: apply migrations, then make the first administrator.

Runs before the API and the gateway. A Postgres advisory lock makes
concurrent runs wait for each other instead of migrating twice. A failure
leaves the exit code non-zero, so the services do not start.
"""

import asyncio
import os
import subprocess
import sys

import asyncpg
from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.db.base import get_session_factory
from app.models.enums import UserRole
from app.models.tenant import Tenant
from app.models.user import User

LOCK_ID = 0x5A494F4E  # "ZION"


async def create_first_admin(email: str, tenant_name: str) -> None:
    """Invite the first administrator. Does nothing once any user exists."""
    async with get_session_factory()() as session:
        if (await session.execute(select(func.count()).select_from(User))).scalar_one():
            return
        tenant = Tenant(name=tenant_name)
        session.add(tenant)
        await session.flush()
        session.add(User(tenant_id=tenant.id, email=email, role=UserRole.admin))
        await session.commit()
        print(f"invited first administrator {email}")


async def main() -> None:
    url = make_url(get_settings().database_url)
    lock = await asyncpg.connect(
        host=url.host, port=url.port, user=url.username, password=url.password,
        database=url.database,
    )
    try:
        await lock.execute("SELECT pg_advisory_lock($1)", LOCK_ID)
        # A separate process: Alembic's env.py runs its own event loop.
        await asyncio.to_thread(
            subprocess.run, [sys.executable, "-m", "alembic", "upgrade", "head"], check=True
        )
        email = os.environ.get("ZIONHQ_ADMIN_EMAIL", "").strip().lower()
        if email:
            await create_first_admin(email, os.environ.get("ZIONHQ_TENANT_NAME") or "Zion")
    finally:
        await lock.close()
    print("database ready")


if __name__ == "__main__":
    asyncio.run(main())
