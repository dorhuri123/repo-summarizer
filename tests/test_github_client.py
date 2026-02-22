"""Tests for GitHub client — URL parsing and error handling."""

import os
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from dotenv import load_dotenv

from app.github_client import (
    EmptyRepoError,
    GitHubClientError,
    RepoNotFoundError,
    fetch_default_branch,
    fetch_repo_tree,
    parse_repo_url,
)

load_dotenv()
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")


# --- URL parsing ---


class TestParseRepoURL:
    def test_standard_url(self):
        info = parse_repo_url("https://github.com/psf/requests")
        assert info.owner == "psf"
        assert info.repo == "requests"

    def test_trailing_slash(self):
        info = parse_repo_url("https://github.com/psf/requests/")
        assert info.owner == "psf"
        assert info.repo == "requests"

    def test_git_suffix_stripped(self):
        info = parse_repo_url("https://github.com/psf/requests.git")
        assert info.repo == "requests"

    def test_hyphenated_names(self):
        info = parse_repo_url("https://github.com/gin-gonic/gin")
        assert info.owner == "gin-gonic"
        assert info.repo == "gin"


# --- API error handling (hits real GitHub) ---


class TestFetchDefaultBranch:
    @pytest.mark.asyncio
    async def test_nonexistent_repo_raises_not_found(self):
        with pytest.raises(RepoNotFoundError):
            await fetch_default_branch("nonexistent-user-xyz999", "no-such-repo", github_token=GITHUB_TOKEN)

    @pytest.mark.asyncio
    async def test_valid_repo_returns_branch(self):
        branch = await fetch_default_branch("psf", "requests", github_token=GITHUB_TOKEN)
        assert isinstance(branch, str)
        assert len(branch) > 0


class TestFetchRepoTree:
    @pytest.mark.asyncio
    async def test_nonexistent_repo_raises_not_found(self):
        with pytest.raises(RepoNotFoundError):
            await fetch_repo_tree("nonexistent-user-xyz999", "no-such-repo", "main", github_token=GITHUB_TOKEN)

    @pytest.mark.asyncio
    async def test_valid_repo_returns_entries(self):
        tree = await fetch_repo_tree("psf", "requests", "main", github_token=GITHUB_TOKEN)
        assert len(tree) > 0
        # Should have both blobs and trees
        types = {e.type for e in tree}
        assert "blob" in types

    @pytest.mark.asyncio
    async def test_empty_tree_raises_empty_repo_error(self):
        """Mock the GitHub API to return an empty tree."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"tree": [], "truncated": False}

        mock_client = AsyncMock()
        mock_client.get.return_value = mock_response
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("app.github_client.httpx.AsyncClient", return_value=mock_client):
            with pytest.raises(EmptyRepoError):
                await fetch_repo_tree("owner", "repo", "main")


class TestNetworkErrors:
    @pytest.mark.asyncio
    async def test_fetch_branch_network_error(self):
        """Network failure should raise GitHubClientError with 502."""
        mock_client = AsyncMock()
        mock_client.get.side_effect = httpx.ConnectError("Connection refused")
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("app.github_client.httpx.AsyncClient", return_value=mock_client):
            with pytest.raises(GitHubClientError) as exc_info:
                await fetch_default_branch("owner", "repo")
            assert exc_info.value.status_code == 502
            assert "Failed to connect" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_fetch_tree_network_error(self):
        """Network failure should raise GitHubClientError with 502."""
        mock_client = AsyncMock()
        mock_client.get.side_effect = httpx.TimeoutException("Timed out")
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("app.github_client.httpx.AsyncClient", return_value=mock_client):
            with pytest.raises(GitHubClientError) as exc_info:
                await fetch_repo_tree("owner", "repo", "main")
            assert exc_info.value.status_code == 502
