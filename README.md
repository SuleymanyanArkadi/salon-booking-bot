# Salon Booking Bot

[![CI](https://github.com/SuleymanyanArkadi/salon-booking-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/SuleymanyanArkadi/salon-booking-bot/actions/workflows/ci.yml)

A Telegram bot that takes salon appointments around the clock: clients pick a
free time and pay in the chat, get a reminder, and the owner manages the day
from the same app.

**Payment is simulated: no money is charged and no payment gateway is
connected.** See [Connecting a real payment provider](#connecting-a-real-payment-provider).

## Features

**Clients**
- `/book`: service → specialist → day → time → confirm → pay
- `/mybookings`: upcoming visits, cancel up to 2 hours ahead
- A reminder 24 hours before the visit

**Owner** (private chat, allowed Telegram IDs only)
- `/admin`: bookings for today or the next 7 days; cancel one and the client is
  notified
- `/addservice Name; minutes; price; Anna, Mariam`, and switch services on or off
- `/timeoff Anna 2027-03-01 2027-03-05`: blocks those days and lists bookings
  already made in them, without cancelling them

## What keeps the calendar correct

| Problem | How it is handled |
|---|---|
| Two clients choose the same time at once | A PostgreSQL exclusion constraint rejects overlapping bookings, whatever the code does |
| A client never pays | The slot is held for 15 minutes, then offered again; one unpaid hold per client |
| Payment arrives as the hold expires | A single conditional `UPDATE` decides: confirmed or expired, never both |
| A button is pressed twice | One booking, one payment, one cancellation notice |
| Timezones and daylight saving | Times are stored in UTC; slot arithmetic is done in UTC, display in business time |
| A reminder could be sent twice | It is claimed in the database first; temporary send errors are retried |

## Run

Requires Docker and a bot token from [@BotFather](https://t.me/BotFather).

```bash
cp .env.example .env     # set BOT_TOKEN
docker compose up -d --build
docker compose run --rm bot python -m app.seed   # demo services and staff
```

To open the admin panel, send `/myid` to the bot, put the number into
`ADMIN_IDS` and run `docker compose up -d` again.

For a server, backups and updates, see [docs/deployment.md](docs/deployment.md).

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `BOT_TOKEN` | required | Token from @BotFather |
| `DATABASE_URL` | required | `postgresql+asyncpg://…` |
| `POSTGRES_PASSWORD` | `booking` | Password of the bundled database |
| `ADMIN_IDS` | empty | Telegram IDs of the owners, comma separated |
| `BUSINESS_TIMEZONE` | `Asia/Yerevan` | Timezone of opening hours |
| `CURRENCY` | `AMD` | Shown next to prices |
| `SLOT_STEP_MINUTES` | `30` | Distance between offered start times |
| `HOLD_MINUTES` | `15` | How long an unpaid slot is kept |
| `BOOKING_HORIZON_DAYS` | `14` | How far ahead clients can book |
| `REMINDER_HOURS` | `24` | When to remind; later bookings get none |
| `CANCEL_NOTICE_HOURS` | `2` | Latest online cancellation |

## Layout

```
app/
  bot/        aiogram handlers, keyboards, reminder loop
  services/   booking rules; slots.py is pure and has no I/O
  db/         SQLAlchemy models
migrations/   Alembic
tests/        unit, database and conversation tests
```

## Development

Requires [uv](https://docs.astral.sh/uv/). Database tests are skipped unless
`TEST_DATABASE_URL` points to a migrated PostgreSQL. They delete data, so use a
throwaway database.

```bash
uv sync
uv run ruff check .
DATABASE_URL=$TEST_DATABASE_URL uv run alembic upgrade head
uv run pytest
```

The conversation tests feed Telegram updates into the real dispatcher and record
what the bot would send, so no token or network is needed. CI runs them against
PostgreSQL 16 and builds the Docker image.

## Connecting a real payment provider

Today the **Pay (demo)** button calls `confirm_payment` directly. A real
integration replaces that button with Telegram Payments or a bank's payment page
and calls `confirm_payment` only after the money is confirmed. It also has to
handle what a demo can skip: a payment that succeeds after the hold has expired,
and refunds on cancellation.

## Limitations

- One business, one language (English)
- Specialists and working hours are edited in the database, not in the chat
- Time off is set in whole days
- Run a single bot instance (long polling)
- If the bot stops between claiming and sending a reminder, that reminder is lost

**Stack:** Python 3.12+, aiogram 3, PostgreSQL 16, SQLAlchemy 2, Alembic, Docker.

## License

MIT. See [LICENSE](LICENSE).
