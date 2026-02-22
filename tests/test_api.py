"""Integration tests for the /summarize endpoint.

Tests marked with @pytest.mark.live hit real GitHub + LLM APIs.
Run them with: pytest -m live
"""

import os
from unittest.mock import AsyncMock, patch

import pytest
from dotenv import load_dotenv
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.schemas import SummarizeResponse

# Load .env first so a real key is picked up if present,
# then fall back to a dummy key so the app can import for non-live tests.
load_dotenv()
os.environ.setdefault("NEBIUS_API_KEY", "test-key")


@pytest.fixture()
def client():
    """Async test client for the FastAPI app."""
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test")


# --- Error cases (no external calls needed) ---


class TestErrorHandling:
    @pytest.mark.asyncio
    async def test_invalid_url_returns_400(self, client):
        resp = await client.post(
            "/summarize",
            json={"github_url": "not-a-url"},
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["status"] == "error"
        assert "Invalid GitHub repository URL" in body["message"]

    @pytest.mark.asyncio
    async def test_missing_field_returns_400(self, client):
        resp = await client.post("/summarize", json={})
        assert resp.status_code == 400
        body = resp.json()
        assert body["status"] == "error"

    @pytest.mark.asyncio
    async def test_empty_body_returns_400(self, client):
        resp = await client.post(
            "/summarize",
            content="not json",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 400 or resp.status_code == 422

    @pytest.mark.asyncio
    async def test_nonexistent_repo_returns_404(self, client):
        resp = await client.post(
            "/summarize",
            json={"github_url": "https://github.com/nonexistent-xyz999/no-repo-abc"},
        )
        assert resp.status_code == 404
        body = resp.json()
        assert body["status"] == "error"
        assert "not found" in body["message"].lower()

    @pytest.mark.asyncio
    async def test_wrong_domain_returns_400(self, client):
        resp = await client.post(
            "/summarize",
            json={"github_url": "https://gitlab.com/user/repo"},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_extra_path_returns_400(self, client):
        resp = await client.post(
            "/summarize",
            json={"github_url": "https://github.com/psf/requests/tree/main"},
        )
        assert resp.status_code == 400


# --- Mocked LLM integration tests ---


class TestWithMockedLLM:
    """Tests that hit real GitHub API but mock the LLM call."""

    @pytest.fixture()
    def mock_llm(self):
        fake_response = SummarizeResponse(
            summary="A test summary",
            technologies=["Python"],
            structure="Standard layout",
        )
        with patch("app.main.generate_summary", new_callable=AsyncMock) as mock:
            mock.return_value = fake_response
            yield mock

    @pytest.mark.asyncio
    async def test_valid_repo_returns_200(self, client, mock_llm):
        resp = await client.post(
            "/summarize",
            json={"github_url": "https://github.com/psf/requests"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "summary" in body
        assert "technologies" in body
        assert "structure" in body
        assert isinstance(body["technologies"], list)

    @pytest.mark.asyncio
    async def test_response_format_matches_spec(self, client, mock_llm):
        resp = await client.post(
            "/summarize",
            json={"github_url": "https://github.com/psf/requests"},
        )
        body = resp.json()
        # Must have exactly these 3 fields
        assert set(body.keys()) == {"summary", "technologies", "structure"}
        assert isinstance(body["summary"], str)
        assert isinstance(body["technologies"], list)
        assert isinstance(body["structure"], str)


# --- Live end-to-end tests (need real NEBIUS_API_KEY) ---


live = pytest.mark.skipif(
    os.environ.get("NEBIUS_API_KEY", "test-key") == "test-key",
    reason="NEBIUS_API_KEY not set — skipping live tests",
)


class TestLiveE2E:
    """Full end-to-end tests that call the real LLM.

    Run with a real NEBIUS_API_KEY:
        NEBIUS_API_KEY=your-key pytest -k TestLiveE2E -v
    """

    @live
    @pytest.mark.asyncio
    async def test_python_repo(self, client):
        resp = await client.post(
            "/summarize",
            json={"github_url": "https://github.com/psf/requests"},
            timeout=60,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["summary"]) > 50
        assert len(body["technologies"]) > 0
        assert len(body["structure"]) > 20

    @live
    @pytest.mark.asyncio
    async def test_node_repo(self, client):
        resp = await client.post(
            "/summarize",
            json={"github_url": "https://github.com/expressjs/express"},
            timeout=60,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["technologies"]) > 0

    @live
    @pytest.mark.asyncio
    async def test_go_repo(self, client):
        resp = await client.post(
            "/summarize",
            json={"github_url": "https://github.com/gin-gonic/gin"},
            timeout=60,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["technologies"]) > 0
