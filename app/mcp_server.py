"""Celion Finance, Legal & Yurxizmat.uz MCP Server.

Supports all three official MCP transports so it plugs directly into:
  - Celion ERP (https://erp.celion.io -> Admin -> People -> MCP Servers) via streamable-http or sse
  - Claude Desktop / Cursor / Antigravity / local agents via stdio

Usage:
  # Local stdio (default)
  .venv/bin/python -m app.mcp_server

  # Remote Streamable HTTP (recommended for erp.celion.io)
  .venv/bin/python -m app.mcp_server --transport streamable-http --host 0.0.0.0 --port 8765

  # Legacy SSE transport
  .venv/bin/python -m app.mcp_server --transport sse --host 0.0.0.0 --port 8765
"""
from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Optional

from mcp.server.mcpserver import MCPServer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse

from app.config import get_settings
from app.db.database import Database
from app.tools.cbu_fx import get_cbu_rate
from app.tools.didox_client import DidoxClient
from app.tools.doc_builder import list_templates, render_contract_documents
from app.tools.finance_calc import (
    calculate_contract_pricing,
    calculate_it_park_contribution,
    calculate_payroll,
    calculate_vat_liability,
)
from app.tools.lex_kb import search_uz_law
from app.tools.tax_calendar import compute_document_compliance_deadline, get_upcoming_uz_tax_deadlines
from app.tools.yurxizmat_engine import (
    build_yurxizmat_formjs_schema,
    generate_yurxizmat_documents,
    inspect_yurxizmat_form,
    search_yurxizmat,
)

INSTRUCTIONS = """Celion Finance, Legal & Yurxizmat.uz MCP Server (Uzbekistan).
Rules:
1. For standard Uzbekistan legal documents (orders, leases, material liability, debt demands, acts), use the live yurxizmat.uz workflow:
   (a) Confirm language: 'ru' (Russian), 'uz' (Uzbek Latin), or 'oz' (Uzbek Cyrillic).
   (b) Call yurxizmat_search_contracts(query, lang) using keywords in that language.
   (c) Call yurxizmat_get_form(doc_id, lang) to inspect every required field, hint, select option, and radio branch.
   (d) Auto-fill known company/date/context values; show ONLY missing required fields to the user (or create a form in ERP).
   (e) Call yurxizmat_generate_document(doc_id, lang, field_values, radio_choices) to download 100% genuine official .docx and .pdf files from yurxizmat.uz.
2. For IT/AI/Odoo software development contracts, Export IT contracts (E-Kontrakt), and Mutual NDAs (EN/RU/UZ), use generate_celion_contract.
3. NEVER do financial or tax math in free text — always call the deterministic Python tools (calculate_contract_pricing, calculate_payroll_taxes, calculate_it_park_fee, calculate_vat_liability, get_cbu_exchange_rate).
4. NEVER store or request E-IMZO private keys; Didox tools create drafts only.
"""

mcp = MCPServer(
    name="celion-finance-legal",
    title="Celion Finance, Legal & Yurxizmat.uz MCP",
    description="Uzbekistan Finance, Tax, Didox, Project P&L, and live Yurxizmat.uz official contract generator MCP server",
    instructions=INSTRUCTIONS,
    version="1.0.0",
)

_db = Database()
_didox = DidoxClient()
_db_ready = False


async def _ensure_db() -> Database:
    global _db_ready
    if not _db_ready:
        await _db.init()
        _db_ready = True
    return _db


def _attach_public_urls(res: dict[str, Any]) -> dict[str, Any]:
    """When MCP_PUBLIC_BASE_URL is configured, include clickable HTTPS download links for ERP users."""
    base = get_settings().mcp_public_base_url.rstrip("/")
    if not base:
        return res
    from pathlib import Path

    if res.get("docx_path"):
        res["docx_download_url"] = f"{base}/files/{Path(res['docx_path']).name}"
    if res.get("pdf_path"):
        res["pdf_download_url"] = f"{base}/files/{Path(res['pdf_path']).name}"
    return res


