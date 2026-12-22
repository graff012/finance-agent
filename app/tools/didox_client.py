from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Optional

import httpx

from app.config import get_settings


class DidoxClient:
    """Didox Partner API client (api-partners.didox.uz).

    Security rule (matching BuxAI): creates DRAFTS only. Never stores E-IMZO private keys.
    Falls back cleanly to local draft mode until DIDOX_PARTNER_TOKEN and DIDOX_USER_KEY are set in .env.
    """

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.didox_partner_token and self.settings.didox_user_key)

    def _headers(self) -> dict[str, str]:
        return {
            "Partner-Authorization": self.settings.didox_partner_token,
            "user-key": self.settings.didox_user_key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def lookup_company_by_inn(self, inn: str) -> dict[str, Any]:
        """Fetch Uzbek company profile & VAT status by 9-digit INN (STIR)."""
        clean_inn = "".join(ch for ch in str(inn) if ch.isdigit())
        if len(clean_inn) != 9:
            return {
                "ok": False,
                "error": f"Invalid Uzbekistan INN '{inn}'. Legal entity INN (STIR) must be exactly 9 digits.",
            }

        if not self.is_configured:
            return {
                "ok": True,
                "mode": "local_unconfigured",
                "inn": clean_inn,
                "note": (
                    "Didox Partner API keys are not set yet in .env (DIDOX_PARTNER_TOKEN / DIDOX_USER_KEY). "
                    "Drop the client's requisites card/text in Telegram or add Didox credentials to enable live STIR lookup."
                ),
            }

        url = f"{self.settings.didox_api_url.rstrip('/')}/v1/utils/info/{clean_inn}"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, headers=self._headers())
                resp.raise_for_status()
                raw = resp.json()
            return {
                "ok": True,
                "mode": "live_didox",
                "inn": clean_inn,
                "name": raw.get("shortName") or raw.get("name") or raw.get("fullName"),
                "director": raw.get("director"),
                "address": raw.get("address"),
                "mfo": raw.get("mfo"),
                "bank_account": raw.get("account"),
                "oked": raw.get("oked"),
                "vat_reg_code": raw.get("vatRegCode"),
                "is_vat_payer": bool(raw.get("vatRegCode")) and str(raw.get("vatRegStatus", "")) in ("20", "active", "True", ""),
                "raw": raw,
            }
        except Exception as exc:
            return {
                "ok": False,
                "mode": "live_didox_error",
                "inn": clean_inn,
                "error": f"Didox API lookup failed: {exc}",
            }

    async def create_draft_document(
        self,
        doc_type: str,
        counterparty_inn: str,
        contract_number: str,
        contract_date: str,
        title: str,
        amount: str,
        currency: str = "UZS",
        pdf_path: Optional[str] = None,
    ) -> dict[str, Any]:
        """Push a DRAFT document (CONTRACT, ESF, ACT, TTN) to Didox for human E-IMZO signing."""
        dtype = doc_type.upper().strip()
        payload_preview = {
            "doc_type": dtype,
            "owner_inn": self.settings.didox_company_inn or self.settings.company_inn,
            "partner_inn": counterparty_inn,
            "contract_number": contract_number,
            "contract_date": contract_date,
            "title": title,
            "amount": amount,
            "currency": currency,
            "has_pdf_attachment": bool(pdf_path and Path(pdf_path).exists()),
        }

        if not self.is_configured:
            return {
                "ok": True,
                "mode": "local_draft_ready",
                "didox_doc_id": f"DRAFT-LOCAL-{contract_number}",
                "status": "READY_FOR_DIDOX_UPLOAD",
                "message": (
                    "Didox credentials are not configured in .env yet. Local PDF/DOCX draft is ready — "
                    "upload it on didox.uz and sign with E-IMZO, or add DIDOX_PARTNER_TOKEN & DIDOX_USER_KEY for 1-click draft push."
                ),
                "payload": payload_preview,
            }

        # Live Didox Partner API draft creation (universal document / contract draft endpoint)
        doc_bytes_b64 = ""
        if pdf_path and Path(pdf_path).exists():
            doc_bytes_b64 = base64.b64encode(Path(pdf_path).read_bytes()).decode("ascii")

        endpoint_map = {
            "CONTRACT": "/v1/documents/000/create",
            "ACT": "/v1/documents/005/create",
            "ESF": "/v1/documents/002/create",
            "TTN": "/v1/documents/008/create",
        }
        path = endpoint_map.get(dtype, "/v1/documents/000/create")
        url = f"{self.settings.didox_api_url.rstrip('/')}{path}"

        body = {
            "Document": {
                "DocumentNo": contract_number,
                "DocumentDate": contract_date,
                "DocumentName": title,
            },
            "SellerTin": self.settings.didox_company_inn or self.settings.company_inn,
            "BuyerTin": counterparty_inn,
            "DocumentBase64": doc_bytes_b64,
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(url, headers=self._headers(), json=body)
                resp.raise_for_status()
                res = resp.json()
            return {
                "ok": True,
                "mode": "live_didox",
                "didox_doc_id": str(res.get("document_id") or res.get("id") or "CREATED"),
                "status": "DRAFT_CREATED_SIGN_WITH_EIMZO",
                "message": "Draft pushed to Didox! Open didox.uz -> Outgoing Drafts and sign with E-IMZO.",
                "raw": res,
            }
        except Exception as exc:
            return {
                "ok": False,
                "mode": "live_didox_error",
                "error": f"Failed to push draft to Didox: {exc}",
                "payload": payload_preview,
            }
