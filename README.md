# Salon Booking Bot

A Telegram bot that lets a salon take bookings and prepayments around the clock.

**Status: in development.** The bot answers `/start`. Free slot calculation and
booking holds are implemented and tested, but there are no chat screens for them
yet. Payments, reminders and the admin panel are not built.

## How booking works

- Staff have weekly working hours and time off; times are stored in UTC and
  shown in the business timezone
- A chosen slot is held for 15 minutes, then freed if it is not paid
- PostgreSQL itself rejects overlapping bookings for the same person, so two
  simultaneous requests cannot both succeed

**Stack:** Python, aiogram 3, PostgreSQL, SQLAlchemy 2, Alembic, Docker.

## Run

```bash
cp .env.example .env     # set BOT_TOKEN (from @BotFather)
docker compose up --build
docker compose run --rm bot python -m app.seed   # demo services and staff
```

## Development

Requires [uv](https://docs.astral.sh/uv/). Database tests are skipped unless
`TEST_DATABASE_URL` points to a migrated PostgreSQL. They delete data, so use a
throwaway database.

```bash
uv sync
uv run ruff check .
uv run pytest
```

## License

MIT. See [LICENSE](LICENSE).