class _BearerAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        token = get_settings().mcp_auth_token
        if token and request.url.path != "/health":
            auth = request.headers.get("authorization", "")
            query_tok = request.query_params.get("token", "")
            if auth != f"Bearer {token}" and query_tok != token:
                return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return await call_next(request)


# ---------------------------------------------------------------------------
# 1. LIVE YURXIZMAT.UZ OFFICIAL CONTRACT TOOLS
# ---------------------------------------------------------------------------
@mcp.tool()
async def yurxizmat_search_contracts(
    query: str,
    lang: Literal["ru", "uz", "oz"] = "ru",
    limit: int = 10,
) -> dict[str, Any]:
    """Search official Ministry of Justice legal documents live on yurxizmat.uz.

    Pass query keywords in the chosen language ('ru' Russian, 'uz' Uzbek Latin, 'oz' Uzbek Cyrillic).
    """
    return await search_yurxizmat(query=query, lang=lang, limit=limit)


@mcp.tool()
async def yurxizmat_get_form(
    doc_id: int,
    lang: Literal["ru", "uz", "oz"] = "ru",
) -> dict[str, Any]:
    """Fetch the complete live form schema (sections, field IDs, labels, hints, types, required flags, dropdown options, radio questions) for a yurxizmat.uz document."""
    return await inspect_yurxizmat_form(doc_id=doc_id, lang=lang)


@mcp.tool()
async def yurxizmat_get_formjs_schema(
    doc_id: int,
    lang: Literal["ru", "uz", "oz"] = "ru",
    prefilled_values: Optional[dict[str, str]] = None,
    only_missing: bool = False,
) -> dict[str, Any]:
    """Generate a ready-to-render @bpmn-io/form-js JSON schema (schemaVersion 16) for erp.celion.io's Kiruvchilar (/inbox/$id) FormView.

    Pre-fills known fields (e.g. Celion company details/dates) and uses keys ('f_<id>', 'q_<qid>')
    that can be passed straight into yurxizmat_generate_document once the user submits the form.
    """
    return await build_yurxizmat_formjs_schema(
        doc_id=doc_id,
        lang=lang,
        prefilled_values=prefilled_values,
        only_missing=only_missing,
    )


