# Salon Booking Bot

A Telegram bot that lets a salon take bookings and prepayments around the clock.

**Status: in development.** Booking, demo payment, reminders, cancellation and
the admin panel work. Deployment notes and screenshots are still to come.

**Payment is simulated: no money is charged and no payment gateway is
connected.** A real provider plugs in by calling `confirm_payment` once it has
received the money.

## What a client does

`/book` → service → specialist → day → time → confirm → pay. `/mybookings`
lists upcoming appointments and lets the client cancel one, up to 2 hours before
it starts. A reminder arrives 24 hours before the visit.

## What the owner does

Send `/myid` to the bot, put the number into `ADMIN_IDS` and restart. Then, in a
private chat:

- `/admin`: bookings for today or the next 7 days (cancel one and the client is
  notified), switch services on and off, see and remove time off
- `/addservice Name; minutes; price; Anna, Mariam`
- `/timeoff Anna 2027-03-01 2027-03-05`: blocks those days and lists bookings
  already made in them, without cancelling them

Specialists and their weekly hours come from the demo data; there are no chat
screens to edit them.

## How booking works

- Staff have weekly working hours and time off; times are stored in UTC and
  shown in the business timezone
- Pressing a button twice creates one booking
- A chosen slot is held for 15 minutes, then freed if it is not paid
- A client can hold only one unpaid slot at a time
- A reminder is claimed in the database before it is sent, so it is not sent
  twice; a temporary send error is retried
- Bookings made less than 24 hours ahead get no reminder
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
