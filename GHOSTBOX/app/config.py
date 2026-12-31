"""Application configuration loaded from environment variables (and an optional .env file).

Every secret (bot token, AI keys, encryption key) lives only in the environment.
`load_settings()` validates the configuration at startup and raises `ConfigError`
with a readable explanation instead of a raw stack trace.
"""

from __future__ import annotations

import re
from datetime import date
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
WEBHOOK_SECRET_RE = re.compile(r"[A-Za-z0-9_-]{16,256}")  # Telegram accepts these characters; shorter ones are easy to guess

# Telegram cloud Bot API limits (https://core.telegram.org/bots/api#senddocument, #getfile).
TELEGRAM_UPLOAD_LIMIT_MB = 50
TELEGRAM_DOWNLOAD_LIMIT_MB = 20


class ConfigError(RuntimeError):
    """Raised when the environment does not contain a usable configuration."""


BACKUP_SERVICES = ("gemini", "groq", "mistral", "openrouter")  # those with a free limit


class AIProviderName(StrEnum):
    NONE = "none"
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    GEMINI = "gemini"
    OPENAI_COMPATIBLE = "openai_compatible"


def _check_service_model(value: str) -> None:
    service, _, model = value.partition(":")
    if service not in BACKUP_SERVICES or not model:
        raise ValueError(f"'{value}' is not service:model; services: {', '.join(BACKUP_SERVICES)}")


def _split_ints(value: object) -> list[int]:
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple)):
        return [int(v) for v in value]
    return [int(part) for part in str(value).replace(";", ",").split(",") if part.strip()]