@mcp.tool()
async def yurxizmat_generate_document(
    doc_id: int,
    field_values: dict[str, str],
    lang: Literal["ru", "uz", "oz"] = "ru",
    radio_choices: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    """Submit filled fields to yurxizmat.uz and download 100% genuine official .docx and .pdf files.

    If any required fields are missing, returns status='MISSING_REQUIRED_FIELDS' with the exact missing fields to show the user.
    """
    res = await generate_yurxizmat_documents(
        doc_id=doc_id,
        lang=lang,
        field_values=field_values,
        radio_choices=radio_choices,
        formats=("docx", "pdf"),
    )
    if res.get("ok"):
        db = await _ensure_db()
        doc_rec = await db.save_document(
            doc_type=f"yurxizmat_{doc_id}",
            title=res["title"],
            docx_path=res.get("docx_path"),
            pdf_path=res.get("pdf_path"),
            template_id=f"yurxizmat_{lang}_{doc_id}",
            metadata={"source": "yurxizmat.uz", "url": res["url"]},
        )
        res["document_id"] = doc_rec["id"]
    return _attach_public_urls(res)


# ---------------------------------------------------------------------------
# 2. CELION IT / AI / EXPORT / NDA / HR CONTRACT TOOLS
# ---------------------------------------------------------------------------
@mcp.tool()
async def list_celion_templates() -> dict[str, Any]:
    """List all 10 Celion legal templates (EN/RU/UZ NDAs, NDS 12% & IT Park Dev contracts, Export E-Kontrakt, AVR, Labor Code 2023 Employment/Firing, Office Rental)."""
    return {"templates": list_templates()}


@mcp.tool()
async def generate_celion_contract(
    template_id: Literal[
        "nda_en",
        "nda_ru",
        "nda_uz",
        "dev_nds_ru",
        "dev_itpark_ru",
        "export_it_en_ru",
        "act_avr_ru",
        "employment_ru",
        "firing_mutual_ru",
        "office_rental_ru",
    ],
    client_name: Optional[str] = None,
    client_inn: Optional[str] = None,
    client_director: Optional[str] = None,
    client_address: Optional[str] = None,
    project_name: Optional[str] = None,
    scope_summary: Optional[str] = None,
    delivery_timeline: Optional[str] = None,
    amount: Optional[float] = None,
    currency: str = "USD",
    tax_mode: Optional[Literal["NDS_12", "IT_PARK_EXEMPT", "TURNOVER_4", "EXPORT_0"]] = None,
    milestones_pct: Optional[list[int]] = None,
    employee_name: Optional[str] = None,
    employee_position: Optional[str] = None,
    employee_id_number: Optional[str] = None,
    work_format: Optional[str] = None,
    start_date: Optional[str] = None,
    termination_date: Optional[str] = None,
) -> dict[str, Any]:
    """Generate .docx and .pdf contracts from Celion's verified IT/AI/Export/HR templates.

    Automatically converts USD/EUR salaries to UZS via cbu.uz for local Uzbekistan employment contracts (Labor Code Art. 256).
    """
    resolved_tax = tax_mode or (
        "NDS_12" if template_id == "dev_nds_ru" else ("EXPORT_0" if template_id == "export_it_en_ru" else "IT_PARK_EXEMPT")
    )
    ctx: dict[str, Any] = {
        "client_name": client_name,
        "client_inn": client_inn,
        "client_director": client_director,
        "client_address": client_address,
        "project_name": project_name,
        "scope_summary": scope_summary,
        "delivery_timeline": delivery_timeline,
        "employee_name": employee_name,
        "employee_position": employee_position,
        "employee_id_number": employee_id_number,
        "work_format": work_format,
        "start_date": start_date,
        "termination_date": termination_date,
    }
    uzs_note = None
    if amount is not None:
        ccy = currency.upper()
        amt = Decimal(str(amount))
        cbu_rate = None
        if ccy != "UZS":
            try:
                cbu_rate = (await get_cbu_rate(ccy)).unit_rate
            except Exception:
                cbu_rate = None
        if template_id.startswith(("employment", "firing")) and ccy != "UZS" and cbu_rate:
            uzs_amt = (amt * cbu_rate).quantize(Decimal("0.01"))
            uzs_note = f"Converted {amt} {ccy} -> {uzs_amt:,.2f} UZS at CBU rate {cbu_rate} per Labor Code Art. 256."
            amt = uzs_amt
            ccy = "UZS"
        pricing = calculate_contract_pricing(
            amount=amt,
            tax_mode=resolved_tax,
            currency=ccy,
            milestones_pct=milestones_pct,
            cbu_rate_uzs=cbu_rate if ccy != "UZS" else None,
        )
        ctx.update(pricing)
        ctx["milestones_text"] = "; ".join(f"Этап {m['step']}: {m['percent']}% ({m['formatted']})" for m in pricing["milestones"])

    rendered = await render_contract_documents(template_id, ctx, convert_pdf=True)
    db = await _ensure_db()
    doc_rec = await db.save_document(
        doc_type=template_id,
        title=rendered["title"],
        docx_path=rendered["docx_path"],
        pdf_path=rendered.get("pdf_path"),
        template_id=template_id,
        counterparty_inn=client_inn,
    )
    deadline = compute_document_compliance_deadline(template_id)
    if deadline:
        await db.add_compliance_task(
            task_type=deadline["task_type"],
            title=deadline["title"],
            due_date=deadline["due_date"],
            portal_url=deadline["portal_url"],
            related_doc_id=doc_rec["id"],
        )
    return _attach_public_urls(
        {
            "ok": True,
            "document_id": doc_rec["id"],
            **rendered,
            "compliance_deadline": deadline,
            "uzs_conversion_note": uzs_note,
        }
    )


# ---------------------------------------------------------------------------
# 3. DETERMINISTIC UZBEKISTAN TAX, PAYROLL, FX & LAW TOOLS
# ---------------------------------------------------------------------------
@mcp.tool()
async def get_cbu_exchange_rate(currency: str = "USD", date_iso: Optional[str] = None) -> dict[str, Any]:
    """Fetch official Central Bank of Uzbekistan (cbu.uz) exchange rate against UZS."""
    return (await get_cbu_rate(currency, date_iso)).to_dict()


@mcp.tool()
async def calculate_uz_contract_pricing(
    amount: float,
    tax_mode: Literal["NDS_12", "IT_PARK_EXEMPT", "TURNOVER_4", "EXPORT_0"] = "IT_PARK_EXEMPT",
    currency: str = "USD",
    vat_included: bool = False,
    milestones_pct: Optional[list[int]] = None,
    estimated_cost: Optional[float] = None,
    lang: Literal["ru", "en", "uz"] = "ru",
) -> dict[str, Any]:
    """Deterministically calculate contract net, 12% VAT/NDS, gross, milestones, CBU UZS equivalent, margin, and amount in words."""
    ccy = currency.upper()
    cbu_rate = (await get_cbu_rate(ccy)).unit_rate if ccy != "UZS" else None
    return calculate_contract_pricing(
        amount=amount,
        tax_mode=tax_mode,
        currency=ccy,
        vat_included=vat_included,
        milestones_pct=milestones_pct,
        cbu_rate_uzs=cbu_rate,
        estimated_cost=estimated_cost,
        lang=lang,
    )


@mcp.tool()
async def calculate_uz_payroll_taxes(
    salary: float,
    is_gross: bool = True,
    is_it_park: bool = True,
    currency: str = "UZS",
) -> dict[str, Any]:
    """Calculate Uzbekistan salary & payroll taxes (IT Park 7.5% PIT / 0% Social vs Standard 12% PIT / 12% Social + 0.1% INPS)."""
    return calculate_payroll(salary=salary, is_gross=is_gross, is_it_park=is_it_park, currency=currency)


@mcp.tool()
async def calculate_it_park_fee(total_revenue_uzs: float, export_revenue_uzs: float) -> dict[str, Any]:
    """Calculate monthly IT Park Directorate contribution under 2026 PP-388 (20% export threshold)."""
    return calculate_it_park_contribution(total_revenue_uzs=total_revenue_uzs, export_revenue_uzs=export_revenue_uzs)


@mcp.tool()
async def calculate_vat_payable(output_vat_uzs: float, input_vat_uzs: float) -> dict[str, Any]:
    """Calculate net monthly VAT (QQS / NDS) payable or carryforward."""
    return calculate_vat_liability(output_vat_uzs=output_vat_uzs, input_vat_uzs=input_vat_uzs)


@mcp.tool()
async def search_uzbekistan_law(query: str) -> dict[str, Any]:
    """Search curated Uzbekistan legal & tax knowledge base grounded in lex.uz."""
    return {"results": search_uz_law(query)}


@mcp.tool()
async def get_uz_tax_deadlines(is_it_park: bool = True, is_vat_payer: bool = False) -> dict[str, Any]:
    """Return upcoming Uzbekistan tax deadlines (15th/20th/quarterly/annual) and open portal compliance tasks."""
    db = await _ensure_db()
    return {
        "tax_calendar": get_upcoming_uz_tax_deadlines(is_it_park=is_it_park, is_vat_payer=is_vat_payer),
        "open_compliance_tasks": await db.list_open_compliance_tasks(),
    }


# ---------------------------------------------------------------------------
# 4. DIDOX & PROJECT CFO TOOLS
# ---------------------------------------------------------------------------
@mcp.tool()
async def lookup_company_inn(inn: str) -> dict[str, Any]:
    """Look up Uzbek company requisites & VAT status by 9-digit INN (STIR) via Didox Partner API."""
    return await _didox.lookup_company_by_inn(inn)


@mcp.tool()
async def create_didox_draft(
    doc_type: Literal["CONTRACT", "ESF", "ACT", "TTN"],
    counterparty_inn: str,
    contract_number: str,
    title: str,
    amount: str,
    currency: str = "UZS",
    pdf_path: Optional[str] = None,
) -> dict[str, Any]:
    """Create a DRAFT document in Didox (never signs with E-IMZO; human signs on didox.uz)."""
    return await _didox.create_draft_document(
        doc_type=doc_type,
        counterparty_inn=counterparty_inn,
        contract_number=contract_number,
        contract_date=date.today().isoformat(),
        title=title,
        amount=amount,
        currency=currency,
        pdf_path=pdf_path,
    )


@mcp.tool()
async def get_project_pnl(project_query: Optional[str] = None) -> dict[str, Any]:
    """Get live project P&L (contract value, collected, monthly/total expenses, burn %, margin %, alerts)."""
    db = await _ensure_db()
    if project_query:
        proj = await db.find_project(project_query)
        if not proj:
            return {"error": f"Project '{project_query}' not found."}
        return {"pnl": await db.get_project_pnl(proj["id"])}
    return {"projects": await db.get_all_active_projects_pnl()}


@mcp.tool()
async def create_project(
    name: str,
    client_name: str,
    contract_value: float,
    currency: str = "USD",
    tax_mode: str = "IT_PARK_EXEMPT",
    client_inn: Optional[str] = None,
) -> dict[str, Any]:
    """Register a new client project for live P&L and expense tracking."""
    db = await _ensure_db()
    return await db.create_project(
        name=name,
        client_name=client_name,
        contract_value=contract_value,
        currency=currency,
        tax_mode=tax_mode,
        client_inn=client_inn,
    )


@mcp.tool()
async def log_project_expense(
    project_query: str,
    amount: float,
    description: str,
    category: Literal["team_labor", "contractor", "ai_api", "cloud", "license", "general"] = "general",
    currency: str = "USD",
) -> dict[str, Any]:
    """Log an expense against a project and return updated P&L."""
    db = await _ensure_db()
    proj = await db.find_project(project_query)
    if not proj:
        return {"error": f"Project '{project_query}' not found."}
    exp = await db.add_project_expense(proj["id"], amount, description, category=category, currency=currency)
    return {"ok": True, "expense": exp, "updated_pnl": await db.get_project_pnl(proj["id"])}


# ---------------------------------------------------------------------------
# HTTP Routes (Health + Generated File Downloads for remote ERP / HTTP mode)
# ---------------------------------------------------------------------------
@mcp.custom_route("/health", methods=["GET"])
async def health_check(_request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, "service": "celion-finance-legal-mcp", "version": "1.0.0"})


@mcp.custom_route("/files/{filename}", methods=["GET"])
async def download_generated_file(request: Request):
    filename = request.path_params["filename"]
    # Strict path traversal protection
    if "/" in filename or "\\" in filename or ".." in filename:
        return JSONResponse({"error": "Invalid filename"}, status_code=400)
    target = get_settings().resolved_generated_dir / filename
    if not target.exists() or not target.is_file():
        return JSONResponse({"error": "File not found"}, status_code=404)
    return FileResponse(str(target), filename=filename)


def main() -> None:
    parser = argparse.ArgumentParser(description="Celion Finance, Legal & Yurxizmat.uz MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http", "sse"],
        default="stdio",
        help="MCP transport protocol (default: stdio; use streamable-http for erp.celion.io)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for HTTP/SSE transport")
    parser.add_argument("--port", type=int, default=8765, help="Bind port for HTTP/SSE transport")
    args = parser.parse_args()

    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        import uvicorn

        app = mcp.streamable_http_app() if args.transport == "streamable-http" else mcp.sse_app()
        if get_settings().mcp_auth_token:
            app.add_middleware(_BearerAuthMiddleware)
        uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
