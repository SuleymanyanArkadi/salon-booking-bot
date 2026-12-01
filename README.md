# Salon Booking Bot

A Telegram bot that lets a salon take bookings and prepayments around the clock.

**Status: in development.** So far the bot answers `/start` and stores the user.
Service and slot selection, payments, reminders and the admin panel are not
built yet.

**Stack:** Python, aiogram 3, PostgreSQL, SQLAlchemy 2, Alembic, Docker.

## Run

```bash
cp .env.example .env     # set BOT_TOKEN (from @BotFather)
docker compose up --build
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
