# Salon Booking Bot

A Telegram bot that lets a salon take bookings and prepayments around the clock.

**Status: in development.** Clients can book in the chat and see their upcoming
bookings. Payments, reminders, cancellation and the admin panel are not built
yet.

## What a client does

`/book` → service → specialist → day → time → confirm. `/mybookings` lists
upcoming appointments.

## How booking works

- Staff have weekly working hours and time off; times are stored in UTC and
  shown in the business timezone
- Pressing a confirm button twice creates one booking
- Unpaid slot holds (used once payments are added) expire after 15 minutes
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
