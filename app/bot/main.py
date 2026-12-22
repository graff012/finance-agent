from __future__ import annotations

import html
import io
import json
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from pypdf import PdfReader

from app.agent.orchestrator import FinanceLegalAgent
from app.config import get_settings
from app.db.database import Database
from app.jobs.daily_pulse import format_daily_pulse, start_scheduler
from app.tools.cbu_fx import get_major_rates
from app.tools.didox_client import DidoxClient
from app.tools.doc_builder import list_templates
from app.tools.tax_calendar import get_upcoming_uz_tax_deadlines

logger = logging.getLogger(__name__)


def _quick_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 Project P&L Pulse", callback_data="quick:pulse"),
                InlineKeyboardButton(text="💱 CBU Rates", callback_data="quick:rates"),
            ],
            [
                InlineKeyboardButton(text="🧾 Tax Deadlines", callback_data="quick:deadlines"),
                InlineKeyboardButton(text="📄 Contract Templates", callback_data="quick:templates"),
            ],
        ]
    )


def _approval_kb(approval_id: int, action_type: str) -> InlineKeyboardMarkup:
    approve_label = "✅ Push Draft to Didox" if action_type == "push_didox" else "✅ Approve Reminder"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=approve_label, callback_data=f"approve:{approval_id}"),
                InlineKeyboardButton(text="❌ Reject", callback_data=f"reject:{approval_id}"),
            ]
        ]
    )


async def _safe_send(message: Message, text: str, reply_markup=None) -> None:
    """Send long Telegram messages cleanly without crashing on length or formatting."""
    chunks = [text[i : i + 3900] for i in range(0, len(text), 3900)] or ["Done."]
    for idx, chunk in enumerate(chunks):
        kb = reply_markup if idx == len(chunks) - 1 else None
        try:
            await message.answer(chunk, parse_mode="HTML", reply_markup=kb)
        except Exception:
            await message.answer(chunk, reply_markup=kb)


