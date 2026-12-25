from math import degrees
from uuid import UUID

import pytest

from app.services.marketplace import MarketplaceService, haversine_meters

USER_ID = UUID("3e0765f0-afea-4a7d-9fd4-2e4b1036572d")
CUSTOMER_ID = "ee0fb2ff-69a1-459a-8d06-bc7b39700c43"
REQUEST_ID = "f1c79ef1-8f60-47bc-aeb8-0f461e4cabcc"


class FakeRepository:
    async def select_one(self, table: str, *, params: dict[str, str]):
        rows = await self.select(table, params=params)
        return rows[0] if rows else None

    async def select(self, table: str, *, params: dict[str, str]):
        if table == "shopping_requests":
            return [{
                "id": REQUEST_ID, "customer_id": CUSTOMER_ID,
                "title": "Trái cây buổi sáng", "description": None,
                "currency": "VND", "estimated_items_total": "50000",
                "delivery_fee": "28000", "deliver_by": None,
                "delivery_ward": "Bến Nghé", "delivery_district": "Quận 1",
                "delivery_city": "TP. Hồ Chí Minh", "delivery_latitude": 10.78,
                "delivery_longitude": 106.70, "published_at": "2026-09-13T08:00:00Z",
                "created_at": "2026-09-13T07:00:00Z",
            }]
        if table == "profiles":
            return [{
                "id": CUSTOMER_ID, "display_name": "Cô Lan", "avatar_path": None,
                "average_rating": "5.0", "rating_count": 10, "account_status": "active",
            }]
        if table == "request_items":
            return [{
                "id": "861f39ae-32a6-4ce7-a9a9-f1907f2ba2ed",
                "request_id": REQUEST_ID, "name": "Cam sành", "quantity": "1",
                "unit": "kg", "estimated_unit_price": "50000", "note": None,
                "allow_substitution": True, "sort_order": 0,
            }]
        return []


class TrackingRepository:
    async def select_one(self, table: str, *, params: dict[str, str]):
        if table == "shopping_requests":
            return {
                "id": REQUEST_ID,
                "customer_id": str(USER_ID),
                "status": "shopping",
                "deliver_by": "2026-09-13T10:00:00Z",
            }
        if table == "request_assignments":
            return {
                "shopper_id": CUSTOMER_ID,
                "accepted_at": "2026-09-13T08:30:00Z",
                "released_at": None,
            }
        return None

    async def select(self, table: str, *, params: dict[str, str]):
        if table == "profiles":
            return [{
                "id": CUSTOMER_ID,
                "display_name": "Chú Tư",
                "avatar_path": None,
                "average_rating": "4.95",
                "rating_count": 126,
                "account_status": "active",
            }]
        if table == "request_status_history":
            return [{
                "id": 1,
                "to_status": "shopping",
                "created_at": "2026-09-13T08:45:00Z",
            }]
        return []


class OpenOrderTrackingRepository(TrackingRepository):
    async def select_one(self, table: str, *, params: dict[str, str]):
        if table == "request_assignments":
            return None
        return await super().select_one(table, params=params)


class ParticipantDetailRepository(FakeRepository):
    async def select_one(self, table: str, *, params: dict[str, str]):
        if table == "shopping_requests":
            request = (await self.select(table, params=params))[0]
            return {**request, "status": "accepted"}
        if table == "request_assignments":
            return {"shopper_id": str(USER_ID), "released_at": None}
        return await super().select_one(table, params=params)


class ActionRepository:
    def __init__(self):
        self.function = None
        self.payload = None

    async def rpc_as_user(self, function: str, *, payload: dict, access_token: str):
        self.function = function
        self.payload = payload
        return {"status": "open"}


def test_haversine_returns_zero_for_same_point():
    assert haversine_meters(10.78, 106.70, 10.78, 106.70) == 0


@pytest.mark.asyncio
async def test_explore_maps_safe_public_response():
    service = MarketplaceService(FakeRepository())  # type: ignore[arg-type]
    results = await service.list_explore_requests(
        USER_ID, query="cam", latitude=10.7798, longitude=106.7009,
        limit=20, radius_meters=3_000,
    )

    assert len(results) == 1
    assert results[0].owner_display_name == "Cô Lan"
    assert results[0].items[0].name == "Cam sành"
    assert results[0].distance_meters is not None


