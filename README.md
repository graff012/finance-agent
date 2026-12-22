# Celion Finance & Legal AI Agent (Telegram)

Unified Uzbekistan Finance, Tax, Legal, Didox & Project CFO AI Agent built for **Celion (`celion.io`)** on Telegram (`@finance_agent_celion_bot`).

## Features
- **Deterministic Uzbekistan Tax & Payroll Engine** (`app/tools/finance_calc.py`):
  - NDS 12% VAT vs. IT Park Exempt vs. 4% Turnover vs. 0% Export contracts (with *сумма прописью* in RU/EN/UZ)
  - Payroll & salary taxes: IT Park Resident (**7.5% PIT / 0% Social**) vs. Standard LLC (**12% PIT / 12% Social**) + 0.1% INPS
  - IT Park 2026 **PP-388** tiered monthly Directorate contribution calculator (20% export threshold)
  - Live & historical Central Bank of Uzbekistan exchange rates (`cbu.uz`)
- **Contract & HR Document Generator** (`app/tools/doc_builder.py` + `templates/`):
  - 8 starter `docxtpl` templates rendered to both **`.docx`** and **`.pdf`** (via LibreOffice):
    - `dev_nds_ru`, `dev_itpark_ru`, `export_it_en_ru`, `nda_ru`, `act_avr_ru`, `employment_ru`, `firing_mutual_ru`, `office_rental_ru`
  - Auto-creates mandatory portal compliance deadlines (`my.mehnat.uz` 5d/3d, `ijara.soliq.uz`, `contract.customs.uz` 180d)
- **Uzbekistan Law Knowledge Base** (`app/tools/lex_kb.py`): Grounded in Tax Code, Labor Code 2023, Civil Code, IT Park UP-157/PP-388, EIISVO, Didox, E-Ijara with `lex.uz` citations
- **Didox Partner API Connector** (`app/tools/didox_client.py`): INN/VAT lookup + human-in-the-loop `[✅ Push Draft to Didox]` (never stores E-IMZO private keys!)
- **Project CFO & Daily 09:30 AM Tashkent Pulse** (`app/jobs/daily_pulse.py`): Tracks contract value, collected cash, monthly/total expenses, margin alerts, and approval-gated client payment reminders.

## Quick Start
```bash
cd /home/graff/Projects/celion-finance-agent
.venv/bin/python -m app.main
```

## Replacing Templates with Your Lawyer-Approved `.docx` Files
Drop your approved `.docx` files into `templates/client/`, `templates/hr/`, or `templates/ops/` keeping the Jinja2 `{{ variable }}` placeholders.
