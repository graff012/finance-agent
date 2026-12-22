from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, AsyncIterator, Optional

import aiosqlite

from app.config import get_settings

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    telegram_id INTEGER PRIMARY KEY,
    username TEXT,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'pm', -- founder | finance | pm | hr | employee
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS counterparties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inn TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    is_vat_payer INTEGER DEFAULT 0,
    vat_reg_code TEXT,
    mfo TEXT,
    bank_name TEXT,
    bank_account TEXT,
    director TEXT,
    address TEXT,
    phone TEXT,
    telegram_handle TEXT,
    telegram_chat_id INTEGER,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    client_name TEXT NOT NULL,
    client_inn TEXT,
    client_telegram TEXT,
    tax_mode TEXT NOT NULL DEFAULT 'IT_PARK_EXEMPT', -- NDS_12 | IT_PARK_EXEMPT | EXPORT_0 | TURNOVER_4
    currency TEXT NOT NULL DEFAULT 'USD',
    contract_value REAL NOT NULL,
    collected_amount REAL NOT NULL DEFAULT 0,
    target_margin_pct REAL NOT NULL DEFAULT 35.0,
    status TEXT NOT NULL DEFAULT 'active', -- active | completed | paused
    econtract_idn TEXT,
    created_by INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS project_milestones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    amount REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    due_date TEXT NOT NULL, -- YYYY-MM-DD
    status TEXT NOT NULL DEFAULT 'planned', -- planned | invoiced | paid | overdue
    paid_at TEXT,
    didox_doc_id TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS project_expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    category TEXT NOT NULL DEFAULT 'general', -- team_labor | contractor | ai_api | cloud | license | general
    description TEXT NOT NULL,
    amount REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    expense_date TEXT NOT NULL, -- YYYY-MM-DD
    logged_by INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_type TEXT NOT NULL,
    template_id TEXT,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    counterparty_inn TEXT,
    title TEXT NOT NULL,
    docx_path TEXT,
    pdf_path TEXT,
    didox_doc_id TEXT,
    status TEXT NOT NULL DEFAULT 'draft', -- draft | approved | pushed_didox | signed
    metadata_json TEXT,
    created_by INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS approval_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action_type TEXT NOT NULL, -- push_didox | send_client_reminder | mark_paid
    title TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    requested_by INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', -- pending | approved | rejected | executed
    decided_by INTEGER,
    decided_at TEXT,
    result_text TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS compliance_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_type TEXT NOT NULL, -- tax_15 | tax_20 | itpark_quarter | mehnat_5d_hire | mehnat_3d_fire | ijara_rent | econtract_180d
    title TEXT NOT NULL,
    portal_url TEXT,
    due_date TEXT NOT NULL, -- YYYY-MM-DD
    status TEXT NOT NULL DEFAULT 'open', -- open | done
    related_doc_id INTEGER,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL, -- user | assistant
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    details_json TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class Database:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or get_settings().resolved_db_path

    async def init(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(SCHEMA_SQL)
            await db.commit()

    @asynccontextmanager
    async def _connect(self) -> AsyncIterator[aiosqlite.Connection]:
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            yield conn

    # ---- Users & RBAC ----
    async def upsert_user(self, telegram_id: int, username: Optional[str], full_name: str) -> dict:
        settings = get_settings()
        async with self._connect() as db:
            cur = await db.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            existing = await cur.fetchone()
            if existing:
                await db.execute(
                    "UPDATE users SET username = ?, full_name = ? WHERE telegram_id = ?",
                    (username, full_name, telegram_id),
                )
                await db.commit()
                return dict(existing)

            # Determine initial role: configured founder, or first-ever user becomes founder
            count_cur = await db.execute("SELECT COUNT(*) AS cnt FROM users")
            user_count = (await count_cur.fetchone())["cnt"]
            role = "founder" if (telegram_id in settings.founder_ids or user_count == 0) else "pm"

            await db.execute(
                "INSERT INTO users (telegram_id, username, full_name, role) VALUES (?, ?, ?, ?)",
                (telegram_id, username, full_name, role),
            )
            await db.commit()
            cur = await db.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            return dict(await cur.fetchone())

    async def get_founders(self) -> list[dict]:
        async with self._connect() as db:
            cur = await db.execute("SELECT * FROM users WHERE role IN ('founder', 'finance')")
            return [dict(r) for r in await cur.fetchall()]

    async def set_user_role(self, telegram_id: int, role: str) -> None:
        async with self._connect() as db:
            await db.execute("UPDATE users SET role = ? WHERE telegram_id = ?", (role, telegram_id))
            await db.commit()

    # ---- Counterparties ----
    async def upsert_counterparty(self, data: dict[str, Any]) -> dict:
        async with self._connect() as db:
            await db.execute(
                """
                INSERT INTO counterparties (inn, name, is_vat_payer, vat_reg_code, mfo, bank_name,
                    bank_account, director, address, phone, telegram_handle)
                VALUES (:inn, :name, :is_vat_payer, :vat_reg_code, :mfo, :bank_name,
                    :bank_account, :director, :address, :phone, :telegram_handle)
                ON CONFLICT(inn) DO UPDATE SET
                    name=excluded.name,
                    is_vat_payer=excluded.is_vat_payer,
                    vat_reg_code=excluded.vat_reg_code,
                    mfo=excluded.mfo,
                    bank_name=excluded.bank_name,
                    bank_account=excluded.bank_account,
                    director=excluded.director,
                    address=excluded.address,
                    phone=COALESCE(excluded.phone, counterparties.phone),
                    telegram_handle=COALESCE(excluded.telegram_handle, counterparties.telegram_handle),
                    updated_at=datetime('now')
                """,
                {
                    "inn": str(data["inn"]).strip(),
                    "name": data.get("name", "Unknown Company"),
                    "is_vat_payer": 1 if data.get("is_vat_payer") else 0,
                    "vat_reg_code": data.get("vat_reg_code"),
                    "mfo": data.get("mfo"),
                    "bank_name": data.get("bank_name"),
                    "bank_account": data.get("bank_account"),
                    "director": data.get("director"),
                    "address": data.get("address"),
                    "phone": data.get("phone"),
                    "telegram_handle": data.get("telegram_handle"),
                },
            )
            await db.commit()
            cur = await db.execute("SELECT * FROM counterparties WHERE inn = ?", (str(data["inn"]).strip(),))
            return dict(await cur.fetchone())

    async def get_counterparty_by_inn(self, inn: str) -> Optional[dict]:
        async with self._connect() as db:
            cur = await db.execute("SELECT * FROM counterparties WHERE inn = ?", (inn.strip(),))
            row = await cur.fetchone()
            return dict(row) if row else None

    # ---- Projects & P&L ----
    async def create_project(
        self,
        name: str,
        client_name: str,
        contract_value: float,
        currency: str = "USD",
        tax_mode: str = "IT_PARK_EXEMPT",
        client_inn: Optional[str] = None,
        client_telegram: Optional[str] = None,
        target_margin_pct: float = 35.0,
        created_by: Optional[int] = None,
    ) -> dict:
        async with self._connect() as db:
            cur = await db.execute(
                """
                INSERT INTO projects (name, client_name, client_inn, client_telegram,
                    tax_mode, currency, contract_value, target_margin_pct, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name.strip(),
                    client_name.strip(),
                    client_inn,
                    client_telegram,
                    tax_mode,
                    currency.upper(),
                    float(contract_value),
                    float(target_margin_pct),
                    created_by,
                ),
            )
            await db.commit()
            project_id = cur.lastrowid
            cur2 = await db.execute("SELECT * FROM projects WHERE id = ?", (project_id,))
            return dict(await cur2.fetchone())

    async def find_project(self, query: str | int) -> Optional[dict]:
        async with self._connect() as db:
            if isinstance(query, int) or str(query).isdigit():
                cur = await db.execute("SELECT * FROM projects WHERE id = ?", (int(query),))
                row = await cur.fetchone()
                if row:
                    return dict(row)
            cur = await db.execute(
                "SELECT * FROM projects WHERE lower(name) LIKE ? OR lower(client_name) LIKE ? ORDER BY id DESC LIMIT 1",
                (f"%{str(query).lower()}%", f"%{str(query).lower()}%"),
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def add_project_expense(
        self,
        project_id: int,
        amount: float,
        description: str,
        category: str = "general",
        currency: str = "USD",
        expense_date: Optional[str] = None,
        logged_by: Optional[int] = None,
    ) -> dict:
        exp_date = expense_date or date.today().isoformat()
        async with self._connect() as db:
            cur = await db.execute(
                """
                INSERT INTO project_expenses (project_id, category, description, amount, currency, expense_date, logged_by)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (project_id, category, description, float(amount), currency.upper(), exp_date, logged_by),
            )
            await db.commit()
            row = await (await db.execute("SELECT * FROM project_expenses WHERE id = ?", (cur.lastrowid,))).fetchone()
            return dict(row)

    async def record_project_payment(self, project_id: int, amount: float) -> dict:
        async with self._connect() as db:
            await db.execute(
                "UPDATE projects SET collected_amount = collected_amount + ? WHERE id = ?",
                (float(amount), project_id),
            )
            await db.commit()
            row = await (await db.execute("SELECT * FROM projects WHERE id = ?", (project_id,))).fetchone()
            return dict(row)

    async def add_milestone(
        self,
        project_id: int,
        title: str,
        amount: float,
        due_date: str,
        currency: str = "USD",
    ) -> dict:
        async with self._connect() as db:
            cur = await db.execute(
                """
                INSERT INTO project_milestones (project_id, title, amount, currency, due_date)
                VALUES (?, ?, ?, ?, ?)
                """,
                (project_id, title, float(amount), currency.upper(), due_date),
            )
            await db.commit()
            row = await (await db.execute("SELECT * FROM project_milestones WHERE id = ?", (cur.lastrowid,))).fetchone()
            return dict(row)

    async def get_project_pnl(self, project_id: int) -> Optional[dict]:
        today = date.today()
        month_prefix = today.strftime("%Y-%m")
        async with self._connect() as db:
            proj_row = await (await db.execute("SELECT * FROM projects WHERE id = ?", (project_id,))).fetchone()
            if not proj_row:
                return None
            proj = dict(proj_row)

            exp_rows = await (
                await db.execute("SELECT * FROM project_expenses WHERE project_id = ? ORDER BY expense_date DESC", (project_id,))
            ).fetchall()
            expenses = [dict(r) for r in exp_rows]

            ms_rows = await (
                await db.execute("SELECT * FROM project_milestones WHERE project_id = ? ORDER BY due_date ASC", (project_id,))
            ).fetchall()
            milestones = [dict(r) for r in ms_rows]

        total_spent = sum(Decimal(str(e["amount"])) for e in expenses)
        month_spent = sum(
            Decimal(str(e["amount"])) for e in expenses if str(e["expense_date"]).startswith(month_prefix)
        )
        contract_val = Decimal(str(proj["contract_value"]))
        collected = Decimal(str(proj["collected_amount"]))
        remaining_to_collect = max(Decimal("0"), contract_val - collected)
        net_profit_est = contract_val - total_spent
        cash_position = collected - total_spent
        burn_pct = (total_spent / contract_val * Decimal("100")) if contract_val > 0 else Decimal("0")
        margin_pct = (net_profit_est / contract_val * Decimal("100")) if contract_val > 0 else Decimal("0")

        by_category: dict[str, float] = {}
        for e in expenses:
            cat = e["category"]
            by_category[cat] = round(by_category.get(cat, 0.0) + float(e["amount"]), 2)

        overdue_ms = [
            m for m in milestones if m["status"] != "paid" and m["due_date"] < today.isoformat()
        ]
        upcoming_ms = [
            m for m in milestones if m["status"] != "paid" and m["due_date"] >= today.isoformat()
        ]

        health = "GREEN"
        alerts: list[str] = []
        if margin_pct < Decimal("20") or burn_pct > Decimal("80"):
            health = "RED"
            alerts.append(f"High burn ({burn_pct:.1f}%) / low projected margin ({margin_pct:.1f}%)")
        elif margin_pct < Decimal(str(proj["target_margin_pct"])):
            health = "YELLOW"
            alerts.append(f"Margin ({margin_pct:.1f}%) below target ({proj['target_margin_pct']}%)")
        if overdue_ms:
            health = "RED"
            alerts.append(f"{len(overdue_ms)} overdue client milestone(s)")

        return {
            "project": proj,
            "currency": proj["currency"],
            "contract_value": float(contract_val),
            "collected_amount": float(collected),
            "remaining_to_collect": float(remaining_to_collect),
            "spent_this_month": float(month_spent),
            "total_spent": float(total_spent),
            "cash_net_position": float(cash_position),
            "projected_profit": float(net_profit_est),
            "burn_pct": round(float(burn_pct), 1),
            "projected_margin_pct": round(float(margin_pct), 1),
            "expenses_by_category": by_category,
            "overdue_milestones": overdue_ms,
            "next_milestone": upcoming_ms[0] if upcoming_ms else None,
            "health": health,
            "alerts": alerts,
        }

    async def get_all_active_projects_pnl(self) -> list[dict]:
        async with self._connect() as db:
            rows = await (await db.execute("SELECT id FROM projects WHERE status = 'active' ORDER BY id ASC")).fetchall()
        results = []
        for r in rows:
            pnl = await self.get_project_pnl(r["id"])
            if pnl:
                results.append(pnl)
        return results

    async def get_overdue_milestones(self) -> list[dict]:
        today = date.today().isoformat()
        async with self._connect() as db:
            cur = await db.execute(
                """
                SELECT m.*, p.name AS project_name, p.client_name, p.client_telegram
                FROM project_milestones m
                JOIN projects p ON p.id = m.project_id
                WHERE m.status != 'paid' AND m.due_date < ?
                ORDER BY m.due_date ASC
                """,
                (today,),
            )
            return [dict(r) for r in await cur.fetchall()]

    # ---- Documents ----
    async def save_document(
        self,
        doc_type: str,
        title: str,
        docx_path: Optional[str] = None,
        pdf_path: Optional[str] = None,
        template_id: Optional[str] = None,
        project_id: Optional[int] = None,
        counterparty_inn: Optional[str] = None,
        metadata: Optional[dict] = None,
        created_by: Optional[int] = None,
    ) -> dict:
        async with self._connect() as db:
            cur = await db.execute(
                """
                INSERT INTO documents (doc_type, template_id, project_id, counterparty_inn, title,
                    docx_path, pdf_path, metadata_json, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_type,
                    template_id,
                    project_id,
                    counterparty_inn,
                    title,
                    docx_path,
                    pdf_path,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    created_by,
                ),
            )
            await db.commit()
            row = await (await db.execute("SELECT * FROM documents WHERE id = ?", (cur.lastrowid,))).fetchone()
            return dict(row)

    async def update_document_didox(self, doc_id: int, didox_doc_id: str, status: str = "pushed_didox") -> None:
        async with self._connect() as db:
            await db.execute(
                "UPDATE documents SET didox_doc_id = ?, status = ? WHERE id = ?",
                (didox_doc_id, status, doc_id),
            )
            await db.commit()

    # ---- HITL Approvals ----
    async def create_approval(
        self,
        action_type: str,
        title: str,
        payload: dict,
        requested_by: int,
    ) -> dict:
        async with self._connect() as db:
            cur = await db.execute(
                """
                INSERT INTO approval_requests (action_type, title, payload_json, requested_by)
                VALUES (?, ?, ?, ?)
                """,
                (action_type, title, json.dumps(payload, ensure_ascii=False), requested_by),
            )
            await db.commit()
            row = await (await db.execute("SELECT * FROM approval_requests WHERE id = ?", (cur.lastrowid,))).fetchone()
            return dict(row)

    async def get_approval(self, approval_id: int) -> Optional[dict]:
        async with self._connect() as db:
            row = await (await db.execute("SELECT * FROM approval_requests WHERE id = ?", (approval_id,))).fetchone()
            return dict(row) if row else None

    async def resolve_approval(self, approval_id: int, status: str, decided_by: int, result_text: str = "") -> None:
        async with self._connect() as db:
            await db.execute(
                """
                UPDATE approval_requests
                SET status = ?, decided_by = ?, decided_at = ?, result_text = ?
                WHERE id = ?
                """,
                (status, decided_by, datetime.utcnow().isoformat(), result_text, approval_id),
            )
            await db.commit()

    # ---- Compliance Tasks ----
    async def add_compliance_task(
        self,
        task_type: str,
        title: str,
        due_date: str,
        portal_url: Optional[str] = None,
        related_doc_id: Optional[int] = None,
        notes: Optional[str] = None,
    ) -> dict:
        async with self._connect() as db:
            cur = await db.execute(
                """
                INSERT INTO compliance_tasks (task_type, title, portal_url, due_date, related_doc_id, notes)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (task_type, title, portal_url, due_date, related_doc_id, notes),
            )
            await db.commit()
            row = await (await db.execute("SELECT * FROM compliance_tasks WHERE id = ?", (cur.lastrowid,))).fetchone()
            return dict(row)

    async def list_open_compliance_tasks(self) -> list[dict]:
        async with self._connect() as db:
            cur = await db.execute(
                "SELECT * FROM compliance_tasks WHERE status = 'open' ORDER BY due_date ASC"
            )
            return [dict(r) for r in await cur.fetchall()]

    async def mark_compliance_done(self, task_id: int) -> None:
        async with self._connect() as db:
            await db.execute("UPDATE compliance_tasks SET status = 'done' WHERE id = ?", (task_id,))
            await db.commit()

    # ---- Chat History & Audit ----
    async def append_chat(self, chat_id: int, user_id: int, role: str, content: str) -> None:
        async with self._connect() as db:
            await db.execute(
                "INSERT INTO chat_messages (chat_id, user_id, role, content) VALUES (?, ?, ?, ?)",
                (chat_id, user_id, role, content[:4000]),
            )
            await db.commit()

    async def get_recent_chat(self, chat_id: int, limit: int = 12) -> list[dict]:
        async with self._connect() as db:
            cur = await db.execute(
                """
                SELECT role, content FROM chat_messages
                WHERE chat_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (chat_id, limit),
            )
            rows = [dict(r) for r in await cur.fetchall()]
        return list(reversed(rows))

    async def clear_chat(self, chat_id: int) -> None:
        async with self._connect() as db:
            await db.execute("DELETE FROM chat_messages WHERE chat_id = ?", (chat_id,))
            await db.commit()

    async def log_audit(self, user_id: Optional[int], action: str, details: Optional[dict] = None) -> None:
        async with self._connect() as db:
            await db.execute(
                "INSERT INTO audit_logs (user_id, action, details_json) VALUES (?, ?, ?)",
                (user_id, action, json.dumps(details or {}, ensure_ascii=False)),
            )
            await db.commit()
