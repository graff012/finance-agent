from __future__ import annotations

from typing import Any, Optional

import httpx

from app.config import get_settings


class CelionERPClient:
    """Client for Celion ERP Foundation (https://erp.celion.io/api/v1).

    Supports Bearer API tokens (created under /admin/people/{id}/tokens or /me/ai-tokens).
    Used to inspect entities, create dynamic user forms/records, upload generated contract files,
    and publish agent skills under /admin/skills.
    """

    def __init__(self, base_url: Optional[str] = None, api_token: Optional[str] = None) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.erp_base_url).rstrip("/")
        self.api_token = api_token or settings.erp_api_token

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.api_token)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def list_entities(self) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "ok": False,
                "error": "ERP_API_TOKEN is not set in .env yet. Create a token on erp.celion.io and add ERP_API_TOKEN to .env.",
            }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{self.base_url}/api/v1/entities", headers=self._headers())
            resp.raise_for_status()
            return {"ok": True, "data": resp.json()}

    async def create_entity_record(self, entity_slug: str, values: dict[str, Any]) -> dict[str, Any]:
        """Create a dynamic form/record inside erp.celion.io for a user to review or finish filling."""
        if not self.is_configured:
            return {
                "ok": False,
                "error": "ERP_API_TOKEN is not set in .env yet.",
            }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/v1/e/{entity_slug}",
                headers=self._headers(),
                json=values,
            )
            resp.raise_for_status()
            return {"ok": True, "record": resp.json()}

    async def publish_skill(self, skill_slug: str, title: str, body_md: str) -> dict[str, Any]:
        """Create or update an agent skill on erp.celion.io (/api/v1/admin/skills/{slug})."""
        if not self.is_configured:
            return {
                "ok": False,
                "error": "ERP_API_TOKEN is not set in .env yet.",
            }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.put(
                f"{self.base_url}/api/v1/admin/skills/{skill_slug}",
                headers=self._headers(),
                json={"name": skill_slug, "title": title, "content": body_md},
            )
            resp.raise_for_status()
            return {"ok": True, "skill": resp.json()}
