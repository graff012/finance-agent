from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Literal, Optional

from num2words import num2words

from app.config import load_tax_rules

Q2 = Decimal("0.01")
TaxMode = Literal["NDS_12", "IT_PARK_EXEMPT", "TURNOVER_4", "EXPORT_0"]


def _d(val: float | int | str | Decimal) -> Decimal:
    return Decimal(str(val))


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


def format_money(amount: Decimal, currency: str = "UZS") -> str:
    q = _q2(amount)
    formatted = f"{q:,.2f}".replace(",", " ")
    return f"{formatted} {currency.upper()}"


def amount_in_words(amount: Decimal, currency: str = "UZS", lang: str = "ru") -> str:
    """Convert monetary amount into legal words ('сумма прописью') for RU/EN/UZ contracts."""
    q = _q2(amount)
    whole = int(q)
    cents = int((q - whole) * 100)
    ccy = currency.upper()

    if lang == "ru":
        words = num2words(whole, lang="ru")
        ccy_map = {
            "UZS": ("сум", "сумов", "тийин"),
            "USD": ("доллар США", "долларов США", "центов"),
            "EUR": ("евро", "евро", "евроцентов"),
        }
        unit_singular, unit_plural, sub_unit = ccy_map.get(ccy, (ccy, ccy, "сотых"))
        unit = unit_singular if whole % 10 == 1 and whole % 100 != 11 else unit_plural
        return f"{words.capitalize()} {unit} {cents:02d} {sub_unit}"

    if lang == "en":
        words = num2words(whole, lang="en")
        ccy_names = {"UZS": "Uzbekistan Som", "USD": "US Dollars", "EUR": "Euros"}
        sub_names = {"UZS": "tiyin", "USD": "cents", "EUR": "cents"}
        return f"{words.capitalize()} {ccy_names.get(ccy, ccy)} and {cents:02d}/100 {sub_names.get(ccy, '')}".strip()

    # Uzbek Latin fallback (uses clear numeric + wording standard accepted in UZ contracts)
    ccy_uz = {"UZS": "so'm", "USD": "AQSh dollari", "EUR": "Yevro"}.get(ccy, ccy)
    sub_uz = {"UZS": "tiyin", "USD": "sent", "EUR": "sent"}.get(ccy, "")
    return f"{whole:,}".replace(",", " ") + f" {ccy_uz} {cents:02d} {sub_uz}".strip()