@pytest.mark.asyncio
async def test_explore_detail_maps_request_and_items():
    service = MarketplaceService(FakeRepository())  # type: ignore[arg-type]

    result = await service.get_explore_request(
        UUID(REQUEST_ID), USER_ID, latitude=10.7798, longitude=106.7009,
    )

    assert result.id == UUID(REQUEST_ID)
    assert result.owner_display_name == "Cô Lan"
    assert result.item_count == 1
    assert result.items[0].name == "Cam sành"


@pytest.mark.asyncio
async def test_tracking_returns_participant_order_history():
    service = MarketplaceService(TrackingRepository())  # type: ignore[arg-type]

    tracking = await service.get_order_tracking(UUID(REQUEST_ID), USER_ID)

    assert tracking.role == "customer"
    assert tracking.status == "shopping"
    assert tracking.counterpart is not None
    assert tracking.counterpart.display_name == "Chú Tư"
    assert tracking.status_history[0].to_status == "shopping"


@pytest.mark.asyncio
async def test_tracking_does_not_return_customer_as_their_own_counterpart():
    service = MarketplaceService(OpenOrderTrackingRepository())  # type: ignore[arg-type]

    tracking = await service.get_order_tracking(UUID(REQUEST_ID), USER_ID)

    assert tracking.role == "customer"
    assert tracking.counterpart is None


@pytest.mark.asyncio
async def test_order_detail_is_available_to_assigned_shopper():
    service = MarketplaceService(ParticipantDetailRepository())  # type: ignore[arg-type]

    detail = await service.get_order_detail(
        UUID(REQUEST_ID), USER_ID, latitude=10.7798, longitude=106.7009,
    )

    assert detail.role == "shopper"
    assert detail.status == "accepted"
    assert detail.owner_display_name == "Cô Lan"
    assert detail.items[0].name == "Cam sành"


@pytest.mark.asyncio
async def test_release_accepted_request_uses_transaction_rpc():
    repository = ActionRepository()
    service = MarketplaceService(repository)  # type: ignore[arg-type]

    result = await service.release_accepted_request(UUID(REQUEST_ID), "access-token")

    assert repository.function == "release_accepted_request"
    assert repository.payload == {"target_request_id": REQUEST_ID}
    assert result.status == "open"


class NoCoordinatesRepository(FakeRepository):
    async def select(self, table, *, params):
        rows = await super().select(table, params=params)
        if table == 'shopping_requests':
            for row in rows:
                row['delivery_latitude'] = None
                row['delivery_longitude'] = None
        return rows


@pytest.mark.asyncio
async def test_explore_without_order_coordinates():
    service = MarketplaceService(NoCoordinatesRepository())
    rows = await service.list_explore_requests(USER_ID, query=None, latitude=10.78, longitude=106.70, limit=10, radius_meters=None)
    assert len(rows) == 1 and rows[0].distance_meters is None
    nearby = await service.list_explore_requests(USER_ID, query=None, latitude=10.78, longitude=106.70, limit=10, radius_meters=3000)
    assert nearby == []
    detail = await service.get_explore_request(UUID(REQUEST_ID), USER_ID, latitude=10.78, longitude=106.70)
    assert detail.distance_meters is None


@pytest.mark.asyncio
@pytest.mark.parametrize('status', ['delivered', 'completed'])
async def test_delivery_confirmation_uses_user_transaction(status):
    from app.schemas.orders import TransitionOrderBody
    repository = ActionRepository()
    body = TransitionOrderBody(status=status)
    result = await MarketplaceService(repository).transition_request(
        UUID(REQUEST_ID), body.status, 'access-token',
    )
    assert repository.function == 'transition_request'
    assert repository.payload == {'target_request_id': REQUEST_ID, 'target_status': status}
    assert result.status == status


@pytest.mark.asyncio
async def test_cancel_unaccepted_order_uses_existing_atomic_transition():
    repository = ActionRepository()
    result = await MarketplaceService(repository).transition_request(UUID(REQUEST_ID), 'cancelled', 'access-token')
    assert repository.function == 'transition_request'
    assert repository.payload == {'target_request_id': REQUEST_ID, 'target_status': 'cancelled'}
    assert result.status == 'cancelled'


