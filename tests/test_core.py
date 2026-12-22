from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from app.db.database import Database
from app.jobs.daily_pulse import format_daily_pulse
from app.tools.cbu_fx import get_cbu_rate
from app.tools.doc_builder import list_templates, render_contract_documents
from app.tools.finance_calc import (
    calculate_contract_pricing,
    calculate_it_park_contribution,
    calculate_payroll,
    calculate_vat_liability,
)
from app.tools.lex_kb import search_uz_law
from app.tools.tax_calendar import compute_document_compliance_deadline, get_upcoming_uz_tax_deadlines


def test_nds_12_pricing_and_milestones():
    res = calculate_contract_pricing(
        amount=20000,
        tax_mode="NDS_12",
        currency="USD",
        vat_included=False,
        milestones_pct=[50, 50],
        cbu_rate_uzs=Decimal("12071.14"),
        estimated_cost=7000,
    )
    assert res["net_amount"] == "20000.00"
    assert res["vat_amount"] == "2400.00"
    assert res["gross_amount"] == "22400.00"
    assert len(res["milestones"]) == 2
    assert res["milestones"][0]["amount"] == "11200.00"
    assert res["profitability"]["gross_margin_pct"] == "65.00"
    assert "Двадцать две тысячи" in res["gross_in_words_ru"]


def test_payroll_it_park_vs_standard():
    it_park = calculate_payroll(salary=20_000_000, is_gross=True, is_it_park=True)
    assert it_park["pit_total"] == "1500000.00"
    assert it_park["inps_pension_0_1_pct"] == "20000.00"
    assert it_park["social_tax_employer"] == "0.00"
    assert it_park["net_salary_to_employee"] == "18500000.00"

    std = calculate_payroll(salary=20_000_000, is_gross=True, is_it_park=False)
    assert std["pit_total"] == "2400000.00"
    assert std["social_tax_employer"] == "2400000.00"
    assert std["total_employer_cost"] == "22400000.00"


def test_it_park_2026_export_threshold():
    ok = calculate_it_park_contribution(total_revenue_uzs=1_000_000_000, export_revenue_uzs=250_000_000)
    assert ok["meets_export_threshold"] is True
    assert ok["applied_rate_pct"] == "1.00%"
    assert ok["monthly_fee_uzs"] == "10000000.00"

    warn = calculate_it_park_contribution(total_revenue_uzs=1_000_000_000, export_revenue_uzs=100_000_000)
    assert warn["meets_export_threshold"] is False
    assert warn["applied_rate_pct"] == "2.00%"
    assert warn["warning"] is not None


def test_vat_liability_and_lex_kb():
    vat = calculate_vat_liability(output_vat_uzs=24_000_000, input_vat_uzs=6_000_000)
    assert vat["net_vat_payable"] == "18000000.00"

    laws = search_uz_law("увольнение my.mehnat.uz сроки")
    assert any("157" in item["article"] or "my.mehnat.uz" in item["title"] for item in laws)


def test_deadlines_and_templates():
    deadlines = get_upcoming_uz_tax_deadlines(is_it_park=True, is_vat_payer=True)
    assert len(deadlines) >= 4
    hire = compute_document_compliance_deadline("employment_ru")
    assert hire is not None and hire["task_type"] == "mehnat_5d_hire"
    fire = compute_document_compliance_deadline("firing_mutual_ru")
    assert fire is not None and fire["task_type"] == "mehnat_3d_fire"
    assert len(list_templates()) == 10


@pytest.mark.asyncio
async def test_cbu_live_rate():
    fx = await get_cbu_rate("USD")
    assert fx.currency == "USD"
    assert fx.unit_rate > Decimal("10000")


@pytest.mark.asyncio
async def test_docx_and_pdf_generation():
    pricing = calculate_contract_pricing(20000, tax_mode="NDS_12", currency="USD")
    out = await render_contract_documents(
        "dev_nds_ru",
        {
            **pricing,
            "client_name": "OOO Olcha Test",
            "client_inn": "301234567",
            "project_name": "CRM AI Bot",
        },
        convert_pdf=True,
    )
    assert Path(out["docx_path"]).exists()
    assert out["pdf_path"] is not None and Path(out["pdf_path"]).exists()

    for nda_tpl in ("nda_en", "nda_ru", "nda_uz"):
        nda_out = await render_contract_documents(
            nda_tpl,
            {"client_name": "Mediapark LLC", "project_name": "Mediapark ERP"},
            convert_pdf=True,
        )
        assert Path(nda_out["docx_path"]).exists()
        assert nda_out["pdf_path"] is not None and Path(nda_out["pdf_path"]).exists()


@pytest.mark.asyncio
async def test_db_project_pnl_and_daily_pulse(tmp_path: Path):
    db = Database(db_path=tmp_path / "test.db")
    await db.init()

    proj = await db.create_project(
        name="Olcha AI Bot",
        client_name="OOO Olcha",
        contract_value=20000,
        currency="USD",
        tax_mode="IT_PARK_EXEMPT",
    )
    await db.record_project_payment(proj["id"], 10000)
    await db.add_project_expense(proj["id"], 7000, "Team development month 1", category="team_labor")

    pnl = await db.get_project_pnl(proj["id"])
    assert pnl is not None
    assert pnl["contract_value"] == 20000.0
    assert pnl["collected_amount"] == 10000.0
    assert pnl["spent_this_month"] == 7000.0
    assert pnl["projected_margin_pct"] == 65.0

    pulse = await format_daily_pulse(db)
    assert "Olcha AI Bot" in pulse
    assert "20,000.00 USD" in pulse
    assert "7,000.00 USD" in pulse


@pytest.mark.asyncio
async def test_yurxizmat_live_search_form_and_download():
    from app.tools.yurxizmat_engine import (
        generate_yurxizmat_documents,
        inspect_yurxizmat_form,
        search_yurxizmat,
    )

    search = await search_yurxizmat("материальной", lang="ru")
    assert search["ok"] is True
    assert search["count"] > 0

    form = await inspect_yurxizmat_form(2474, lang="ru")
    assert form["ok"] is True
    assert form["total_fields"] >= 8

    # Missing fields should be cleanly reported back to show the user
    missing = await generate_yurxizmat_documents(2474, lang="ru", field_values={"2": "22.12.2026"})
    assert missing["ok"] is False
    assert missing["status"] == "MISSING_REQUIRED_FIELDS"
    assert missing["missing_count"] > 0

    # Complete fields should download 100% genuine DOCX and PDF from yurxizmat.uz
    filled = {f["field_id"]: ("22.12.2026" if f["kind"] == "date" else f"Тест {f['field_id']}") for f in form["fields"]}
    dl = await generate_yurxizmat_documents(2474, lang="ru", field_values=filled, formats=("docx", "pdf"))
    assert dl["ok"] is True
    assert dl["docx_path"] and Path(dl["docx_path"]).exists()
    assert dl["pdf_path"] and Path(dl["pdf_path"]).exists()
