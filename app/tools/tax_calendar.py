from __future__ import annotations

from datetime import date, timedelta
from typing import Optional


def add_working_days(start: date, working_days: int) -> date:
    """Add N Monday–Friday working days (Uzbekistan standard work week)."""
    cur = start
    added = 0
    while added < working_days:
        cur += timedelta(days=1)
        if cur.weekday() < 5:
            added += 1
    return cur


def _next_occurrence_of_day(today: date, day: int) -> date:
    if today.day <= day:
        return date(today.year, today.month, day)
    if today.month == 12:
        return date(today.year + 1, 1, day)
    return date(today.year, today.month + 1, day)


def get_upcoming_uz_tax_deadlines(
    today: Optional[date] = None,
    is_it_park: bool = True,
    is_vat_payer: bool = False,
) -> list[dict]:
    """Return the upcoming mandatory Uzbekistan tax & reporting calendar."""
    ref = today or date.today()
    items: list[dict] = []

    day_15 = _next_occurrence_of_day(ref, 15)
    day_20 = _next_occurrence_of_day(ref, 20)

    pit_label = "PIT 7.5% (IT Park) + INPS 0.1% + Social Tax 0%" if is_it_park else "PIT 12% + INPS 0.1% + Social Tax 12%"
    items.append(
        {
            "due_date": day_15.isoformat(),
            "days_left": (day_15 - ref).days,
            "title": f"Monthly Payroll Tax Report & Payment ({pit_label})",
            "portal": "https://my.soliq.uz",
            "category": "tax_monthly",
        }
    )

    if is_vat_payer:
        items.append(
            {
                "due_date": day_20.isoformat(),
                "days_left": (day_20 - ref).days,
                "title": "Monthly VAT (QQS / NDS 12%) Return & Payment — verify all Didox ESFs by 18th!",
                "portal": "https://my.soliq.uz",
                "category": "tax_monthly",
            }
        )

    if is_it_park:
        items.append(
            {
                "due_date": day_20.isoformat(),
                "days_left": (day_20 - ref).days,
                "title": "IT Park Monthly Directorate Fee (1% if export >=20% under PP-388, else 2-3%)",
                "portal": "https://my.it-park.uz",
                "category": "it_park",
            }
        )

    # Next quarterly deadline: Jan 20, Apr 20, Jul 20, Oct 20
    q_dates = [
        date(ref.year, 1, 20),
        date(ref.year, 4, 20),
        date(ref.year, 7, 20),
        date(ref.year, 10, 20),
        date(ref.year + 1, 1, 20),
    ]
    next_q = next(d for d in q_dates if d >= ref)
    items.append(
        {
            "due_date": next_q.isoformat(),
            "days_left": (next_q - ref).days,
            "title": (
                "IT Park Quarterly Activity Report (revenue, export %, headcount)"
                if is_it_park
                else "Quarterly Corporate Profit Tax (CIT 15%) Calculation & Payment"
            ),
            "portal": "https://my.it-park.uz" if is_it_park else "https://my.soliq.uz",
            "category": "quarterly",
        }
    )

    # Annual March 1
    mar1 = date(ref.year if (ref.month, ref.day) <= (3, 1) else ref.year + 1, 3, 1)
    items.append(
        {
            "due_date": mar1.isoformat(),
            "days_left": (mar1 - ref).days,
            "title": (
                "Annual Financial Statements & Mandatory IT Park Independent Audit Prep"
                if is_it_park
                else "Annual CIT Return & Financial Statements"
            ),
            "portal": "https://my.soliq.uz",
            "category": "annual",
        }
    )

    items.sort(key=lambda x: x["due_date"])
    return items


def compute_document_compliance_deadline(template_id: str, signed_date: Optional[date] = None) -> Optional[dict]:
    """Return mandatory Uzbekistan portal registration deadline triggered by a contract type."""
    ref = signed_date or date.today()
    if template_id.startswith("employment"):
        due = add_working_days(ref, 5)
        return {
            "task_type": "mehnat_5d_hire",
            "title": "Register employment contract in my.mehnat.uz (mandatory within 5 working days)",
            "portal_url": "https://my.mehnat.uz",
            "due_date": due.isoformat(),
        }
    if template_id.startswith("firing"):
        due = add_working_days(ref, 3)
        return {
            "task_type": "mehnat_3d_fire",
            "title": "Register termination & final settlement in my.mehnat.uz (mandatory within 3 working days)",
            "portal_url": "https://my.mehnat.uz",
            "due_date": due.isoformat(),
        }
    if template_id.startswith("office_rental"):
        due = add_working_days(ref, 3)
        return {
            "task_type": "ijara_rent",
            "title": "Register lease agreement in E-Ijara (ijara.soliq.uz) with E-IMZO",
            "portal_url": "https://ijara.soliq.uz",
            "due_date": due.isoformat(),
        }
    if template_id.startswith("export_"):
        due = ref + timedelta(days=180)
        return {
            "task_type": "econtract_180d",
            "title": "Register export contract on contract.customs.uz (E-Kontrakt) & track 180-day currency receipt",
            "portal_url": "https://contract.customs.uz",
            "due_date": due.isoformat(),
        }
    return None
