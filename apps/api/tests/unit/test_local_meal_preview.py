from unittest.mock import AsyncMock

import httpx
from anyio import CapacityLimiter
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints.meals import e5_router, local_router
from app.core.config import get_settings
from app.schemas.meals import LocalMealSuggestions
from app.services.local_meals import InvalidPantry


class RecordingService:
    def __init__(self):
        self.requests = []

    def suggest(self, body):
        self.requests.append(body)
        if body.pantry == 'mực, mực':
            raise InvalidPantry('Nguyên liệu nhập trùng.')
        return LocalMealSuggestions(indexed_count=8992, candidate_count=0, suggestions=[], notes=[])


def preview_app(service):
    app = FastAPI()
    app.include_router(local_router, prefix='/api/v1')
    app.state.local_meals = service
    app.state.local_meal_limiter = CapacityLimiter(1)
    return app


def test_preview_passes_input_to_the_same_service_and_handles_sparse_results():
    service = RecordingService()
    with TestClient(preview_app(service), client=('127.0.0.1', 50000)) as client:
        response = client.post('/api/v1/meals/e5-preview', json={})
        assert response.status_code == 200
        assert response.json()['suggestions'] == []
        assert response.json()['indexedCount'] == 8992
        response = client.post('/api/v1/meals/e5-preview', json={'pantry': 'mực', 'requireTechnique': 'xào'})
        assert response.status_code == 200
        assert service.requests[1].require_technique == 'xào'
        assert client.post('/api/v1/meals/e5-preview', json={'pantry': 'mực, mực'}).status_code == 422
        assert client.post('/api/v1/meals/e5-preview', json={'people': 0}).status_code == 422
    assert len(service.requests) == 3


def test_preview_is_loopback_only_and_reports_missing_artifacts():
    app = preview_app(None)
    with TestClient(app, client=('192.0.2.1', 50000)) as remote:
        response = remote.post('/api/v1/meals/e5-preview', json={}, headers={'X-Forwarded-For': '127.0.0.1'})
        assert response.status_code == 404
    with TestClient(app, client=('::1', 50000)) as local:
        assert local.post('/api/v1/meals/e5-preview', json={}).status_code == 503


def test_internal_mobile_route_checks_the_existing_bearer_session():
    service = RecordingService()
    app = preview_app(service)
    app.include_router(e5_router, prefix='/api/v1')
    app.dependency_overrides[get_settings] = lambda: type('Settings', (), {'supabase_publishable_key': 'demo'})()
    auth = AsyncMock(side_effect=[
        httpx.Response(401),
        httpx.Response(200, json={'id': 'edb1a57a-ea50-48e0-87ff-590be64d44cd'}),
    ])
    app.state.http = type('AuthClient', (), {'get': auth})()
    with TestClient(app, client=('192.0.2.1', 50000)) as phone:
        path = '/api/v1/meals/e5-suggestions'
        assert phone.post(path, json={}).status_code == 401
        assert phone.post(path, json={}, headers={'Authorization': 'Bearer invalid'}).status_code == 401
        response = phone.post(path, json={
            'pantry': 'mực', 'meal': 'Bữa sáng', 'style': 'Nhiều nước',
            'previousRecipeIds': ['vifoodrec_892'],
        }, headers={'Authorization': 'Bearer tester'})
        assert response.status_code == 200
        assert response.json()['suggestions'] == []
    assert len(service.requests) == 1
    assert service.requests[0].pantry == 'mực'
    assert service.requests[0].meal == 'Bữa sáng'
    assert service.requests[0].previous_recipe_ids == ['vifoodrec_892']
    assert auth.call_args.kwargs['headers']['Authorization'] == 'Bearer tester'