@pytest.mark.asyncio
async def test_cancel_race_returns_conflict():
    from fastapi import HTTPException
    from app.repositories.supabase import SupabaseError
    class Rejected(ActionRepository):
        async def rpc_as_user(self, *args, **kwargs):
            raise SupabaseError('invalid_status_transition')
    with pytest.raises(HTTPException) as error:
        await MarketplaceService(Rejected()).transition_request(UUID(REQUEST_ID), 'cancelled', 'token')
    assert error.value.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize('scope,expected', [('active','not.in.(completed,cancelled)'), ('history','in.(completed,cancelled)')])
async def test_order_scope_filters_before_limit(scope, expected):
    class EmptyRepository:
        def __init__(self): self.calls = []
        async def select(self, table, *, params):
            self.calls.append((table, params))
            return []
    repository = EmptyRepository()
    assert await MarketplaceService(repository).list_orders(USER_ID, limit=50, scope=scope) == []
    request_query = next(params for table, params in repository.calls if table == 'shopping_requests')
    assert request_query['status'] == expected
    assert request_query['customer_id'] == f'eq.{USER_ID}'


async def test_nearest_requests_use_device_coordinates_and_radius():
    class LocatedRepository(FakeRepository):
        async def select(self, table, *, params):
            rows = await super().select(table, params=params)
            if table == 'shopping_requests':
                base = rows[0]
                return [
                    {**base, 'id': '00000000-0000-0000-0000-000000000001', 'delivery_latitude': 10.79},
                    {**base, 'id': '00000000-0000-0000-0000-000000000002', 'delivery_latitude': None, 'delivery_longitude': None},
                    {**base, 'id': '00000000-0000-0000-0000-000000000003', 'delivery_latitude': 10.781},
                    {**base, 'id': '00000000-0000-0000-0000-000000000004', 'delivery_latitude': 11.0},
                ]
            return rows

    service = MarketplaceService(LocatedRepository())
    results = await service.list_explore_requests(
        USER_ID, query=None, latitude=10.78, longitude=106.70, limit=20, radius_meters=3000,
    )
    assert [str(row.id)[-1] for row in results] == ['3', '1']
    assert results[0].distance_meters == pytest.approx(111.2, abs=1)
    no_gps = await service.list_explore_requests(
        USER_ID, query=None, latitude=None, longitude=None, limit=20, radius_meters=3000,
    )
    assert len(no_gps) == 4
    assert all(row.distance_meters is None for row in no_gps)


async def test_home_does_not_use_saved_address_as_current_gps():
    class HomeRepository(FakeRepository):
        async def select(self, table, *, params):
            if table == 'addresses':
                return [{'ward': 'Phường Sài Gòn', 'district': None, 'city': 'TP. Hồ Chí Minh',
                         'latitude': 10.78, 'longitude': 106.70}]
            return await super().select(table, params=params)

    service = MarketplaceService(HomeRepository())
    without_gps = await service.get_home_dashboard(USER_ID, nearby_limit=5)
    assert without_gps.nearby_requests[0].distance_meters is None
    with_gps = await service.get_home_dashboard(USER_ID, nearby_limit=5, latitude=10.781, longitude=106.70)
    assert with_gps.nearby_requests[0].distance_meters == pytest.approx(111.2, abs=1)


class HomeRankingRepository(FakeRepository):
    # In publication order, newest first.
    candidates = (
        ('Thiếu tọa độ', None, 5.0, 40),
        ('Ngoài bán kính', 3_010, 5.0, 40),
        ('Xa hơn', 2_800, 5.0, 40),
        ('Nhiều đánh giá', 750, 4.8, 20),
        ('Ít đánh giá', 720, 5.0, 1),
        ('Tài khoản mới', 700, 0.0, 0),
    )

    async def select(self, table, *, params):
        rows = await super().select(table, params=params)
        if table == 'shopping_requests':
            assert params['status'] == 'eq.open'
            assert params['customer_id'] == f'neq.{USER_ID}'
            return [
                {**rows[0], 'id': str(UUID(int=index)), 'customer_id': str(UUID(int=index + 100)),
                 'title': title, 'published_at': f'2026-09-13T08:{60 - index:02}:00Z',
                 'delivery_latitude': degrees(distance / 6_371_000) if distance is not None else None,
                 'delivery_longitude': 0 if distance is not None else None}
                for index, (title, distance, _, _) in enumerate(self.candidates, 1)
            ]
        if table == 'profiles':
            if params.get('id') == f'eq.{USER_ID}':
                return [{**rows[0], 'id': str(USER_ID)}]
            return [
                {**rows[0], 'id': str(UUID(int=index + 100)), 'average_rating': mean, 'rating_count': count}
                for index, (_, _, mean, count) in enumerate(self.candidates, 1)
            ]
        return rows


