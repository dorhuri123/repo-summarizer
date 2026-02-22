"""Tests for LLM response parsing."""

import json

import pytest

from app.llm_client import LLMError, _parse_llm_response


class TestParseLLMResponse:
    def test_valid_json(self):
        raw = json.dumps({
            "summary": "A project",
            "technologies": ["Python"],
            "structure": "Flat layout",
        })
        resp = _parse_llm_response(raw)
        assert resp.summary == "A project"
        assert resp.technologies == ["Python"]

    def test_json_with_markdown_fences(self):
        raw = '```json\n{"summary": "A project", "technologies": ["Go"], "structure": "Standard"}\n```'
        resp = _parse_llm_response(raw)
        assert resp.summary == "A project"

    def test_json_with_surrounding_text(self):
        raw = 'Here is the analysis:\n{"summary": "Test", "technologies": [], "structure": "Flat"}\nDone.'
        resp = _parse_llm_response(raw)
        assert resp.summary == "Test"

    def test_completely_invalid_raises(self):
        with pytest.raises(LLMError):
            _parse_llm_response("This is not JSON at all")

    def test_missing_field_raises(self):
        raw = json.dumps({"summary": "A project"})
        with pytest.raises(LLMError):
            _parse_llm_response(raw)

    def test_wrong_type_raises(self):
        raw = json.dumps({
            "summary": "A project",
            "technologies": "Python",  # should be list
            "structure": "Flat",
        })
        with pytest.raises(LLMError):
            _parse_llm_response(raw)
