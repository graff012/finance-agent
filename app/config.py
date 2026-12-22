from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Telegram (only required when running the Telegram bot; optional for MCP-only mode)
    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    founder_telegram_ids: str = Field(default="", alias="FOUNDER_TELEGRAM_IDS")

    # LLM (OpenAI-compatible gateway)
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_base_url: str = Field(default="", alias="LLM_BASE_URL")
    llm_model: str = Field(default="gpt-6.1-sol", alias="LLM_MODEL")

    # Company Legal Entity Profile
    company_name: str = Field(default='OOO "CELION"', alias="COMPANY_NAME")
    company_inn: str = Field(default="000000000", alias="COMPANY_INN")
    company_mfo: str = Field(default="00000", alias="COMPANY_MFO")
    company_bank_name: str = Field(default='AKB "Kapitalbank"', alias="COMPANY_BANK_NAME")
    company_bank_account: str = Field(default="20208000000000000000", alias="COMPANY_BANK_ACCOUNT")
    company_address: str = Field(default="г. Ташкент, Республика Узбекистан", alias="COMPANY_ADDRESS")
    company_director: str = Field(default="Директор", alias="COMPANY_DIRECTOR")
    company_is_it_park: bool = Field(default=True, alias="COMPANY_IS_IT_PARK")
    company_default_tax_mode: str = Field(default="IT_PARK_EXEMPT", alias="COMPANY_DEFAULT_TAX_MODE")
    company_oked: str = Field(default="62010", alias="COMPANY_OKED")

    # Didox Partner API
    didox_api_url: str = Field(default="https://api-partners.didox.uz", alias="DIDOX_API_URL")
    didox_partner_token: str = Field(default="", alias="DIDOX_PARTNER_TOKEN")
    didox_user_key: str = Field(default="", alias="DIDOX_USER_KEY")
    didox_company_inn: str = Field(default="", alias="DIDOX_COMPANY_INN")

    # Celion ERP Foundation (https://erp.celion.io)
    erp_base_url: str = Field(default="https://erp.celion.io", alias="ERP_BASE_URL")
    erp_api_token: str = Field(default="", alias="ERP_API_TOKEN")

    # Remote MCP HTTP server settings (optional)
    mcp_auth_token: str = Field(default="", alias="MCP_AUTH_TOKEN")
    mcp_public_base_url: str = Field(default="", alias="MCP_PUBLIC_BASE_URL")

    # Scheduler / Storage
    timezone: str = Field(default="Asia/Tashkent", alias="TIMEZONE")
    daily_pulse_hour: int = Field(default=9, alias="DAILY_PULSE_HOUR")
    daily_pulse_minute: int = Field(default=30, alias="DAILY_PULSE_MINUTE")
    db_path: str = Field(default="data/celion_finance.db", alias="DB_PATH")
    generated_dir: str = Field(default="generated", alias="GENERATED_DIR")

    @property
    def resolved_llm_api_key(self) -> str:
        return self.llm_api_key or os.getenv("OPENAI_API_KEY", "")

    @property
    def resolved_llm_base_url(self) -> str:
        return self.llm_base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

    @property
    def founder_ids(self) -> set[int]:
        ids: set[int] = set()
        for raw in self.founder_telegram_ids.split(","):
            raw = raw.strip()
            if raw.isdigit():
                ids.add(int(raw))
        return ids

    @property
    def resolved_db_path(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else BASE_DIR / p

    @property
    def resolved_generated_dir(self) -> Path:
        p = Path(self.generated_dir)
        return p if p.is_absolute() else BASE_DIR / p

    @property
    def templates_dir(self) -> Path:
        return BASE_DIR / "templates"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


@lru_cache(maxsize=1)
def load_tax_rules() -> dict[str, Any]:
    rules_path = BASE_DIR / "config" / "tax_rules.yaml"
    with rules_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)
