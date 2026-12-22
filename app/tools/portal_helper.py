from __future__ import annotations

from typing import Any


def build_portal_checklist(template_id: str, ctx: dict[str, Any]) -> str | None:
    """Return a clean copy-paste checklist for Uzbekistan state portals requiring E-IMZO."""
    if template_id.startswith("export_"):
        return (
            "🌐 <b>E-Kontrakt (contract.customs.uz) Checklist:</b>\n"
            f"• Contract №: <code>{ctx.get('contract_number', '')}</code> | Date: <code>{ctx.get('contract_date', '')}</code>\n"
            f"• Foreign Client: <code>{ctx.get('client_name', '')}</code>\n"
            f"• Amount & Currency: <code>{ctx.get('gross_formatted', '')}</code>\n"
            "• Action: Log into https://contract.customs.uz with E-IMZO → Register Export Contract → send back the issued IDN.\n"
            "• Deadline: Track currency receipt within <b>180 days</b>; enter Acceptance Acts by 20th of next month."
        )
    if template_id.startswith("employment"):
        return (
            "🌐 <b>my.mehnat.uz (ENST) Checklist:</b>\n"
            f"• Employee: <code>{ctx.get('employee_name', '')}</code> | Position: <code>{ctx.get('employee_position', '')}</code>\n"
            f"• Salary (Gross): <code>{ctx.get('gross_formatted', '')}</code> | Start: <code>{ctx.get('start_date', '')}</code>\n"
            "• Deadline: Register on https://my.mehnat.uz with E-IMZO within <b>5 working days</b>!"
        )
    if template_id.startswith("firing"):
        return (
            "🌐 <b>my.mehnat.uz Termination Checklist:</b>\n"
            f"• Employee: <code>{ctx.get('employee_name', '')}</code> | Termination Date: <code>{ctx.get('termination_date', '')}</code>\n"
            "• Basis: Art. 157 Labor Code RUz (Mutual Agreement)\n"
            "• Deadline: Register termination on https://my.mehnat.uz within <b>3 working days</b> + pay final settlement on termination date!"
        )
    if template_id.startswith("office_rental"):
        return (
            "🌐 <b>E-Ijara (ijara.soliq.uz) Checklist:</b>\n"
            f"• Landlord INN: <code>{ctx.get('client_inn', '')}</code> | Monthly Rent: <code>{ctx.get('gross_formatted', '')}</code>\n"
            "• Action: Landlord registers lease on https://ijara.soliq.uz → Celion confirms with E-IMZO."
        )
    return None
