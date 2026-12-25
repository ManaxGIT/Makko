import httpx
import pytest

from app.repositories.supabase import SupabaseError, SupabaseRepository


@pytest.mark.parametrize("code,message,retry,recovers", [
    ("PGRST303", "JWT issued at future", True, True),
    ("PGRST303", "JWT issued at future", True, False),
    ("PGRST303", "JWT expired", False, False),
    ("PGRST301", "Invalid JWT", False, False),
])
async def test_retry_only_the_temporary_postgrest_clock_error(code, message, retry, recovers):
    calls = []

    def handle(request):
        calls.append(request)
        if len(calls) == 2 and recovers:
            return httpx.Response(200, json=[{"id": "account"}])
        return httpx.Response(401, json={"code": code, "message": message})

    async with httpx.AsyncClient(base_url="https://example.test", transport=httpx.MockTransport(handle)) as client:
        repo = SupabaseRepository(client, "server-key", "public-key")
        if recovers:
            assert await repo.select_one("profiles", params={"id": "eq.account"}) == {"id": "account"}
        else:
            with pytest.raises(SupabaseError, match=r"401"):
                await repo.select_one("profiles", params={"id": "eq.account"})
    assert len(calls) == (2 if retry else 1)
    assert all(request.url == calls[0].url and request.headers["apikey"] == "server-key" for request in calls)
