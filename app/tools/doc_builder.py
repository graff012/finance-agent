from __future__ import annotations

import asyncio
import json
import re
import shutil
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from docxtpl import DocxTemplate

from app.config import get_settings


def list_templates() -> list[dict]:
    manifest_path = get_settings().templates_dir / "manifest.json"
    if not manifest_path.exists():
        return []
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    return data.get("templates", [])


def get_template_meta(template_id: str) -> Optional[dict]:
    for t in list_templates():
        if t["id"] == template_id:
            return t
    return None


def _safe_slug(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ_-]+", "_", text).strip("_")
    return cleaned[:40] or "doc"


async def render_contract_documents(
    template_id: str,
    context: dict[str, Any],
    convert_pdf: bool = True,
) -> dict[str, Any]:
    """Render a lawyer-approved .docx template via docxtpl and optionally convert to PDF via LibreOffice."""
    settings = get_settings()
    meta = get_template_meta(template_id)
    if not meta:
        available = [t["id"] for t in list_templates()]
        raise ValueError(f"Unknown template_id '{template_id}'. Available: {available}")

    template_path = settings.templates_dir / meta["path"]
    if not template_path.exists():
        raise FileNotFoundError(f"Template file missing: {template_path}")

    out_dir = settings.resolved_generated_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    # Merge company defaults with provided variables so no placeholder is ever blank
    full_ctx: dict[str, Any] = {
        "contract_number": f"CL-{datetime.now().strftime('%Y%m%d-%H%M')}",
        "contract_date": date.today().strftime("%d.%m.%Y"),
        "company_name": settings.company_name,
        "company_inn": settings.company_inn,
        "company_mfo": settings.company_mfo,
        "company_bank_name": settings.company_bank_name,
        "company_bank_account": settings.company_bank_account,
        "company_address": settings.company_address,
        "company_director": settings.company_director,
        "company_oked": settings.company_oked,
        "client_name": "OOO «КЛИЕНТ»",
        "client_inn": "000000000",
        "client_mfo": "00000",
        "client_bank_name": "Банк клиента",
        "client_bank_account": "—",
        "client_address": "г. Ташкент",
        "client_director": "Директор",
        "project_name": "IT Проект",
        "scope_summary": "Разработка и внедрение программного обеспечения согласно ТЗ",
        "delivery_timeline": "60 календарных дней с даты получения предоплаты",
        "currency": "USD",
        "net_formatted": "0.00 USD",
        "vat_formatted": "0.00 USD",
        "gross_formatted": "0.00 USD",
        "gross_in_words_ru": "Ноль",
        "gross_in_words_en": "Zero",
        "vat_note_ru": "без НДС",
        "milestones_text": "50% предоплата, 50% после подписания АВР",
        "employee_name": "Ф.И.О. сотрудника",
        "employee_id_number": "—",
        "employee_address": "г. Ташкент",
        "employee_position": "Software Engineer",
        "work_format": "Гибридный / дистанционный",
        "start_date": date.today().strftime("%d.%m.%Y"),
        "probation_period": "3 месяца",
        "contract_term": "На неопределенный срок",
        "termination_date": date.today().strftime("%d.%m.%Y"),
    }
    for k, v in context.items():
        if v is not None and v != "":
            full_ctx[k] = v

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    label = _safe_slug(str(full_ctx.get("project_name") or full_ctx.get("employee_name") or template_id))
    base_name = f"{template_id}_{label}_{stamp}"
    docx_path = out_dir / f"{base_name}.docx"

    tpl = DocxTemplate(str(template_path))
    tpl.render(full_ctx)
    tpl.save(str(docx_path))

    pdf_path: Optional[Path] = None
    if convert_pdf and shutil.which("soffice"):
        proc = await asyncio.create_subprocess_exec(
            "soffice",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out_dir),
            str(docx_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
        candidate = out_dir / f"{base_name}.pdf"
        if candidate.exists():
            pdf_path = candidate

    return {
        "template_id": template_id,
        "title": meta["title"],
        "contract_number": full_ctx["contract_number"],
        "docx_path": str(docx_path),
        "pdf_path": str(pdf_path) if pdf_path else None,
    }
