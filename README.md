# Celion Finance, Legal & Yurxizmat.uz AI Agent + MCP Server

Unified Uzbekistan Finance, Tax, Legal, Didox, Project CFO & live **Yurxizmat.uz** official contract system built for **Celion (`celion.io`)** — runnable as BOTH a **Telegram Bot** (`@finance_agent_celion_bot`) AND a **standard MCP Server** (ready to plug straight into `https://erp.celion.io`, Claude Desktop, Cursor, or any MCP agent).

## Features
- **Live Yurxizmat.uz Official Contract Engine** (`app/tools/yurxizmat_engine.py`):
  - Live search across Russian (`ru`), Uzbek Latin (`uz`), and Uzbek Cyrillic (`oz`)
  - Parses exact official sections, required fields, date/INN/phone types, dropdown options, and conditional radio branches
  - Auto-fills known data and returns ONLY missing fields to show the user
  - Submits directly to `yurxizmat.uz/{lang}/download` for **100% genuine official `.docx` and `.pdf`** files
- **10 Celion IT/AI/Export/HR Templates** (`templates/`): EN/RU/UZ NDAs, 12% NDS Dev, IT Park Exempt Dev, Bilingual Export IT (E-Kontrakt / EIISVO), Act (АВР), Labor Code 2023 Employment (auto-converts USD→UZS via `cbu.uz`), Termination Art. 157, Office Lease (E-Ijara)
- **Deterministic Uzbekistan Tax, Payroll & FX Engine** (`app/tools/finance_calc.py`, `app/tools/cbu_fx.py`):
  - Exact `Decimal` VAT/NDS 12%, IT Park 7.5% vs Standard 12% PIT + 0.1% INPS + Social Tax, 2026 PP-388 IT Park fee (20% export threshold), live `cbu.uz` rates
- **Didox Partner API & Project CFO** (`app/tools/didox_client.py`, `app/jobs/daily_pulse.py`):
  - STIR/INN lookup, draft-only Didox push (zero E-IMZO keys), daily 09:30 AM Tashkent Project P&L Pulse, approval-gated client payment reminders

## Run as Telegram Bot
```bash
cd /home/graff/Projects/celion-finance-agent
.venv/bin/python -m app.main
```

## Run as MCP Server (17 Tools)

### 1. Remote Streamable HTTP (for `https://erp.celion.io` → Admin → People → MCP Servers)
```bash
cd /home/graff/Projects/celion-finance-agent
.venv/bin/python -m app.mcp_server --transport streamable-http --host 0.0.0.0 --port 8765
# MCP endpoint:  http://<host>:8765/mcp
# Health check:  http://<host>:8765/health
# File download: http://<host>:8765/files/<filename>
```

### 2. Legacy SSE Transport
```bash
.venv/bin/python -m app.mcp_server --transport sse --host 0.0.0.0 --port 8765
# SSE endpoint:  http://<host>:8765/sse
```

### 3. Local `stdio` Transport (Claude Desktop / Cursor / Antigravity)
```json
{
  "mcpServers": {
    "celion-finance-legal": {
      "command": "/home/graff/Projects/celion-finance-agent/.venv/bin/python",
      "args": ["-m", "app.mcp_server"],
      "cwd": "/home/graff/Projects/celion-finance-agent"
    }
  }
}
```