def calculate_contract_pricing(
    amount: float | str | Decimal,
    tax_mode: TaxMode = "IT_PARK_EXEMPT",
    currency: str = "USD",
    vat_included: bool = False,
    milestones_pct: Optional[list[int]] = None,
    cbu_rate_uzs: Optional[Decimal] = None,
    estimated_cost: Optional[float | str | Decimal] = None,
    lang: str = "ru",
) -> dict:
    """Deterministic Uzbekistan contract pricing, VAT/NDS, milestones, and margin calculator."""
    rules = load_tax_rules()
    vat_rate = _d(rules["rates"]["vat_standard"])
    amt = _d(amount)
    ccy = currency.upper().strip()

    if tax_mode == "NDS_12":
        if vat_included:
            net = _q2(amt / (Decimal("1") + vat_rate))
            vat = _q2(amt - net)
            gross = _q2(amt)
        else:
            net = _q2(amt)
            vat = _q2(net * vat_rate)
            gross = _q2(net + vat)
        vat_note_ru = f"в том числе НДС (12%): {format_money(vat, ccy)}"
        vat_note_uz = f"shu jumladan QQS (12%): {format_money(vat, ccy)}"
        vat_note_en = f"including VAT (12%): {format_money(vat, ccy)}"
    elif tax_mode == "IT_PARK_EXEMPT":
        net = _q2(amt)
        vat = Decimal("0.00")
        gross = net
        vat_note_ru = "без НДС (Резидент IT Park Узбекистана, освобождено от НДС)"
        vat_note_uz = "QQSsiz (IT Park rezidenti imtiyozi asosida)"
        vat_note_en = "VAT Exempt (IT Park Uzbekistan Resident)"
    elif tax_mode == "EXPORT_0":
        net = _q2(amt)
        vat = Decimal("0.00")
        gross = net
        vat_note_ru = "НДС 0% (Экспорт IT-услуг, подлежит регистрации в ЕЭИСВО / contract.customs.uz)"
        vat_note_uz = "QQS 0% (IT xizmatlar eksporti, contract.customs.uz da ro'yxatdan o'tkaziladi)"
        vat_note_en = "VAT 0% (Export of IT services from Uzbekistan)"
    elif tax_mode == "TURNOVER_4":
        net = _q2(amt)
        vat = Decimal("0.00")
        gross = net
        vat_note_ru = "без НДС (плательщик налога с оборота 4%)"
        vat_note_uz = "QQSsiz (aylanmadan olinadigan soliq 4% to'lovchisi)"
        vat_note_en = "Excluding VAT (4% turnover tax regime)"
    else:
        raise ValueError(f"Unsupported tax_mode: {tax_mode}")

    # Milestones breakdown
    pcts = milestones_pct or [50, 50]
    if sum(pcts) != 100:
        raise ValueError(f"Milestones percentages must sum to 100, got {pcts} (sum={sum(pcts)})")

    milestones = []
    allocated = Decimal("0.00")
    for idx, pct in enumerate(pcts, start=1):
        if idx == len(pcts):
            m_amt = _q2(gross - allocated)
        else:
            m_amt = _q2(gross * _d(pct) / Decimal("100"))
            allocated += m_amt
        milestones.append(
            {
                "step": idx,
                "percent": pct,
                "amount": str(m_amt),
                "formatted": format_money(m_amt, ccy),
            }
        )

    result: dict = {
        "tax_mode": tax_mode,
        "currency": ccy,
        "net_amount": str(net),
        "vat_amount": str(vat),
        "gross_amount": str(gross),
        "net_formatted": format_money(net, ccy),
        "vat_formatted": format_money(vat, ccy),
        "gross_formatted": format_money(gross, ccy),
        "gross_in_words": amount_in_words(gross, ccy, lang=lang),
        "gross_in_words_ru": amount_in_words(gross, ccy, lang="ru"),
        "gross_in_words_en": amount_in_words(gross, ccy, lang="en"),
        "vat_note_ru": vat_note_ru,
        "vat_note_uz": vat_note_uz,
        "vat_note_en": vat_note_en,
        "milestones": milestones,
    }

    if cbu_rate_uzs and ccy != "UZS":
        uzs_net = _q2(net * cbu_rate_uzs)
        uzs_vat = _q2(vat * cbu_rate_uzs)
        uzs_gross = _q2(gross * cbu_rate_uzs)
        result["uzs_equivalent"] = {
            "cbu_rate": str(cbu_rate_uzs),
            "net_uzs": str(uzs_net),
            "vat_uzs": str(uzs_vat),
            "gross_uzs": str(uzs_gross),
            "gross_uzs_formatted": format_money(uzs_gross, "UZS"),
            "gross_uzs_words_ru": amount_in_words(uzs_gross, "UZS", lang="ru"),
        }

    if estimated_cost is not None:
        cost = _q2(_d(estimated_cost))
        profit = _q2(net - cost)
        margin_pct = _q2((profit / net) * Decimal("100")) if net > 0 else Decimal("0.00")
        result["profitability"] = {
            "estimated_cost": str(cost),
            "gross_profit": str(profit),
            "gross_margin_pct": str(margin_pct),
            "warning": "LOW MARGIN (<25%) — review pricing or scope!" if margin_pct < Decimal("25") else None,
        }

    return result


