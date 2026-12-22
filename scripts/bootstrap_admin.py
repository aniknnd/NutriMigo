"""Create or update the initial super-admin from local environment settings."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.database.session import dispose_engine, get_session_factory
from app.services.admin_bootstrap import bootstrap_admin_user


async def main() -> None:
    settings = get_settings()
    factory = get_session_factory()
    async with factory() as db:
        user = await bootstrap_admin_user(db, settings)
        await db.commit()
        print(f"Super-admin ready: {settings.admin_username} ({user.email})")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
