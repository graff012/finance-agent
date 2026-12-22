from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

import httpx

CBU_BASE_URL = "https://cbu.uz/ru/arkhiv-kursov-valyut/json"


@dataclass
class ExchangeRate:
    currency: str
    rate: Decimal
    nominal: Decimal
    diff: Decimal
    date: str
    name_ru: str
    name_uz: str
    name_en: str

    @property
    def unit_rate(self) -> Decimal:
        return (self.rate / self.nominal).quantize(Decimal("0.01"))

    def to_dict(self) -> dict:
        return {
            "currency": self.currency,
            "rate_uzs": str(self.unit_rate),
            "nominal": str(self.nominal),
            "diff": str(self.diff),
            "date": self.date,
            "name_ru": self.name_ru,
            "name_uz": self.name_uz,
            "name_en": self.name_en,
            "source": "cbu.uz",
        }


# Simple TTL cache: key -> (timestamp, ExchangeRate)
_CACHE: dict[str, tuple[float, ExchangeRate]] = {}
_CACHE_TTL_SECONDS = 1800  # 30 minutes


async def get_cbu_rate(currency: str = "USD", date_iso: Optional[str] = None) -> ExchangeRate:
    """Fetch official Central Bank of Uzbekistan exchange rate against UZS.

    Args:
        currency: ISO currency code, e.g. 'USD', 'EUR', 'RUB'.
        date_iso: Optional date in YYYY-MM-DD format. Defaults to latest official rate.
    """
    ccy = currency.upper().strip()
    if ccy == "UZS":
        return ExchangeRate(
            currency="UZS",
            rate=Decimal("1"),
            nominal=Decimal("1"),
            diff=Decimal("0"),
            date=date_iso or "today",
            name_ru="Узбекский сум",
            name_uz="O'zbek so'mi",
            name_en="Uzbekistan Som",
        )

    cache_key = f"{ccy}:{date_iso or 'latest'}"
    now = time.monotonic()
    if cache_key in _CACHE:
        ts, cached = _CACHE[cache_key]
        if now - ts < _CACHE_TTL_SECONDS:
            return cached

    if date_iso:
        url = f"{CBU_BASE_URL}/{ccy}/{date_iso}/"
    else:
        url = f"{CBU_BASE_URL}/{ccy}/"

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        data = resp.json()

    if not data or not isinstance(data, list):
        raise ValueError(f"Currency '{ccy}' not found in cbu.uz response for date={date_iso}")

    item = data[0]
    fx = ExchangeRate(
        currency=item.get("Ccy", ccy),
        rate=Decimal(str(item["Rate"])),
        nominal=Decimal(str(item.get("Nominal", "1"))),
        diff=Decimal(str(item.get("Diff", "0"))),
        date=str(item.get("Date", date_iso or "")),
        name_ru=item.get("CcyNm_RU", ccy),
        name_uz=item.get("CcyNm_UZ", ccy),
        name_en=item.get("CcyNm_EN", ccy),
    )
    _CACHE[cache_key] = (now, fx)
    return fx


async def get_major_rates() -> list[ExchangeRate]:
    """Fetch USD, EUR, RUB official CBU rates."""
    results: list[ExchangeRate] = []
    for ccy in ("USD", "EUR", "RUB"):
        try:
            results.append(await get_cbu_rate(ccy))
        except Exception:
            continue
    return results