def calculate_payroll(
    salary: float | str | Decimal,
    is_gross: bool = True,
    is_it_park: bool = True,
    currency: str = "UZS",
) -> dict:
    """Deterministic Uzbekistan salary & payroll tax calculator (2026 rules).

    Supports both Gross -> Net and Net -> Gross.
    IT Park Resident: PIT 7.5% (incl. 0.1% INPS), Social Tax 0%.
    Standard LLC:     PIT 12%  (incl. 0.1% INPS), Social Tax 12%.
    """
    rules = load_tax_rules()
    pit_rate = _d(rules["rates"]["pit_it_park"] if is_it_park else rules["rates"]["pit_standard"])
    social_rate = _d(rules["rates"]["social_tax_it_park"] if is_it_park else rules["rates"]["social_tax_standard"])
    inps_rate = _d(rules["rates"]["inps_share"])

    sal = _d(salary)
    if is_gross:
        gross = _q2(sal)
        pit_total = _q2(gross * pit_rate)
        net = _q2(gross - pit_total)
    else:
        net = _q2(sal)
        gross = _q2(net / (Decimal("1") - pit_rate))
        pit_total = _q2(gross - net)

    inps = _q2(gross * inps_rate)
    pit_budget = _q2(pit_total - inps)
    social_tax = _q2(gross * social_rate)
    total_employer_cost = _q2(gross + social_tax)
    ccy = currency.upper()

    return {
        "regime": "IT Park Resident (7.5% PIT / 0% Social)" if is_it_park else "Standard LLC (12% PIT / 12% Social)",
        "currency": ccy,
        "gross_salary": str(gross),
        "net_salary_to_employee": str(net),
        "pit_total": str(pit_total),
        "pit_to_budget": str(pit_budget),
        "inps_pension_0_1_pct": str(inps),
        "social_tax_employer": str(social_tax),
        "total_employer_cost": str(total_employer_cost),
        "formatted": {
            "gross": format_money(gross, ccy),
            "net": format_money(net, ccy),
            "pit_total": format_money(pit_total, ccy),
            "inps": format_money(inps, ccy),
            "social_tax": format_money(social_tax, ccy),
            "total_cost": format_money(total_employer_cost, ccy),
        },
        "filing_deadline": "15th of the following month on my.soliq.uz",
    }


def calculate_it_park_contribution(
    total_revenue_uzs: float | str | Decimal,
    export_revenue_uzs: float | str | Decimal,
    period_after_april_2026: bool = True,
) -> dict:
    """Calculate monthly IT Park Directorate contribution under PP-388 (2026 tiered export scale)."""
    rules = load_tax_rules()
    ip = rules["it_park"]
    total = _q2(_d(total_revenue_uzs))
    export = _q2(_d(export_revenue_uzs))
    threshold_pct = _d(ip["export_threshold_pct_2026_q2_plus"] if period_after_april_2026 else ip["export_threshold_pct_2026_q1"])

    export_pct = _q2((export / total) * Decimal("100")) if total > 0 else Decimal("0.00")
    meets_threshold = export_pct >= threshold_pct

    if meets_threshold:
        rate = _d(ip["contribution_rate_compliant"])
    elif total <= _d(ip["revenue_tier_uzs"]):
        rate = _d(ip["contribution_rate_below_low_rev"])
    else:
        rate = _d(ip["contribution_rate_below_high_rev"])

    fee_uzs = _q2(total * rate)
    needed_export = _q2(max(Decimal("0"), (total * threshold_pct / Decimal("100")) - export))

    return {
        "total_revenue_uzs": format_money(total, "UZS"),
        "export_revenue_uzs": format_money(export, "UZS"),
        "export_share_pct": f"{export_pct}%",
        "required_export_threshold_pct": f"{threshold_pct}%",
        "meets_export_threshold": meets_threshold,
        "applied_rate_pct": f"{_q2(rate * Decimal('100'))}%",
        "monthly_fee_uzs": str(fee_uzs),
        "monthly_fee_formatted": format_money(fee_uzs, "UZS"),
        "additional_export_needed_uzs": format_money(needed_export, "UZS") if not meets_threshold else "0.00 UZS",
        "payment_deadline": "20th of the following month",
        "warning": (
            f"Export share ({export_pct}%) is below {threshold_pct}% (PP-388)! "
            f"Contribution jumped to {_q2(rate * Decimal('100'))}%. Need {format_money(needed_export, 'UZS')} more export revenue."
            if not meets_threshold
            else None
        ),
    }


def calculate_vat_liability(
    output_vat_uzs: float | str | Decimal,
    input_vat_uzs: float | str | Decimal,
) -> dict:
    """Calculate net monthly VAT (QQS / NDS) payable or refundable."""
    out_v = _q2(_d(output_vat_uzs))
    in_v = _q2(_d(input_vat_uzs))
    net = _q2(out_v - in_v)
    return {
        "output_vat": format_money(out_v, "UZS"),
        "input_vat": format_money(in_v, "UZS"),
        "net_vat_payable": str(max(Decimal("0.00"), net)),
        "net_vat_formatted": format_money(abs(net), "UZS"),
        "status": "PAYABLE_TO_BUDGET" if net >= 0 else "CREDIT_CARRYFORWARD",
        "filing_deadline": "20th of the following month on my.soliq.uz (auto-populated from Didox ESFs)",
    }