async def test_home_ranks_by_review_count_and_rating_before_limit():
    service = MarketplaceService(HomeRankingRepository())

    home = await service.get_home_dashboard(USER_ID, nearby_limit=5, latitude=0, longitude=0)
    assert [order.title for order in home.nearby_requests] == [
        'Nhiều đánh giá', 'Tài khoản mới', 'Ít đánh giá', 'Xa hơn',
    ]
    assert [order.distance_meters for order in home.nearby_requests] == pytest.approx([750, 700, 720, 2800])

    limited = await service.get_home_dashboard(USER_ID, nearby_limit=1, latitude=0, longitude=0)
    assert limited.nearby_requests == home.nearby_requests[:1]

    explore = await service.list_explore_requests(
        USER_ID, query=None, latitude=0, longitude=0, limit=1, radius_meters=3_000,
    )
    assert explore[0].title == 'Tài khoản mới'


async def test_home_without_gps_prioritizes_newest_order():
    home = await MarketplaceService(HomeRankingRepository()).get_home_dashboard(USER_ID, nearby_limit=2)
    assert [order.title for order in home.nearby_requests] == ['Thiếu tọa độ', 'Ngoài bán kính']
    assert all(order.distance_meters is None for order in home.nearby_requests)


@pytest.mark.parametrize('query,expected', [
    ('TRAI CAY', True), ('  cam   sanh  ', True), ('co lan', True),
    ('sanh lan', True), ('sa\u0300nh', True), ('cam chuoi', False),
    ('   ', True), ('%_', False),
])
async def test_explore_vietnamese_search(query, expected):
    rows = await MarketplaceService(FakeRepository()).list_explore_requests(
        USER_ID, query=query, latitude=None, longitude=None, limit=20, radius_meters=3000,
    )
    assert bool(rows) is expected


async def test_explore_search_description_and_vietnamese_d():
    class DescriptionRepository(FakeRepository):
        async def select(self, table, *, params):
            rows = await super().select(table, params=params)
            if table == 'shopping_requests':
                rows[0]['description'] = 'Đồ ăn cho bữa tối'
            return rows
    rows = await MarketplaceService(DescriptionRepository()).list_explore_requests(
        USER_ID, query='DO AN toi', latitude=None, longitude=None, limit=20, radius_meters=3000,
    )
    assert len(rows) == 1


async def test_explore_search_keeps_radius_and_active_profile_checks():
    assert await MarketplaceService(FakeRepository()).list_explore_requests(
        USER_ID, query='cam sanh', latitude=11.0, longitude=106.70, limit=20, radius_meters=3000,
    ) == []

    class InactiveRepository(FakeRepository):
        async def select(self, table, *, params):
            rows = await super().select(table, params=params)
            if table == 'profiles':
                rows[0]['account_status'] = 'suspended'
            return rows
    assert await MarketplaceService(InactiveRepository()).list_explore_requests(
        USER_ID, query='cam', latitude=None, longitude=None, limit=20, radius_meters=3000,
    ) == []


async def test_explore_finds_matches_beyond_first_hundred_orders():
    class PagedRepository(FakeRepository):
        def __init__(self):
            self.offsets = []

        async def select(self, table, *, params):
            rows = await super().select(table, params=params)
            if table == 'shopping_requests':
                self.offsets.append(int(params['offset']))
                assert params['status'] == 'eq.open'
                assert params['customer_id'] == f'neq.{USER_ID}'
                if params['offset'] == '0':
                    return [{**rows[0], 'id': str(UUID(int=index + 1)), 'title': 'Không phù hợp'}
                            for index in range(100)]
                return [{**rows[0], 'title': 'Đơn cần tìm'}]
            return rows

    repository = PagedRepository()
    rows = await MarketplaceService(repository).list_explore_requests(
        USER_ID, query='don tim', latitude=None, longitude=None, limit=1, radius_meters=3000,
    )
    assert [str(row.id) for row in rows] == [REQUEST_ID]
    assert repository.offsets == [0, 100]


