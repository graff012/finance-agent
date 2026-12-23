from __future__ import annotations

import json
import pytest

from app.mcp_server import mcp


@pytest.mark.asyncio
async def test_mcp_lists_all_tools():
    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    expected = {
        "yurxizmat_search_contracts",
        "yurxizmat_get_form",
        "yurxizmat_get_formjs_schema",
        "yurxizmat_generate_document",
        "list_celion_templates",
        "generate_celion_contract",
        "get_cbu_exchange_rate",
        "calculate_uz_contract_pricing",
        "calculate_uz_payroll_taxes",
        "calculate_it_park_fee",
        "calculate_vat_payable",
        "search_uzbekistan_law",
        "get_uz_tax_deadlines",
        "lookup_company_inn",
        "create_didox_draft",
        "get_project_pnl",
        "create_project",
        "log_project_expense",
    }
    assert expected.issubset(names), f"Missing MCP tools: {expected - names}"


@pytest.mark.asyncio
async def test_mcp_tool_execution_end_to_end():
    # 1. Deterministic payroll via MCP
    res = await mcp.call_tool("calculate_uz_payroll_taxes", {"salary": 20_000_000, "is_gross": True, "is_it_park": True})
    raw_text = res[0].text if isinstance(res, list) else str(res)
    assert "18500000.00" in raw_text

    # 2. Live yurxizmat.uz form schema + Form.js schema via MCP
    form_res = await mcp.call_tool("yurxizmat_get_form", {"doc_id": 2474, "lang": "ru"})
    form_text = form_res[0].text if isinstance(form_res, list) else str(form_res)
    assert "2474" in form_text
    assert "total_fields" in form_text

    fjs_res = await mcp.call_tool(
        "yurxizmat_get_formjs_schema",
        {"doc_id": 120, "lang": "oz", "prefilled_values": {"3": "Тошкент"}},
    )
    fjs_text = fjs_res[0].text if isinstance(fjs_res, list) else str(fjs_res)
    assert '"schemaVersion": 16' in fjs_text or '"schemaVersion":16' in fjs_text
    assert "f_2" in fjs_text
