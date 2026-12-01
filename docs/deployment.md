# Deployment

The bot uses long polling, so it needs no domain, TLS certificate or open port.
Any Linux server with Docker and the Compose plugin will do.

## First start

```bash
git clone <repository-url> salon-booking-bot
cd salon-booking-bot
cp .env.example .env
chmod 600 .env
```

Edit `.env` before starting:

- `BOT_TOKEN` from @BotFather
- `POSTGRES_PASSWORD`, and the same password inside `DATABASE_URL`. PostgreSQL
  reads it only when it creates the database, so set it before the first start
- `BUSINESS_TIMEZONE` and `CURRENCY`

```bash
docker compose up -d --build
docker compose run --rm bot python -m app.seed   # demo data; skip for a real salon
docker compose logs -f bot
```

Send `/myid` to the bot, put the number into `ADMIN_IDS`, then run
`docker compose up -d` again.

Run only one copy of the bot per token: Telegram allows one long-polling client.

## Update

```bash
git pull
docker compose up -d --build   # migrations run before the bot starts
```

## Backup and restore

```bash
docker compose exec -T postgres pg_dump -U booking -Fc booking > booking.dump
```

Restoring replaces the current data, so stop the bot first:

```bash
docker compose stop bot
docker compose exec -T postgres pg_restore -U booking -d booking --clean --if-exists < booking.dump
docker compose start bot
```

The dump holds client names and Telegram IDs. Store it accordingly.

## Specialists and working hours

There are no chat screens for these yet. Edit them in the database:

```bash
docker compose exec postgres psql -U booking booking
```

```sql
INSERT INTO staff (name) VALUES ('Lilit');
-- weekday: Monday is 0. Times are in the business timezone.
INSERT INTO working_hours (staff_id, weekday, starts, ends)
SELECT id, 0, '10:00', '19:00' FROM staff WHERE name = 'Lilit';
-- what this person does
INSERT INTO staff_services (staff_id, service_id)
SELECT staff.id, services.id FROM staff, services
WHERE staff.name = 'Lilit' AND services.name = 'Haircut';
```
