from pydantic import SecretStr, field_validator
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
    admin_ids: str = ""  # comma-separated Telegram user IDs

    @field_validator("admin_ids")
    @classmethod
    def _numeric_ids(cls, value: str) -> str:
        if any(not part.strip().isdigit() for part in value.split(",") if part.strip()):
            raise ValueError("ADMIN_IDS must be numbers separated by commas")
        return value

    @property
    def admins(self) -> frozenset[int]:
        return frozenset(int(part) for part in self.admin_ids.split(",") if part.strip())


class Settings(DatabaseSettings, BusinessSettings):
    bot_token: SecretStr
