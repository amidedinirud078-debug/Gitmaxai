"""Create the first Super Admin from environment variables; never expose as a public API."""
import asyncio
import os
from sqlalchemy import select
from app.database import SessionLocal, engine, Base
from app.models import User
from app.security import hash_password
async def main():
    email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not email or len(password) < 16:
        raise SystemExit("Set BOOTSTRAP_ADMIN_EMAIL and a BOOTSTRAP_ADMIN_PASSWORD of at least 16 characters.")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as db:
        result = await db.execute(select(User).where(User.email == email))
        if result.scalar_one_or_none():
            raise SystemExit("That account already exists; refusing to change its role.")
        db.add(User(email=email, password_hash=hash_password(password), role="super_admin"))
        await db.commit()
    await engine.dispose()
    print("Super Admin created.")
if __name__ == "__main__":
    asyncio.run(main())
