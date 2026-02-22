"""Tests for request/response schema validation."""

import pytest
from pydantic import ValidationError

from app.schemas import SummarizeRequest, SummarizeResponse


# --- Valid URLs ---


class TestValidURLs:
    def test_standard_url(self):
        req = SummarizeRequest(github_url="https://github.com/psf/requests")
        assert req.github_url == "https://github.com/psf/requests"

    def test_trailing_slash_stripped(self):
        req = SummarizeRequest(github_url="https://github.com/psf/requests/")
        assert req.github_url == "https://github.com/psf/requests"

    def test_whitespace_stripped(self):
        req = SummarizeRequest(github_url="  https://github.com/psf/requests  ")
        assert req.github_url == "https://github.com/psf/requests"

    def test_http_url(self):
        req = SummarizeRequest(github_url="http://github.com/psf/requests")
        assert req.github_url == "http://github.com/psf/requests"

    def test_hyphenated_names(self):
        req = SummarizeRequest(github_url="https://github.com/gin-gonic/gin")
        assert req.github_url == "https://github.com/gin-gonic/gin"

    def test_dotted_repo_name(self):
        req = SummarizeRequest(github_url="https://github.com/user/repo.js")
        assert req.github_url == "https://github.com/user/repo.js"


# --- Invalid URLs ---


class TestInvalidURLs:
    def test_not_a_url(self):
        with pytest.raises(ValidationError):
            SummarizeRequest(github_url="not-a-url")

    def test_empty_string(self):
        with pytest.raises(ValidationError):
            SummarizeRequest(github_url="")

    def test_wrong_domain(self):
        with pytest.raises(ValidationError):
            SummarizeRequest(github_url="https://gitlab.com/user/repo")

    def test_missing_repo(self):
        with pytest.raises(ValidationError):
            SummarizeRequest(github_url="https://github.com/psf")

    def test_extra_path_segments(self):
        with pytest.raises(ValidationError):
            SummarizeRequest(github_url="https://github.com/psf/requests/tree/main")

    def test_missing_field(self):
        with pytest.raises(ValidationError):
            SummarizeRequest()


# --- Response model ---


class TestSummarizeResponse:
    def test_valid_response(self):
        resp = SummarizeResponse(
            summary="A test project",
            technologies=["Python", "FastAPI"],
            structure="Simple flat layout",
        )
        assert resp.summary == "A test project"
        assert resp.technologies == ["Python", "FastAPI"]

    def test_empty_technologies_list(self):
        resp = SummarizeResponse(
            summary="A project",
            technologies=[],
            structure="Flat",
        )
        assert resp.technologies == []
