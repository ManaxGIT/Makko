import asyncio
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class SupabaseError(RuntimeError):
    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message)
        self.details = details


class SupabaseRepository:
    def __init__(self, client: httpx.AsyncClient, secret_key: str, publishable_key: str) -> None:
        self._client = client
        self._publishable_key = publishable_key
        # Modern sb_secret_* keys are sent only as apikey; they are not JWTs.
        self._headers = {"apikey": secret_key}

    async def select(
        self,
        table: str,
        *,
        params: dict[str, str],
    ) -> list[dict[str, Any]]:
        path = f"/rest/v1/{table}"
        response = await self._client.get(path, params=params, headers=self._headers)
        if response.status_code == 401 and response.headers.get("content-type", "").startswith("application/json"):
            try:
                error = response.json()
            except ValueError:
                error = None
            if isinstance(error, dict) and error.get("code") == "PGRST303" and error.get("message") == "JWT issued at future":
                # PostgREST can briefly reject a newly issued gateway token.
                logger.warning("Retrying Supabase read of %s after PGRST303: JWT issued at future", table)
                await asyncio.sleep(0.25)
                response = await self._client.get(path, params=params, headers=self._headers)
        if response.is_error:
            raise SupabaseError(f"Supabase query failed ({response.status_code})")
        payload = response.json()
        if not isinstance(payload, list):
            raise SupabaseError("Supabase returned an invalid collection")
        return payload

    async def count(self, table: str, *, params: dict[str, str]) -> int:
        response = await self._client.head(
            f"/rest/v1/{table}", params={**params, 'select': 'id'},
            headers={**self._headers, 'Prefer': 'count=exact'},
        )
        if response.is_error:
            raise SupabaseError(f"Supabase count failed ({response.status_code})")
        total = response.headers.get('content-range', '').rsplit('/', 1)[-1]
        if not total.isdigit():
            raise SupabaseError('Supabase returned an invalid count')
        return int(total)

    async def select_one(
        self,
        table: str,
        *,
        params: dict[str, str],
    ) -> dict[str, Any] | None:
        rows = await self.select(table, params={**params, "limit": "1"})
        return rows[0] if rows else None

    async def select_catalog_named_candidates(
        self, terms: tuple[str, ...], embedding_model: str,
    ) -> list[dict[str, Any]]:
        # Terms come from the catalog identity dictionary, using only folded words.
        rows = await self.select("product_catalog", params={
            "select": "record_key,source,sku,name,brand,category_names,unit,selling_unit,package_size_raw,"
                      "price_vnd,price_basis,price_scope,collected_at,image_url,product_url,"
                      "quantity_status,measure_role_status,review_flags",
            "embedding_model": f"eq.{embedding_model}",
            "or": "(" + ",".join(
                rule for term in terms for rule in (f"name_search.eq.{term}", f"name_search.like.{term} *")
            ) + ")",
            "order": "source,sku,record_key",
            "limit": "250",
        })
        if not rows:
            return []
        quantities = []
        for offset in range(0, len(rows), 60):
            batch = rows[offset:offset + 60]
            quantities.extend(await self.select("product_catalog_selling_quantities", params={
                "record_key": "in.(" + ",".join(row["record_key"] for row in batch) + ")",
                "status": "eq.ready",
            }))
        by_key = {quantity["record_key"]: quantity for quantity in quantities}
        candidates = []
        for row in rows:
            quantity = by_key.get(row["record_key"])
            if quantity and (
                quantity["source_price_vnd"] == row["price_vnd"]
                and quantity["source_collected_at"] == row["collected_at"]
            ):
                candidates.append(dict(row, selling_quantity=quantity, vector_similarity=None))
        return candidates

    async def rpc_as_user(
        self,
        function: str,
        *,
        payload: dict[str, Any],
        access_token: str,
    ) -> Any:
        response = await self._client.post(
            f"/rest/v1/rpc/{function}",
            json=payload,
            headers={
                "apikey": self._publishable_key,
                "Authorization": f"Bearer {access_token}",
            },
        )
        if response.is_error:
            error = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
            raise SupabaseError(
                error.get("message") or f"Supabase transaction failed ({response.status_code})",
                details=error.get("details"),
            )
        return response.json()

    async def rpc_as_service(self, function: str, *, payload: dict[str, Any]) -> Any:
        response = await self._client.post(
            f"/rest/v1/rpc/{function}", json=payload, headers=self._headers
        )
        if response.is_error:
            raise SupabaseError(f"Supabase query failed ({response.status_code})")
        return response.json()

    async def sign_admin_photos(self, bucket: str, paths: list[str]) -> dict[str, str]:
        # Paths only come from the membership-checked admin_get_order RPC.
        if bucket not in {'purchase-evidence', 'weekly-food-delivery'}:
            return {}
        try:
            response = await self._client.post(
                f'/storage/v1/object/sign/{bucket}',
                json={'paths': paths, 'expiresIn': 300}, headers=self._headers,
            )
            if response.is_error:
                return {}
            result = {}
            for row in response.json():
                signed = row.get('signedURL')
                if row.get('path') in paths and isinstance(signed, str) and signed.startswith('/object/sign/'):
                    result[row['path']] = str(self._client.base_url).rstrip('/') + '/storage/v1' + signed
            return result
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            return {}