class AreaRepository(FakeRepository):
    async def select_one(self, table, *, params):
        if table == 'provinces':
            if params['code'] == 'eq.48':
                return {'code': '48', 'name': 'Đà Nẵng', 'full_name': 'Thành phố Đà Nẵng'}
            return None
        if table == 'wards':
            if params['code'] == 'eq.20194' and params['province_code'] == 'eq.48':
                return {'code': '20194', 'name': 'Hải Châu', 'full_name': 'Phường Hải Châu'}
            return None
        return await super().select_one(table, params=params)

    async def select(self, table, *, params):
        rows = await super().select(table, params=params)
        if table == 'shopping_requests':
            base = rows[0]
            return [
                {**base, 'id': str(UUID(int=1)), 'delivery_city': 'Thành phố Đà Nẵng',
                 'delivery_ward': 'Phường Hải Châu', 'delivery_latitude': None, 'delivery_longitude': None},
                {**base, 'id': str(UUID(int=2)), 'delivery_city': 'Đà Nẵng',
                 'delivery_ward': 'Thanh Khê'},
                {**base, 'id': str(UUID(int=3)), 'delivery_city': 'Đà Nẵng',
                 'delivery_ward': 'Hải Châu'},
                {**base, 'id': str(UUID(int=4)), 'delivery_city': 'Hà Nội',
                 'delivery_ward': 'Hải Châu'},
            ]
        return rows


async def test_explore_area_uses_delivery_snapshot_without_gps_or_radius():
    service = MarketplaceService(AreaRepository())
    rows = await service.list_explore_requests(
        USER_ID, query=None, latitude=21.0, longitude=105.8,
        limit=20, radius_meters=3000, province_code='48',
    )
    assert {str(row.id)[-1] for row in rows} == {'1', '2', '3'}
    assert any(row.distance_meters is None for row in rows)
    rows = await service.list_explore_requests(
        USER_ID, query=None, latitude=None, longitude=None,
        limit=20, radius_meters=3000, province_code='48', ward_code='20194',
    )
    assert [str(row.id)[-1] for row in rows] == ['1', '3']
    assert all(row.distance_meters is None for row in rows)


async def test_explore_area_and_keyword_combine_before_result_limit():
    rows = await MarketplaceService(AreaRepository()).list_explore_requests(
        USER_ID, query='trai cay', latitude=None, longitude=None,
        limit=1, radius_meters=3000, province_code='48', ward_code='20194',
    )
    assert [str(row.id)[-1] for row in rows] == ['1']
    assert await MarketplaceService(AreaRepository()).list_explore_requests(
        USER_ID, query='khong ton tai', latitude=None, longitude=None,
        limit=20, radius_meters=3000, province_code='48',
    ) == []


@pytest.mark.parametrize('province,ward', [(None, '20194'), ('99', None), ('48', '99999')])
async def test_explore_rejects_invalid_administrative_selection(province, ward):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        await MarketplaceService(AreaRepository()).list_explore_requests(
            USER_ID, query=None, latitude=None, longitude=None, limit=20,
            radius_meters=3000, province_code=province, ward_code=ward,
        )
    assert error.value.status_code == 422


def test_explore_http_area_contract_and_validation():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1.endpoints.explore import router
    from app.dependencies.auth import get_current_user
    from app.dependencies.repositories import get_repository
    from app.models.user import CurrentUser
    app = FastAPI()
    app.include_router(router, prefix='/api/v1')
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, 'test-token')
    app.dependency_overrides[get_repository] = lambda: AreaRepository()
    with TestClient(app) as client:
        result = client.get('/api/v1/explore', params={
            'province_code': '48', 'ward_code': '20194', 'query': 'trai cay',
            'latitude': 21.0, 'longitude': 105.8,
        })
        assert result.status_code == 200
        assert {row['deliveryWard'] for row in result.json()} == {'Phường Hải Châu', 'Hải Châu'}
        assert client.get('/api/v1/explore?province_code=abc').status_code == 422
        assert client.get('/api/v1/explore?ward_code=20194').status_code == 422
        assert client.get('/api/v1/explore?province_code=48&ward_code=99999').status_code == 422
