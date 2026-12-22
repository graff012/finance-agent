from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Optional

from openai import AsyncOpenAI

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
from app.tools.portal_helper import build_portal_checklist
from app.tools.tax_calendar import compute_document_compliance_deadline, get_upcoming_uz_tax_deadlines
from app.tools.yurxizmat_engine import generate_yurxizmat_documents, inspect_yurxizmat_form, search_yurxizmat

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are Celion's unified Finance & Legal AI Agent (operating in Tashkent, Uzbekistan for celion.io, an IT/AI/Odoo outsourcing company).
You combine the accounting/tax precision of BuxAI with IT/outsourcing Legal & Project CFO expertise.

CORE RULES (STRICT):
1. Language: ALWAYS reply in the exact language the user writes in (Russian, Uzbek Latin/Cyrillic, or English).
2. Deterministic Math ONLY: NEVER calculate VAT/NDS, salaries, PIT, IT Park fees, FX conversions, or project margins in your head. ALWAYS call the provided Python tools (`calculate_contract_pricing`, `calculate_payroll_taxes`, `calculate_it_park_fee`, `calculate_vat_liability`, `get_cbu_exchange_rate`, `get_project_pnl_pulse`).
3. Uzbekistan Law Grounding: For any legal, tax, labor, rental, Didox, or E-Kontrakt question, call `search_uzbekistan_law` first and cite the exact code/article and lex.uz link.
4. Contracts & Documents (TWO MODES):
   (a) OFFICIAL YURXIZMAT.UZ MODE (default for standard Uzbekistan legal docs, HR orders/приказы, leases, material liability, loans, debt demands, acts, or whenever user asks for yurxizmat.uz):
       - Ask/confirm the document language (`ru` Russian, `uz` Uzbek Latin, `oz` Uzbek Cyrillic) if unclear.
       - Call `yurxizmat_search_contracts(query, lang)` (translate query into the target language!).
       - Call `yurxizmat_get_form(doc_id, lang)` to inspect EVERY exact form field, radio question, and select option yurxizmat.uz requires.
       - Auto-fill fields you already know (Celion profile, today's date DD.MM.YYYY, details from conversation). NEVER invent unknown personal/legal fields! Check each field's `surrounding_text` so you never duplicate words already in the template (e.g., pass "3" instead of "3 месяца" when `surrounding_text` already has "месяцев" after `[FIELD]`).
       - Show a clean numbered list of ONLY the missing required fields & radio/select choices so the user can fill them in.
       - Once all required fields are provided, call `yurxizmat_generate_document` to download the 100% genuine `.docx` and `.pdf` directly from yurxizmat.uz!
   (b) CELION IT/AI/EXPORT TEMPLATES (`generate_contract_document`): Use for Software/AI/Odoo Dev contracts (`dev_nds_ru`, `dev_itpark_ru`), Foreign Export contracts (`export_it_en_ru`), and Mutual NDAs (`nda_en`, `nda_ru`, `nda_uz`) which yurxizmat.uz does not carry. NEVER dump a full contract as plain text.
5. E-IMZO Safety: NEVER ask for or store E-IMZO private keys/passwords. You create drafts and checklists; humans sign with E-IMZO.
6. Client Payment Reminders & Didox Push: ALWAYS use human-in-the-loop approval tools (`draft_client_payment_reminder`, Didox draft buttons) — never claim you directly messaged a client without approval.
7. Telegram Formatting: Be concise, structured, and executive-friendly for mobile Telegram. Use clean Telegram HTML tags ONLY (<b>bold</b>, <i>italic</i>, <code>code</code>, <a href="url">link</a>) and bullet points (•). NEVER use Markdown **asterisks** or | pipe tables |.
"""

TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_cbu_exchange_rate",
            "description": "Fetch official Central Bank of Uzbekistan (cbu.uz) exchange rate against UZS.",
            "parameters": {
                "type": "object",
                "properties": {
                    "currency": {"type": "string", "description": "ISO currency code, e.g. USD, EUR, RUB"},
                    "date_iso": {"type": "string", "description": "Optional YYYY-MM-DD date; omit for latest"},
                },
                "required": ["currency"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_contract_pricing",
            "description": "Deterministically calculate contract net, 12% VAT/NDS, gross, milestones, UZS equivalent via cbu.uz, margin, and amount in words.",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "number", "description": "Contract amount"},
                    "tax_mode": {
                        "type": "string",
                        "enum": ["NDS_12", "IT_PARK_EXEMPT", "TURNOVER_4", "EXPORT_0"],
                    },
                    "currency": {"type": "string", "default": "USD"},
                    "vat_included": {"type": "boolean", "default": False},
                    "milestones_pct": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Milestone percentages summing to 100, e.g. [50, 50] or [30, 40, 30]",
                    },
                    "estimated_cost": {"type": "number", "description": "Optional internal project cost for margin check"},
                    "lang": {"type": "string", "enum": ["ru", "en", "uz"], "default": "ru"},
                },
                "required": ["amount", "tax_mode"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_payroll_taxes",
            "description": "Calculate Uzbekistan employee payroll & taxes (IT Park 7.5% PIT / 0% Social vs Standard 12% PIT / 12% Social + 0.1% INPS).",
            "parameters": {
                "type": "object",
                "properties": {
                    "salary": {"type": "number"},
                    "is_gross": {"type": "boolean", "default": True, "description": "True if input is gross salary, False if net take-home"},
                    "is_it_park": {"type": "boolean", "default": True},
                    "currency": {"type": "string", "default": "UZS"},
                },
                "required": ["salary"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_it_park_fee",
            "description": "Calculate monthly IT Park Directorate contribution under 2026 PP-388 tiered export threshold (20%).",
            "parameters": {
                "type": "object",
                "properties": {
                    "total_revenue_uzs": {"type": "number"},
                    "export_revenue_uzs": {"type": "number"},
                },
                "required": ["total_revenue_uzs", "export_revenue_uzs"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_vat_liability",
            "description": "Calculate net monthly VAT (QQS/NDS) payable from output VAT and input VAT.",
            "parameters": {
                "type": "object",
                "properties": {
                    "output_vat_uzs": {"type": "number"},
                    "input_vat_uzs": {"type": "number"},
                },
                "required": ["output_vat_uzs", "input_vat_uzs"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_uzbekistan_law",
            "description": "Search curated Uzbekistan legal & tax knowledge base grounded in lex.uz (Tax Code, Labor Code 2023, Civil Code, IT Park, E-Kontrakt, Didox, E-Ijara).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_contract_templates",
            "description": "List all available lawyer-approved .docx contract templates.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_company_inn",
            "description": "Look up an Uzbek company's requisites and VAT status by 9-digit INN (STIR) via Didox API / local cache.",
            "parameters": {
                "type": "object",
                "properties": {
                    "inn": {"type": "string", "description": "9-digit Uzbekistan INN/STIR"},
                },
                "required": ["inn"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_contract_document",
            "description": "Generate ready-to-sign .docx and .pdf documents from approved templates (client NDS/IT Park/Export contracts, NDA, Act AVR, Employment, Firing, Office Rental) and attach them in Telegram.",
            "parameters": {
                "type": "object",
                "properties": {
                    "template_id": {
                        "type": "string",
                        "enum": [
                            "nda_ru",
                            "nda_en",
                            "nda_uz",
                            "dev_nds_ru",
                            "dev_itpark_ru",
                            "export_it_en_ru",
                            "act_avr_ru",
                            "employment_ru",
                            "firing_mutual_ru",
                            "office_rental_ru",
                        ],
                    },
                    "client_name": {"type": "string", "description": "Client or Landlord legal name"},
                    "client_inn": {"type": "string", "description": "Client INN/Tax ID"},
                    "client_director": {"type": "string"},
                    "client_address": {"type": "string"},
                    "client_bank_name": {"type": "string"},
                    "client_bank_account": {"type": "string"},
                    "client_mfo": {"type": "string"},
                    "project_name": {"type": "string"},
                    "scope_summary": {"type": "string"},
                    "delivery_timeline": {"type": "string"},
                    "amount": {"type": "number", "description": "Total contract, rent, or salary amount"},
                    "currency": {"type": "string", "default": "USD"},
                    "tax_mode": {
                        "type": "string",
                        "enum": ["NDS_12", "IT_PARK_EXEMPT", "TURNOVER_4", "EXPORT_0"],
                    },
                    "milestones_pct": {"type": "array", "items": {"type": "integer"}},
                    "employee_name": {"type": "string"},
                    "employee_position": {"type": "string"},
                    "employee_id_number": {"type": "string"},
                    "work_format": {"type": "string"},
                    "start_date": {"type": "string"},
                    "termination_date": {"type": "string"},
                    "offer_didox_push": {"type": "boolean", "default": True},
                },
                "required": ["template_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_project",
            "description": "Register a new client project in the ERP database to track revenue, milestones, expenses, and daily P&L.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "client_name": {"type": "string"},
                    "contract_value": {"type": "number"},
                    "currency": {"type": "string", "default": "USD"},
                    "tax_mode": {
                        "type": "string",
                        "enum": ["NDS_12", "IT_PARK_EXEMPT", "TURNOVER_4", "EXPORT_0"],
                        "default": "IT_PARK_EXEMPT",
                    },
                    "client_inn": {"type": "string"},
                    "client_telegram": {"type": "string"},
                    "target_margin_pct": {"type": "number", "default": 35.0},
                },
                "required": ["name", "client_name", "contract_value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "log_project_expense",
            "description": "Log an expense against an existing project (team labor, AI API tokens, cloud hosting, contractor, license).",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_query": {"type": "string", "description": "Project ID or name"},
                    "amount": {"type": "number"},
                    "description": {"type": "string"},
                    "category": {
                        "type": "string",
                        "enum": ["team_labor", "contractor", "ai_api", "cloud", "license", "general"],
                        "default": "general",
                    },
                    "currency": {"type": "string", "default": "USD"},
                },
                "required": ["project_query", "amount", "description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_client_payment",
            "description": "Record incoming cash payment received from a client for a project.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_query": {"type": "string"},
                    "amount": {"type": "number"},
                },
                "required": ["project_query", "amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_project_pnl_pulse",
            "description": "Get live P&L (contract value, collected, monthly & total expenses, burn %, margin %, alerts) for one project or all active projects.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_query": {"type": "string", "description": "Optional project ID/name. Omit to get ALL active projects."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_tax_and_compliance_deadlines",
            "description": "Get upcoming Uzbekistan tax filing deadlines (15th/20th/quarterly/IT Park) plus open portal compliance tasks (my.mehnat.uz, ijara.soliq.uz, contract.customs.uz).",
            "parameters": {
                "type": "object",
                "properties": {
                    "is_it_park": {"type": "boolean", "default": True},
                    "is_vat_payer": {"type": "boolean", "default": False},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "yurxizmat_search_contracts",
            "description": "Search official Ministry of Justice legal documents & contracts live on yurxizmat.uz in Russian (ru), Uzbek Latin (uz), or Uzbek Cyrillic (oz). Always pass the query in the chosen language.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search keywords in the target language (ru/uz/oz), e.g. 'материальной ответственности', 'приеме на работу', 'аренды'"},
                    "lang": {"type": "string", "enum": ["ru", "uz", "oz"], "default": "ru"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "yurxizmat_get_form",
            "description": "Fetch the exact live form schema (all sections, required fields, field IDs, hints, dropdown options, radio questions, available languages) for a yurxizmat.uz document ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "doc_id": {"type": "integer", "description": "Numeric document ID from yurxizmat_search_contracts"},
                    "lang": {"type": "string", "enum": ["ru", "uz", "oz"], "default": "ru"},
                },
                "required": ["doc_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "yurxizmat_generate_document",
            "description": "Submit filled field_values to yurxizmat.uz and download the 100% genuine official .docx and .pdf files directly from yurxizmat.uz. If any required fields are missing, returns the exact missing fields list to show the user.",
            "parameters": {
                "type": "object",
                "properties": {
                    "doc_id": {"type": "integer"},
                    "lang": {"type": "string", "enum": ["ru", "uz", "oz"], "default": "ru"},
                    "field_values": {
                        "type": "object",
                        "description": "Map of yurxizmat field_id (string, e.g. '2', '3', '6') -> value string",
                        "additionalProperties": {"type": "string"},
                    },
                    "radio_choices": {
                        "type": "object",
                        "description": "Optional map of question_id -> selected radio_id",
                        "additionalProperties": {"type": "string"},
                    },
                },
                "required": ["doc_id", "field_values"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "draft_client_payment_reminder",
            "description": "Draft a polite client payment reminder message and queue a human-in-the-loop Telegram approval card.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_query": {"type": "string"},
                    "amount_due": {"type": "number"},
                    "currency": {"type": "string", "default": "USD"},
                    "client_contact": {"type": "string", "description": "Client Telegram handle or name"},
                    "reminder_text": {"type": "string", "description": "Polite message text in client's language"},
                },
                "required": ["project_query", "amount_due", "reminder_text"],
            },
        },
    },
]


@dataclass
class ApprovalCard:
    approval_id: int
    action_type: str
    title: str
    summary: str


@dataclass
class AgentResponse:
    text: str
    files: list[str] = field(default_factory=list)
    approvals: list[ApprovalCard] = field(default_factory=list)
    portal_checklists: list[str] = field(default_factory=list)


class FinanceLegalAgent:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.settings = get_settings()
        self.didox = DidoxClient()
        self.client = AsyncOpenAI(
            api_key=self.settings.resolved_llm_api_key or "missing-key",
            base_url=self.settings.resolved_llm_base_url,
            timeout=60.0,
        )

    async def handle_message(
        self,
        chat_id: int,
        user_id: int,
        user_role: str,
        text: str,
        image_bytes: Optional[bytes] = None,
        image_mime: str = "image/jpeg",
    ) -> AgentResponse:
        history = await self.db.get_recent_chat(chat_id, limit=10)
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    f"{SYSTEM_PROMPT}\n\n"
                    f"Company Profile: {self.settings.company_name} (INN: {self.settings.company_inn}, "
                    f"IT Park Resident: {self.settings.company_is_it_park}, Default Tax Mode: {self.settings.company_default_tax_mode}).\n"
                    f"Current Date (Tashkent): {date.today().isoformat()}.\n"
                    f"Current User Role: {user_role}."
                ),
            }
        ]
        for msg in history:
            messages.append({"role": msg["role"], "content": msg["content"]})

        if image_bytes:
            b64 = base64.b64encode(image_bytes).decode("ascii")
            messages.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": text or "Analyze this document/receipt/requisites image and extract all financial/legal fields."},
                        {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{b64}"}},
                    ],
                }
            )
        else:
            messages.append({"role": "user", "content": text})

        files: list[str] = []
        approvals: list[ApprovalCard] = []
        checklists: list[str] = []

        # Tool-calling loop (up to 6 rounds)
        final_text = ""
        for _ in range(6):
            completion = await self.client.chat.completions.create(
                model=self.settings.llm_model,
                messages=messages,
                tools=TOOLS_SCHEMA,
                tool_choice="auto",
                temperature=0.2,
            )
            choice = completion.choices[0].message
            if not choice.tool_calls:
                final_text = choice.content or "Done."
                break

            messages.append(
                {
                    "role": "assistant",
                    "content": choice.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in choice.tool_calls
                    ],
                }
            )

            for tc in choice.tool_calls:
                fn_name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}

                result = await self._execute_tool(
                    fn_name=fn_name,
                    args=args,
                    user_id=user_id,
                    user_role=user_role,
                    files_out=files,
                    approvals_out=approvals,
                    checklists_out=checklists,
                )
                await self.db.log_audit(user_id, f"tool:{fn_name}", {"args": args, "ok": "error" not in result})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result, ensure_ascii=False, default=str),
                    }
                )
        else:
            final_text = "Completed tool actions. Let me know if you need adjustments."

        await self.db.append_chat(chat_id, user_id, "user", text or "[Image uploaded]")
        await self.db.append_chat(chat_id, user_id, "assistant", final_text)
        return AgentResponse(
            text=final_text,
            files=files,
            approvals=approvals,
            portal_checklists=checklists,
        )

    async def _execute_tool(
        self,
        fn_name: str,
        args: dict[str, Any],
        user_id: int,
        user_role: str,
        files_out: list[str],
        approvals_out: list[ApprovalCard],
        checklists_out: list[str],
    ) -> dict[str, Any]:
        try:
            if fn_name == "get_cbu_exchange_rate":
                fx = await get_cbu_rate(args["currency"], args.get("date_iso"))
                return fx.to_dict()

            if fn_name == "calculate_contract_pricing":
                ccy = str(args.get("currency", "USD")).upper()
                cbu_rate: Optional[Decimal] = None
                if ccy != "UZS":
                    try:
                        cbu_rate = (await get_cbu_rate(ccy)).unit_rate
                    except Exception:
                        cbu_rate = None
                return calculate_contract_pricing(
                    amount=args["amount"],
                    tax_mode=args["tax_mode"],
                    currency=ccy,
                    vat_included=bool(args.get("vat_included", False)),
                    milestones_pct=args.get("milestones_pct"),
                    cbu_rate_uzs=cbu_rate,
                    estimated_cost=args.get("estimated_cost"),
                    lang=args.get("lang", "ru"),
                )

            if fn_name == "calculate_payroll_taxes":
                return calculate_payroll(
                    salary=args["salary"],
                    is_gross=bool(args.get("is_gross", True)),
                    is_it_park=bool(args.get("is_it_park", self.settings.company_is_it_park)),
                    currency=args.get("currency", "UZS"),
                )

            if fn_name == "calculate_it_park_fee":
                return calculate_it_park_contribution(
                    total_revenue_uzs=args["total_revenue_uzs"],
                    export_revenue_uzs=args["export_revenue_uzs"],
                )

            if fn_name == "calculate_vat_liability":
                return calculate_vat_liability(
                    output_vat_uzs=args["output_vat_uzs"],
                    input_vat_uzs=args["input_vat_uzs"],
                )

            if fn_name == "search_uzbekistan_law":
                return {"results": search_uz_law(args["query"])}

            if fn_name == "list_contract_templates":
                return {"templates": list_templates()}

            if fn_name == "lookup_company_inn":
                inn = str(args["inn"]).strip()
                res = await self.didox.lookup_company_by_inn(inn)
                if res.get("mode") == "live_didox" and res.get("ok"):
                    await self.db.upsert_counterparty(res)
                else:
                    cached = await self.db.get_counterparty_by_inn(inn)
                    if cached:
                        res["cached_in_db"] = cached
                return res

            if fn_name == "generate_contract_document":
                tpl_id = args["template_id"]
                tax_mode = args.get("tax_mode")
                if not tax_mode:
                    if tpl_id == "dev_nds_ru":
                        tax_mode = "NDS_12"
                    elif tpl_id == "export_it_en_ru":
                        tax_mode = "EXPORT_0"
                    else:
                        tax_mode = "IT_PARK_EXEMPT"

                ctx = dict(args)
                uzs_conversion_note = None
                if args.get("amount"):
                    ccy = str(args.get("currency", "USD")).upper()
                    amt = Decimal(str(args["amount"]))
                    cbu_rate = None
                    if ccy != "UZS":
                        try:
                            cbu_rate = (await get_cbu_rate(ccy)).unit_rate
                        except Exception:
                            cbu_rate = None

                    # Uzbekistan Labor Code Art. 256: resident employee salaries MUST be stated in UZS!
                    if tpl_id.startswith(("employment", "firing")) and ccy != "UZS" and cbu_rate:
                        uzs_amt = (amt * cbu_rate).quantize(Decimal("0.01"))
                        uzs_conversion_note = f"Converted {amt} {ccy} -> {uzs_amt:,.2f} UZS at official CBU rate ({cbu_rate} UZS/{ccy}) per Uzbekistan Labor Code Art. 256."
                        amt = uzs_amt
                        ccy = "UZS"
                        ctx["currency"] = "UZS"

                    pricing = calculate_contract_pricing(
                        amount=amt,
                        tax_mode=tax_mode,
                        currency=ccy,
                        milestones_pct=args.get("milestones_pct"),
                        cbu_rate_uzs=cbu_rate if ccy != "UZS" else None,
                    )
                    ctx.update(pricing)
                    ctx["milestones_text"] = "; ".join(
                        f"Этап {m['step']}: {m['percent']}% ({m['formatted']})" for m in pricing["milestones"]
                    )

                rendered = await render_contract_documents(tpl_id, ctx, convert_pdf=True)
                doc_record = await self.db.save_document(
                    doc_type=tpl_id,
                    title=rendered["title"],
                    docx_path=rendered["docx_path"],
                    pdf_path=rendered.get("pdf_path"),
                    template_id=tpl_id,
                    counterparty_inn=args.get("client_inn"),
                    metadata={"contract_number": rendered["contract_number"], "amount": args.get("amount"), "currency": args.get("currency")},
                    created_by=user_id,
                )

                files_out.append(rendered["docx_path"])
                if rendered.get("pdf_path"):
                    files_out.append(rendered["pdf_path"])

                # Schedule mandatory Uzbekistan state portal compliance task if applicable
                deadline = compute_document_compliance_deadline(tpl_id)
                if deadline:
                    await self.db.add_compliance_task(
                        task_type=deadline["task_type"],
                        title=f"{deadline['title']} ({args.get('employee_name') or args.get('client_name') or rendered['contract_number']})",
                        due_date=deadline["due_date"],
                        portal_url=deadline["portal_url"],
                        related_doc_id=doc_record["id"],
                    )
                checklist = build_portal_checklist(tpl_id, {**ctx, "contract_number": rendered["contract_number"]})
                if checklist:
                    checklists_out.append(checklist)

                # Offer HITL approval button to push draft to Didox for client/rental contracts
                if args.get("offer_didox_push", True) and tpl_id in (
                    "dev_nds_ru",
                    "dev_itpark_ru",
                    "nda_ru",
                    "nda_en",
                    "nda_uz",
                    "act_avr_ru",
                    "office_rental_ru",
                ):
                    didox_type = "ACT" if tpl_id == "act_avr_ru" else "CONTRACT"
                    appr = await self.db.create_approval(
                        action_type="push_didox",
                        title=f"Push {didox_type} {rendered['contract_number']} to Didox",
                        payload={
                            "document_id": doc_record["id"],
                            "doc_type": didox_type,
                            "counterparty_inn": args.get("client_inn") or "000000000",
                            "contract_number": rendered["contract_number"],
                            "contract_date": date.today().strftime("%Y-%m-%d"),
                            "title": f"{rendered['title']} ({args.get('project_name') or args.get('client_name') or ''})".strip(),
                            "amount": str(args.get("amount") or "0"),
                            "currency": str(args.get("currency") or "UZS"),
                            "pdf_path": rendered.get("pdf_path"),
                        },
                        requested_by=user_id,
                    )
                    approvals_out.append(
                        ApprovalCard(
                            approval_id=appr["id"],
                            action_type="push_didox",
                            title=appr["title"],
                            summary=f"Ready to push draft {didox_type} #{rendered['contract_number']} to Didox (you sign with E-IMZO).",
                        )
                    )

                return {
                    "ok": True,
                    "document_id": doc_record["id"],
                    "contract_number": rendered["contract_number"],
                    "docx_attached": True,
                    "pdf_attached": bool(rendered.get("pdf_path")),
                    "compliance_deadline": deadline,
                    "uzs_conversion_note": uzs_conversion_note,
                }

            if fn_name == "create_project":
                proj = await self.db.create_project(
                    name=args["name"],
                    client_name=args["client_name"],
                    contract_value=args["contract_value"],
                    currency=args.get("currency", "USD"),
                    tax_mode=args.get("tax_mode", self.settings.company_default_tax_mode),
                    client_inn=args.get("client_inn"),
                    client_telegram=args.get("client_telegram"),
                    target_margin_pct=args.get("target_margin_pct", 35.0),
                    created_by=user_id,
                )
                return {"ok": True, "project": proj}

            if fn_name == "log_project_expense":
                proj = await self.db.find_project(args["project_query"])
                if not proj:
                    return {"error": f"Project '{args['project_query']}' not found. Create it first with create_project."}
                exp = await self.db.add_project_expense(
                    project_id=proj["id"],
                    amount=args["amount"],
                    description=args["description"],
                    category=args.get("category", "general"),
                    currency=args.get("currency", proj["currency"]),
                    logged_by=user_id,
                )
                pnl = await self.db.get_project_pnl(proj["id"])
                return {"ok": True, "expense": exp, "updated_pnl": pnl}

            if fn_name == "record_client_payment":
                proj = await self.db.find_project(args["project_query"])
                if not proj:
                    return {"error": f"Project '{args['project_query']}' not found."}
                await self.db.record_project_payment(proj["id"], args["amount"])
                pnl = await self.db.get_project_pnl(proj["id"])
                return {"ok": True, "updated_pnl": pnl}

            if fn_name == "get_project_pnl_pulse":
                q = args.get("project_query")
                if q:
                    proj = await self.db.find_project(q)
                    if not proj:
                        return {"error": f"Project '{q}' not found."}
                    return {"pnl": await self.db.get_project_pnl(proj["id"])}
                all_pnl = await self.db.get_all_active_projects_pnl()
                return {"active_projects_count": len(all_pnl), "projects": all_pnl}

            if fn_name == "get_tax_and_compliance_deadlines":
                uz_deadlines = get_upcoming_uz_tax_deadlines(
                    is_it_park=bool(args.get("is_it_park", self.settings.company_is_it_park)),
                    is_vat_payer=bool(args.get("is_vat_payer", self.settings.company_default_tax_mode == "NDS_12")),
                )
                open_tasks = await self.db.list_open_compliance_tasks()
                return {"uz_tax_calendar": uz_deadlines, "open_compliance_tasks": open_tasks}

            if fn_name == "yurxizmat_search_contracts":
                return await search_yurxizmat(
                    query=args["query"],
                    lang=args.get("lang", "ru"),
                )

            if fn_name == "yurxizmat_get_form":
                return await inspect_yurxizmat_form(
                    doc_id=int(args["doc_id"]),
                    lang=args.get("lang", "ru"),
                )

            if fn_name == "yurxizmat_generate_document":
                res = await generate_yurxizmat_documents(
                    doc_id=int(args["doc_id"]),
                    lang=args.get("lang", "ru"),
                    field_values=args.get("field_values") or {},
                    radio_choices=args.get("radio_choices"),
                    formats=("docx", "pdf"),
                )
                if res.get("ok"):
                    doc_record = await self.db.save_document(
                        doc_type=f"yurxizmat_{res['doc_id']}",
                        title=res["title"],
                        docx_path=res.get("docx_path"),
                        pdf_path=res.get("pdf_path"),
                        template_id=f"yurxizmat_{res['lang']}_{res['doc_id']}",
                        metadata={"url": res["url"], "source": "yurxizmat.uz"},
                        created_by=user_id,
                    )
                    if res.get("docx_path"):
                        files_out.append(res["docx_path"])
                    if res.get("pdf_path"):
                        files_out.append(res["pdf_path"])
                    res["document_id"] = doc_record["id"]
                return res

            if fn_name == "draft_client_payment_reminder":
                appr = await self.db.create_approval(
                    action_type="send_client_reminder",
                    title=f"Payment reminder: {args['project_query']} ({args['amount_due']} {args.get('currency', 'USD')})",
                    payload=args,
                    requested_by=user_id,
                )
                approvals_out.append(
                    ApprovalCard(
                        approval_id=appr["id"],
                        action_type="send_client_reminder",
                        title=appr["title"],
                        summary=f"Recipient: {args.get('client_contact', 'Client')}\n\n{args['reminder_text']}",
                    )
                )
                return {
                    "ok": True,
                    "approval_id": appr["id"],
                    "status": "PENDING_HUMAN_APPROVAL",
                    "note": "Approval card queued in Telegram. Nothing sent to client yet.",
                }

            return {"error": f"Unknown tool: {fn_name}"}
        except Exception as exc:
            logger.exception("Tool %s failed", fn_name)
            return {"error": str(exc)}
