from __future__ import annotations

import logging
from datetime import date
from zoneinfo import ZoneInfo

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import get_settings
from app.db.database import Database
from app.tools.tax_calendar import get_upcoming_uz_tax_deadlines

logger = logging.getLogger(__name__)


async def format_daily_pulse(db: Database) -> str:
    """Build the daily Project P&L & Compliance digest for Telegram."""
    settings = get_settings()
    projects = await db.get_all_active_projects_pnl()
    overdue = await db.get_overdue_milestones()
    open_tasks = await db.list_open_compliance_tasks()
    tax_deadlines = get_upcoming_uz_tax_deadlines(
        is_it_park=settings.company_is_it_park,
        is_vat_payer=(settings.company_default_tax_mode == "NDS_12"),
    )

    today_str = date.today().strftime("%d %b %Y")
    lines = [f"📊 <b>CELION DAILY FINANCE PULSE — {today_str}</b>\n"]

    if not projects:
        lines.append(
            "No active projects tracked yet.\n"
            "💡 Try telling me: <i>«Создай проект Olcha AI Bot для OOO Olcha на $20,000, без НДС»</i>"
        )
    else:
        for p in projects:
            proj = p["project"]
            ccy = p["currency"]
            icon = {"GREEN": "🟢", "YELLOW": "🟡", "RED": "🔴"}.get(p["health"], "⚪")
            lines.append(
                f"{icon} <b>{proj['name']}</b> ({proj['client_name']})\n"
                f"• Contract: <b>{p['contract_value']:,.2f} {ccy}</b> | Collected: <b>{p['collected_amount']:,.2f} {ccy}</b>\n"
                f"• Spent (this month): <b>{p['spent_this_month']:,.2f} {ccy}</b> | Total spent: <b>{p['total_spent']:,.2f} {ccy}</b> ({p['burn_pct']}%)\n"
                f"• Projected Margin: <b>{p['projected_margin_pct']}%</b> | Profit est: <b>{p['projected_profit']:,.2f} {ccy}</b>"
            )
            if p["alerts"]:
                lines.append("• ⚠️ " + "; ".join(p["alerts"]))
            lines.append("")

    if overdue:
        lines.append("⏳ <b>OVERDUE CLIENT PAYMENTS (Дебиторка):</b>")
        for m in overdue[:5]:
            lines.append(
                f"• {m['project_name']} ({m['client_name']}): <b>{m['amount']:,.2f} {m['currency']}</b> (due {m['due_date']})"
            )
        lines.append("")

    urgent_taxes = [d for d in tax_deadlines if d["days_left"] <= 7]
    if urgent_taxes or open_tasks:
        lines.append("🧾 <b>UPCOMING TAX & PORTAL DEADLINES:</b>")
        for d in urgent_taxes:
            lines.append(f"• [{d['due_date']} — {d['days_left']}d left] {d['title']}")
        for t in open_tasks[:5]:
            lines.append(f"• [{t['due_date']}] {t['title']}")

    return "\n".join(lines).strip()


def start_scheduler(bot: Bot, db: Database) -> AsyncIOScheduler:
    settings = get_settings()
    tz = ZoneInfo(settings.timezone)
    scheduler = AsyncIOScheduler(timezone=tz)

    async def send_daily_pulse() -> None:
        founders = await db.get_founders()
        if not founders:
            return
        text = await format_daily_pulse(db)
        for u in founders:
            try:
                await bot.send_message(chat_id=u["telegram_id"], text=text, parse_mode="HTML")
            except Exception as exc:
                logger.warning("Failed to deliver daily pulse to %s: %s", u["telegram_id"], exc)

    scheduler.add_job(
        send_daily_pulse,
        CronTrigger(hour=settings.daily_pulse_hour, minute=settings.daily_pulse_minute, timezone=tz),
        id="daily_project_pulse",
        replace_existing=True,
    )
    scheduler.start()
    logger.info(
        "Scheduler started: daily pulse at %02d:%02d (%s)",
        settings.daily_pulse_hour,
        settings.daily_pulse_minute,
        settings.timezone,
    )
    return scheduler