def build_router(db: Database, agent: FinanceLegalAgent) -> Router:
    router = Router()
    didox = DidoxClient()
    settings = get_settings()

    @router.message(CommandStart())
    async def cmd_start(message: Message) -> None:
        user = await db.upsert_user(
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            full_name=message.from_user.full_name or "User",
        )
        welcome = (
            f"👋 <b>Celion Finance &amp; Legal AI Agent</b>\n"
            f"Role: <code>{user['role']}</code> | Entity: <b>{html.escape(settings.company_name)}</b>\n\n"
            "I handle Uzbekistan finance, taxes, contracts, Didox drafts, and daily project P&amp;L right inside Telegram:\n"
            "• 📄 <b>Contracts &amp; HR Docs:</b> NDS 12%, IT Park Exempt, Export (E-Kontrakt), NDA, АВР, Hiring/Firing, Office Rental (.docx + .pdf)\n"
            "• 🧮 <b>Taxes &amp; Payroll:</b> Exact Python math for VAT 12%, PIT 7.5%/12%, IT Park 2026 PP-388 fee, CBU rates\n"
            "• ⚖️ <b>Uzbekistan Law (lex.uz):</b> Tax Code, Labor Code 2023, Civil Code, IT Park, Didox, E-Kontrakt\n"
            "• 📊 <b>Project CFO:</b> Track contract value vs. expenses &amp; daily morning P&amp;L alerts\n"
            "• 🧾 <b>Files/Photos:</b> Drop receipt photos, requisites, or PDFs directly in chat!\n\n"
            "Try asking in <b>Russian, Uzbek, or English</b> — or tap a quick action below:"
        )
        await message.answer(welcome, parse_mode="HTML", reply_markup=_quick_menu_kb())

    @router.message(Command("help"))
    async def cmd_help(message: Message) -> None:
        text = (
            "<b>Commands:</b>\n"
            "/pulse — Live Project P&amp;L report\n"
            "/rate — Official CBU.uz exchange rates (USD/EUR/RUB)\n"
            "/deadlines — Uzbekistan tax &amp; portal compliance deadlines\n"
            "/templates — List all 8 lawyer-ready contract templates\n"
            "/reset — Clear chat memory\n\n"
            "<b>Natural language examples (just type or send photo/PDF):</b>\n"
            "• <i>«Сделай договор с НДС 12% для OOO Olcha (ИНН 301234567) на $20,000, проект CRM Bot, оплата 50/50»</i>\n"
            "• <i>«Создай экспортный контракт для Acme Ltd (USA) на $35,000»</i>\n"
            "• <i>«Посчитай зарплату 15 000 000 сум gross для резидента IT Park»</i>\n"
            "• <i>«Создай проект Mediapark ERP на $20,000 и запиши расход $7,000 на команду»</i>\n"
            "• <i>«Подготовь трудовой договор для Алишера Каримова, Senior Python Dev, 20 000 000 сум»</i>\n"
            "• <i>«Какие сроки регистрации увольнения на my.mehnat.uz?»</i>"
        )
        await message.answer(text, parse_mode="HTML")

    @router.message(Command("pulse"))
    async def cmd_pulse(message: Message) -> None:
        text = await format_daily_pulse(db)
        await message.answer(text, parse_mode="HTML")

    @router.message(Command("rate"))
    async def cmd_rate(message: Message) -> None:
        rates = await get_major_rates()
        if not rates:
            await message.answer("Could not reach cbu.uz right now.")
            return
        lines = ["💱 <b>Central Bank of Uzbekistan (cbu.uz) Official Rates:</b>"]
        for r in rates:
            sign = "+" if r.diff > 0 else ""
            lines.append(f"• <b>1 {r.currency}</b> = <code>{r.unit_rate:,.2f} UZS</code> ({sign}{r.diff}) — {r.date}")
        await message.answer("\n".join(lines), parse_mode="HTML")

    @router.message(Command("deadlines"))
    async def cmd_deadlines(message: Message) -> None:
        items = get_upcoming_uz_tax_deadlines(
            is_it_park=settings.company_is_it_park,
            is_vat_payer=(settings.company_default_tax_mode == "NDS_12"),
        )
        open_tasks = await db.list_open_compliance_tasks()
        lines = ["🧾 <b>Uzbekistan Tax &amp; Compliance Calendar:</b>"]
        for d in items:
            lines.append(f"• <b>{d['due_date']}</b> ({d['days_left']}d): {html.escape(d['title'])}\n  Portal: {d['portal']}")
        if open_tasks:
            lines.append("\n📌 <b>Open Document Compliance Tasks:</b>")
            for t in open_tasks:
                lines.append(f"• <b>{t['due_date']}</b>: {html.escape(t['title'])}")
        await message.answer("\n".join(lines), parse_mode="HTML")

    @router.message(Command("templates"))
    async def cmd_templates(message: Message) -> None:
        tpls = list_templates()
        lines = ["📄 <b>Available Contract Templates (.docx + .pdf):</b>"]
        for t in tpls:
            lines.append(f"• <code>{t['id']}</code> — {html.escape(t['title'])}")
        lines.append("\nJust tell me which one you need and the details (client, amount, dates)!")
        await message.answer("\n".join(lines), parse_mode="HTML")

    @router.message(Command("reset"))
    async def cmd_reset(message: Message) -> None:
        await db.clear_chat(message.chat.id)
        await message.answer("🧹 Conversation history cleared.")

    # ---- Quick menu & HITL approval callbacks ----
    @router.callback_query(F.data.startswith("quick:"))
    async def on_quick_action(cb: CallbackQuery) -> None:
        action = cb.data.split(":", 1)[1]
        await cb.answer()
        if not cb.message:
            return
        if action == "pulse":
            await cmd_pulse(cb.message)
        elif action == "rates":
            await cmd_rate(cb.message)
        elif action == "deadlines":
            await cmd_deadlines(cb.message)
        elif action == "templates":
            await cmd_templates(cb.message)

    @router.callback_query(F.data.startswith(("approve:", "reject:")))
    async def on_approval_decision(cb: CallbackQuery) -> None:
        decision, raw_id = cb.data.split(":", 1)
        approval_id = int(raw_id)
        user = await db.upsert_user(
            telegram_id=cb.from_user.id,
            username=cb.from_user.username,
            full_name=cb.from_user.full_name or "User",
        )
        if user["role"] not in ("founder", "finance"):
            await cb.answer("⛔ Only Founders/Finance can approve financial or Didox actions.", show_alert=True)
            return

        appr = await db.get_approval(approval_id)
        if not appr or appr["status"] != "pending":
            await cb.answer("Already resolved.", show_alert=True)
            return

        payload = json.loads(appr["payload_json"])
        if decision == "reject":
            await db.resolve_approval(approval_id, "rejected", cb.from_user.id, "Rejected by user")
            await db.log_audit(cb.from_user.id, "approval:rejected", {"approval_id": approval_id})
            await cb.answer("Rejected")
            if cb.message:
                await cb.message.edit_text(f"❌ <b>Rejected:</b> {html.escape(appr['title'])}", parse_mode="HTML")
            return

        # Approved -> Execute action
        if appr["action_type"] == "push_didox":
            res = await didox.create_draft_document(
                doc_type=payload["doc_type"],
                counterparty_inn=payload["counterparty_inn"],
                contract_number=payload["contract_number"],
                contract_date=payload["contract_date"],
                title=payload["title"],
                amount=payload["amount"],
                currency=payload["currency"],
                pdf_path=payload.get("pdf_path"),
            )
            status_str = "executed" if res.get("ok") else "approved"
            await db.resolve_approval(approval_id, status_str, cb.from_user.id, json.dumps(res, ensure_ascii=False))
            if res.get("ok") and payload.get("document_id"):
                await db.update_document_didox(payload["document_id"], str(res.get("didox_doc_id", "")))
            await db.log_audit(cb.from_user.id, "approval:push_didox", res)
            await cb.answer("Done!")
            if cb.message:
                msg = (
                    f"✅ <b>Approved &amp; Processed:</b> {html.escape(appr['title'])}\n"
                    f"Didox ID: <code>{html.escape(str(res.get('didox_doc_id', 'N/A')))}</code>\n"
                    f"{html.escape(str(res.get('message') or res.get('error') or ''))}"
                )
                await cb.message.edit_text(msg, parse_mode="HTML")

        elif appr["action_type"] == "send_client_reminder":
            await db.resolve_approval(approval_id, "executed", cb.from_user.id, "Approved for client delivery")
            await db.log_audit(cb.from_user.id, "approval:client_reminder", payload)
            await cb.answer("Reminder approved!")
            if cb.message:
                msg = (
                    f"✅ <b>Reminder Approved</b> — ready to forward to <b>{html.escape(str(payload.get('client_contact', 'Client')))}</b>:\n\n"
                    f"<code>{html.escape(str(payload.get('reminder_text', '')))}</code>"
                )
                await cb.message.edit_text(msg, parse_mode="HTML")

    # ---- Natural Language + Photos + PDF Documents ----
    @router.message(F.text | F.photo | F.document)
    async def on_any_message(message: Message, bot: Bot) -> None:
        user = await db.upsert_user(
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            full_name=message.from_user.full_name or "User",
        )
        await bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)

        user_text = message.text or message.caption or ""
        image_bytes: bytes | None = None

        if message.photo:
            photo = message.photo[-1]
            buf = io.BytesIO()
            await bot.download(photo, destination=buf)
            image_bytes = buf.getvalue()
        elif message.document:
            doc = message.document
            fname = (doc.file_name or "").lower()
            if fname.endswith(".pdf"):
                buf = io.BytesIO()
                await bot.download(doc, destination=buf)
                buf.seek(0)
                try:
                    reader = PdfReader(buf)
                    extracted = "\n".join((p.extract_text() or "") for p in reader.pages[:10]).strip()
                    user_text = f"{user_text}\n\n[Extracted text from uploaded PDF '{doc.file_name}']:\n{extracted[:8000]}".strip()
                except Exception as exc:
                    user_text = f"{user_text}\n[Uploaded PDF '{doc.file_name}', text extraction failed: {exc}]".strip()
            elif fname.endswith((".jpg", ".jpeg", ".png", ".webp")):
                buf = io.BytesIO()
                await bot.download(doc, destination=buf)
                image_bytes = buf.getvalue()

        if not user_text and not image_bytes:
            return

        try:
            response = await agent.handle_message(
                chat_id=message.chat.id,
                user_id=user["telegram_id"],
                user_role=user["role"],
                text=user_text,
                image_bytes=image_bytes,
            )
        except Exception as exc:
            logger.exception("Agent error")
            await message.answer(
                f"⚠️ Agent error: {exc}\n\nTip: Instant commands like /pulse, /rate, /deadlines, and /templates always work offline."
            )
            return

        await _safe_send(message, response.text)

        # Send generated .docx / .pdf files
        for fpath in response.files:
            p = Path(fpath)
            if p.exists():
                await message.answer_document(FSInputFile(str(p)))

        # Send Uzbekistan state portal checklists
        for checklist in response.portal_checklists:
            await message.answer(checklist, parse_mode="HTML")

        # Send HITL approval cards
        for appr in response.approvals:
            card = f"🔐 <b>Human Approval Required</b>\n<b>{html.escape(appr.title)}</b>\n\n{html.escape(appr.summary)}"
            await message.answer(card, parse_mode="HTML", reply_markup=_approval_kb(appr.approval_id, appr.action_type))

    return router


async def run_bot() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    settings = get_settings()
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN must be set in .env to run the Telegram bot.")
    db = Database()
    await db.init()

    bot = Bot(token=settings.telegram_bot_token)
    dp = Dispatcher()
    agent = FinanceLegalAgent(db=db)
    dp.include_router(build_router(db=db, agent=agent))

    scheduler = start_scheduler(bot=bot, db=db)
    me = await bot.get_me()
    logger.info("Starting @%s (id=%s) | LLM=%s @ %s", me.username, me.id, settings.llm_model, settings.resolved_llm_base_url)
    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()
