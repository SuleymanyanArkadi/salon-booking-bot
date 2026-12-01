"""Demo salon data: `python -m app.seed`. Does nothing if services already exist."""

import asyncio
from datetime import time

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import DatabaseSettings
from app.db.models import Service, Staff, WorkingHours, staff_services

SERVICES = {"Haircut": (45, 800_000), "Manicure": (60, 700_000), "Hair colouring": (120, 2_500_000)}
STAFF = {"Anna": ("Haircut", "Hair colouring"), "Mariam": ("Manicure", "Haircut")}


async def seed(session: AsyncSession) -> bool:
    if await session.scalar(select(Service.id).limit(1)):
        return False

    services = {
        name: Service(name=name, duration_minutes=minutes, price_minor=price)
        for name, (minutes, price) in SERVICES.items()
    }
    staff = {name: Staff(name=name) for name in STAFF}
    session.add_all([*services.values(), *staff.values()])
    await session.flush()

    for name, offered in STAFF.items():
        await session.execute(
            insert(staff_services),
            [{"staff_id": staff[name].id, "service_id": services[s].id} for s in offered],
        )
        session.add_all(
            WorkingHours(staff_id=staff[name].id, weekday=day, starts=time(10), ends=time(19))
            for day in range(6)  # Monday to Saturday
        )
    return True


async def main() -> None:
    engine = create_async_engine(DatabaseSettings().database_url)
    async with async_sessionmaker(engine).begin() as session:
        print("Demo data added" if await seed(session) else "Data already present, nothing added")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