def _split_strs(value: object) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in str(value).split(",") if part.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Telegram -------------------------------------------------------
    bot_token: SecretStr
    telegram_api_server: str | None = None  # self-hosted Bot API server URL (raises file limits)
    webhook_url: str | None = None  # e.g. https://bot.example.com ; empty = long polling
    webhook_path: str = "/telegram/webhook"
    webhook_secret: SecretStr | None = None
    webhook_host: str = "0.0.0.0"
    webhook_port: int = 8080
    telegram_auto_settings: bool = False  # on start: enable Business Mode + read group messages via setMySettings

    # --- Storage --------------------------------------------------------
    database_url: str = f"sqlite+aiosqlite:///{(BASE_DIR / 'storage' / 'ghostbox.db').as_posix()}"
    redis_url: str | None = None
    storage_dir: Path = BASE_DIR / "storage"
    log_dir: Path = BASE_DIR / "logs"
    auto_migrate: bool = True

    # --- Access ---------------------------------------------------------
    admin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    allowed_user_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)  # empty = public bot
    encryption_key: SecretStr | None = None  # Fernet key, needed to store personal AI keys

    # --- Localisation ---------------------------------------------------
    default_language: str = "ru"
    default_timezone: str = "Europe/Kyiv"

    # --- Logging --------------------------------------------------------
    log_level: str = "INFO"
    log_retention_days: int = Field(default=90, ge=1, le=3650)

    # --- AI -------------------------------------------------------------
    ai_provider: AIProviderName = AIProviderName.NONE
    ai_api_key: SecretStr | None = None
    ai_model: str | None = None
    ai_base_url: str | None = None  # OpenAI-compatible endpoint, e.g. https://api.openai.com/v1
    ai_timeout: float = Field(default=60.0, gt=0, le=600)
    ai_max_retries: int = Field(default=2, ge=0, le=6)
    ai_max_tokens: int = Field(default=4096, ge=256, le=64000)
    ai_effort: str | None = "low"  # Anthropic output_config.effort; empty = provider default
    ai_anthropic_fallbacks: bool = True  # server-side refusal fallback on supported Claude models
    ai_openai_max_tokens_param: str = "max_tokens"  # some endpoints want max_completion_tokens
    ai_shared_key_enabled: bool = True  # users without a personal key use AI_API_KEY
    ai_daily_requests_per_user: int = Field(default=30, ge=0)
    ai_daily_requests_total: int = Field(default=500, ge=0)  # the provider's daily limit, only shown in /admin; 0 = hidden
    ai_daily_tokens_per_user: int = Field(default=300_000, ge=0)
    # "service:model" that answer, in this order, while AI_MODEL is out of its limit. One without a key is left out.
    ai_backups: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "gemini:gemini-3.1-flash-lite",
            "gemini:gemini-3-flash-preview",
            "gemini:gemini-3.5-flash",
            "groq:openai/gpt-oss-120b",
            "mistral:mistral-small-latest",
            "openrouter:openrouter/free",
        ]
    )
    # "service:model" that writes like a person better than AI_MODEL, but slower: .twin asks it first. Empty = AI_MODEL.
    ai_twin_model: str = "gemini:gemini-3-flash-preview"
    ai_groq_api_key: SecretStr | None = None
    ai_mistral_api_key: SecretStr | None = None
    ai_openrouter_api_key: SecretStr | None = None
    ai_allowed_providers: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["anthropic", "openai", "gemini", "openai_compatible"]
    )

    # --- Limits ---------------------------------------------------------
    max_message_length: int = Field(default=4000, ge=200, le=4096)
    max_archive_size_mb: int = Field(default=45, ge=1, le=2000)
    max_media_file_mb: int = Field(default=20, ge=1, le=2000)
    max_video_file_mb: int = Field(default=5, ge=1, le=2000)  # a heavier one is not saved, for the admins too
    media_quota_mb: int = Field(default=5, ge=0, le=100000)  # saved media per user, oldest removed first; 0 = no limit
    # Copies on the disk; the messages stay, and Telegram usually sends an older file again. Other files go with their messages.
    video_retention_days: int = Field(default=7, ge=1, le=365)
    photo_retention_days: int = Field(default=14, ge=1, le=365)
    message_retention_days: int = Field(default=30, ge=1, le=365)
    required_channel: str = ""  # e.g. @ghostboxassist: users must be subscribed to use the bot; empty = off
    spam_max_count: int = Field(default=150, ge=1, le=150)  # hard cap, no way above it
    pro_price_stars: int = Field(default=99, ge=1, le=10000)  # 1 month, auto-renewing subscription
    pro_price_3m_stars: int = Field(default=269, ge=1, le=100000)  # one payment for 3 months
    pro_price_6m_stars: int = Field(default=499, ge=1, le=100000)
    pro_price_12m_stars: int = Field(default=899, ge=1, le=100000)
    pro_promo_until: date | None = date(2027, 1, 1)  # 1+1 up to and including this day: twice the time for the same price
    ref_bonus_days: int = Field(default=1, ge=0, le=365)  # referral: days of Pro for both people
    ref_max_rewards: int = Field(default=5, ge=0, le=100000)  # bonus for at most this many invited people
    pro_trial_days: int = Field(default=3, ge=0, le=60)
    free_ai_daily_requests: int = Field(default=5, ge=0)  # without Pro, on the shared key; 0 = no AI without Pro
    spam_min_interval: float = Field(default=0.1, ge=0.05, le=60)
    spam_default_interval: float = Field(default=0.1, ge=0.05, le=60)
    spam_max_flood_wait: int = Field(default=60, ge=1, le=3600)
    max_active_tasks_per_user: int = Field(default=5, ge=1, le=100)
    print_max_minutes: int = Field(default=60, ge=1, le=720)
    print_default_minutes: int = Field(default=10, ge=1, le=720)
    sokrat_daily_replies_per_chat: int = Field(default=100, ge=1, le=10_000)
    # Auto-memes: subreddits with absurd / cursed pictures (fetched through meme-api.com)
    meme_subreddits: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["cursedimages", "blursedimages", "hmmm", "Weird", "surrealmemes"]
    )
    archive_workers: int = Field(default=2, ge=1, le=8)
    media_download_workers: int = Field(default=3, ge=1, le=16)

    # --- Rendering ------------------------------------------------------

    @field_validator("admin_ids", "allowed_user_ids", mode="before")
    @classmethod
    def _parse_int_lists(cls, value: object) -> list[int]:
        try:
            return _split_ints(value)
        except ValueError as exc:  # pragma: no cover - error message path
            raise ValueError("must be a comma-separated list of numeric Telegram IDs") from exc

    @field_validator("required_channel", mode="before")
    @classmethod
    def _parse_channel(cls, value: object) -> str:
        """Accept @name, name, t.me/name or https://t.me/name; keep it as @name."""
        text = str(value or "").strip()
        for prefix in ("https://", "http://", "t.me/", "telegram.me/"):
            text = text.removeprefix(prefix)
        text = text.strip("/").lstrip("@")
        if not text:
            return ""
        if not text.replace("_", "").isalnum():
            raise ValueError("must be a public channel username, e.g. @ghostboxassist")
        return "@" + text

    @field_validator("meme_subreddits", mode="before")
    @classmethod
    def _parse_subreddits(cls, value: object) -> list[str]:
        subreddits = [s.removeprefix("r/") for s in _split_strs(value)]
        if not subreddits:
            raise ValueError("at least one subreddit is needed")
        return subreddits

    @field_validator("ai_allowed_providers", mode="before")
    @classmethod
    def _parse_providers(cls, value: object) -> list[str]:
        providers = _split_strs(value)
        valid = {p.value for p in AIProviderName if p is not AIProviderName.NONE}
        unknown = [p for p in providers if p not in valid]
        if unknown:
            raise ValueError(f"unknown providers {unknown}; valid: {sorted(valid)}")
        return providers

    @field_validator("ai_backups", mode="before")
    @classmethod
    def _parse_backups(cls, value: object) -> list[str]:
        backups = _split_strs(value)
        for backup in backups:
            _check_service_model(backup)
        return backups

    @field_validator("ai_twin_model")
    @classmethod
    def _check_twin_model(cls, value: str) -> str:
        if value := value.strip():
            _check_service_model(value)
        return value

    @field_validator("bot_token")
    @classmethod
    def _check_token(cls, value: SecretStr) -> SecretStr:
        if not TOKEN_RE.match(value.get_secret_value().strip()):
            raise ValueError("does not look like a token from @BotFather (expected '123456:ABC...')")
        return SecretStr(value.get_secret_value().strip())

    @field_validator("default_timezone")
    @classmethod
    def _check_tz(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown IANA time zone '{value}'") from exc
        return value

    @field_validator("default_language")
    @classmethod
    def _check_lang(cls, value: str) -> str:
        if value not in {"ru", "en"}:
            raise ValueError("supported languages: ru, en")
        return value

    @field_validator("ai_effort", mode="before")
    @classmethod
    def _empty_effort(cls, value: object) -> object:
        return None if value in ("", None) else value

    @field_validator(
        "ai_api_key", "ai_groq_api_key", "ai_mistral_api_key", "ai_openrouter_api_key", "encryption_key", "webhook_secret", mode="before"
    )
    @classmethod
    def _empty_secret(cls, value: object) -> object:
        return None if value in ("", None) else value

    @field_validator("pro_promo_until", "ai_model", "ai_base_url", "redis_url", "webhook_url", "telegram_api_server", mode="before")
    @classmethod
    def _empty_str(cls, value: object) -> object:
        return None if value in ("", None) else value

    @model_validator(mode="after")
    def _check_consistency(self) -> Settings:
        if self.ai_provider is not AIProviderName.NONE:
            if not self.ai_model:
                raise ValueError("AI_MODEL is required when AI_PROVIDER is set")
            if self.ai_provider is AIProviderName.OPENAI_COMPATIBLE and not self.ai_base_url:
                raise ValueError("AI_BASE_URL is required for AI_PROVIDER=openai_compatible")
        if self.webhook_url:
            # Without the secret anybody who finds the address could send the bot updates in other people's names.
            secret = self.webhook_secret.get_secret_value() if self.webhook_secret else ""
            if not WEBHOOK_SECRET_RE.fullmatch(secret):
                raise ValueError("WEBHOOK_SECRET is required when WEBHOOK_URL is set: 16-256 letters, digits, '_' or '-'")
            if not self.webhook_url.startswith("https://") or not self.webhook_path.startswith("/"):
                raise ValueError("WEBHOOK_URL must start with https:// and WEBHOOK_PATH with /")
        if self.spam_default_interval < self.spam_min_interval:
            raise ValueError("SPAM_DEFAULT_INTERVAL must be >= SPAM_MIN_INTERVAL")
        if self.encryption_key is not None:
            from cryptography.fernet import Fernet

            try:
                Fernet(self.encryption_key.get_secret_value().encode())
            except (ValueError, TypeError) as exc:
                raise ValueError(
                    "ENCRYPTION_KEY must be a Fernet key "
                    '(generate: python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())")'
                ) from exc
        return self

    # --- Derived values -------------------------------------------------
    @property
    def upload_limit_bytes(self) -> int:
        """Maximum size of a file the bot may upload (archives)."""
        limit_mb = self.max_archive_size_mb
        if not self.telegram_api_server:
            limit_mb = min(limit_mb, TELEGRAM_UPLOAD_LIMIT_MB)
        return limit_mb * 1024 * 1024

    @property
    def download_limit_bytes(self) -> int:
        """Maximum size of a file the bot may download (stored media)."""
        limit_mb = self.max_media_file_mb
        if not self.telegram_api_server:
            limit_mb = min(limit_mb, TELEGRAM_DOWNLOAD_LIMIT_MB)
        return limit_mb * 1024 * 1024

    @property
    def media_dir(self) -> Path:
        return self.storage_dir / "media"

    @property
    def tmp_dir(self) -> Path:
        return self.storage_dir / "tmp"

    @property
    def ai_enabled(self) -> bool:
        return self.ai_provider is not AIProviderName.NONE

    def backup_key(self, service: str) -> str | None:
        """The bot's own key for a service of `ai_backups`."""
        secret = self.ai_api_key if service == self.ai_provider.value else getattr(self, f"ai_{service}_api_key", None)
        return secret.get_secret_value() if secret is not None else None

    def secret_values(self) -> list[str]:
        """Secrets that must never appear in logs."""
        values = [self.bot_token.get_secret_value()]
        backups = (self.ai_groq_api_key, self.ai_mistral_api_key, self.ai_openrouter_api_key)
        for secret in (self.ai_api_key, *backups, self.encryption_key, self.webhook_secret):
            if secret is not None:
                values.append(secret.get_secret_value())
        for address in (self.database_url, self.redis_url):
            password = urlsplit(address or "").password or ""
            values += [password, unquote(password)]
        return [v for v in values if v]


def _format_validation_error(exc: ValidationError) -> str:
    lines = ["GHOSTBOX configuration error:"]
    for err in exc.errors():
        field = ".".join(str(part) for part in err.get("loc", ())) or "settings"
        message = err.get("msg", "invalid value")
        if err.get("type") == "missing":
            message = "is required but not set"
        lines.append(f"  - {field.upper()}: {message}")
    lines.append("Copy .env.example to .env and fill in the values (see README.md).")
    return "\n".join(lines)


def load_settings(**overrides: object) -> Settings:
    """Load and validate settings; raise ConfigError with a readable message on failure."""
    try:
        return Settings(**overrides)  # type: ignore[arg-type]
    except ValidationError as exc:
        raise ConfigError(_format_validation_error(exc)) from None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
