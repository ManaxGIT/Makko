import json
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.api.v1.endpoints.orders import router
from app.dependencies.auth import get_current_user
from app.dependencies.repositories import get_repository
from app.models.user import CurrentUser
from app.repositories.supabase import SupabaseError, SupabaseRepository

USER_ID = UUID("11111111-1111-4111-8111-111111111111")
ORDER_ID = UUID("22222222-2222-4222-8222-222222222222")
QUOTA = dict(
    daily_limit=4, used=4, remaining=0, resets_at="2026-12-26T17:00:00Z",
    completed_orders=12, customer_reviews=6, good_reviews=5,
    next_tier=dict(daily_limit=6, completed_orders=30, good_reviews=15, good_review_percent=80),
)


@pytest.fixture
def api():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, "shopper-token")
    state = {"accept_error": None}

    def postgrest(request: httpx.Request):
        assert request.headers["authorization"] == "Bearer shopper-token"
        assert request.headers["apikey"] == "publishable"
        if request.url.path.endswith("/get_order_acceptance_quota"):
            assert json.loads(request.content) == {}
            return httpx.Response(200, json=QUOTA)
        assert request.url.path.endswith("/accept_request")
        assert json.loads(request.content) == {"target_request_id": str(ORDER_ID)}
        if state["accept_error"]:
            return httpx.Response(400, json=state["accept_error"])
        return httpx.Response(200, json={"request_id": str(ORDER_ID)})

    async def repository():
        async with httpx.AsyncClient(base_url="https://example.test", transport=httpx.MockTransport(postgrest)) as client:
            yield SupabaseRepository(client, "secret", "publishable")

    @app.exception_handler(SupabaseError)
    async def supabase_error(_: Request, error: SupabaseError):
        return JSONResponse(status_code=502, content={"detail": str(error)})

    app.dependency_overrides[get_repository] = repository
    with TestClient(app) as client:
        yield client, state


def test_read_quota_and_structured_conflict_share_the_same_contract(api):
    client, state = api
    response = client.get("/api/v1/orders/acceptance-quota")
    assert response.status_code == 200
    quota = response.json()
    assert quota["dailyLimit"] == 4
    assert quota["remaining"] == 0
    assert quota["nextTier"]["goodReviewPercent"] == 80

    state["accept_error"] = {"message": "order_acceptance_limit_reached", "details": json.dumps(QUOTA)}
    response = client.post(f"/api/v1/orders/{ORDER_ID}/accept")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "order_acceptance_limit_reached"
    assert response.json()["detail"]["quota"] == quota


def test_accept_preserves_success_and_unavailable_responses(api):
    client, state = api
    path = f"/api/v1/orders/{ORDER_ID}/accept"
    assert client.post(path).json() == {"requestId": str(ORDER_ID), "status": "accepted"}
    state["accept_error"] = {"message": "request_not_available"}
    response = client.post(path)
    assert response.status_code == 502
    assert response.json() == {"detail": "request_not_available"}
