from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    """Enough to run migrations, which do not need a bot token."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str


class BusinessSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    business_timezone: str = "Asia/Yerevan"
    slot_step_minutes: int = 30
    hold_minutes: int = 15  # how long an unpaid booking keeps its slot
    booking_horizon_days: int = 14
    currency: str = "AMD"
    reminder_hours: int = 24  # how long before the visit to remind
    cancel_notice_hours: int = 2  # latest a client can cancel online


class Settings(DatabaseSettings, BusinessSettings):
    bot_token: SecretStr
