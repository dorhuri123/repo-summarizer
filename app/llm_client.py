"""LLM client for generating repository summaries via Nebius Token Factory API."""

import asyncio
import json
import logging
import re

from openai import AsyncOpenAI
from app.schemas import SummarizeResponse

logger = logging.getLogger("repo_summarizer")


SYSTEM_PROMPT = """\
You analyze GitHub repositories and produce concise, high-level summaries.
You will receive a file tree and key file contents. Respond with a JSON object containing exactly three fields.

Rules:
- "summary": 2-3 sentences max. One sentence on what the project does, one on who it's for or why it exists. \
Keep it high-level — do NOT mention specific algorithms, implementation details, or internal components.
- "technologies": A technology is something you install, import, or run — \
programming languages, frameworks, libraries, databases, and runtime platforms. \
Good examples: "Python", "FastAPI", "urllib3", "PostgreSQL", "Docker", "Node.js", "Redis". \
NEVER list data/serialization formats (JSON, XML, YAML, HTML, CSV, Protobuf, MsgPack, TOML, BSON), \
protocols (HTTP, TLS, SSE, WebSocket, gRPC), package managers (npm, pip, Maven), \
or build tools (Makefile, CMake, Webpack). \
List each technology ONCE with short names. No version numbers.
- "structure": 1-2 sentences max. Describe the top-level directory layout and the main entry point. \
Do NOT describe individual files.

Example input (abbreviated):
Repository: rq/rq
## File Tree
rq/__init__.py
rq/cli.py
rq/worker.py
setup.py
README.md

Example output:
{"summary": "A lightweight task queue for Python that runs background jobs using Redis as a broker. Designed for developers who need simple, reliable async job processing without heavyweight frameworks.", "technologies": ["Python", "Redis", "Click"], "structure": "Core library code lives in the rq/ directory with the main entry point in cli.py. Tests and documentation are in separate top-level directories."}

This is just an example for format and tone. Adapt your answer to the actual repository — do not copy phrasing or structure from this example.

Respond ONLY with valid JSON. No markdown, no code fences, no text outside the JSON."""


class LLMError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def create_client(api_key: str, base_url: str) -> AsyncOpenAI:
    return AsyncOpenAI(api_key=api_key, base_url=base_url)


# Terms the LLM sometimes includes but aren't real "technologies"
_BLOCKED_TECHNOLOGIES: set[str] = {
    # Data / serialization formats
    "json", "xml", "yaml", "yml", "toml", "html", "css", "csv",
    "protobuf", "protocol buffers", "msgpack", "bson", "avro",
    # Protocols / concepts
    "http", "https", "tls", "ssl", "sse", "websocket", "websockets",
    "grpc", "rest", "restful", "tcp", "udp",
    # Package managers
    "npm", "pip", "yarn", "pnpm", "maven", "gradle", "cargo",
    "gem", "nuget", "composer", "go modules",
    # Build / config tools
    "makefile", "make", "cmake", "webpack", "vite", "rollup",
    "esbuild", "babel", "eslint", "prettier", "tsc",
    # VCS / CI
    "git", "github", "gitlab", "github actions", "ci/cd",
}


def _clean_technologies(technologies: list[str]) -> list[str]:
    """Remove non-technology terms and deduplicate (case-insensitive)."""
    if not isinstance(technologies, list):
        return technologies  # let Pydantic handle the type error
    seen: set[str] = set()
    cleaned: list[str] = []
    for tech in technologies:
        key = tech.lower().strip()
        if key in _BLOCKED_TECHNOLOGIES or key in seen:
            continue
        seen.add(key)
        cleaned.append(tech)
    return cleaned


def _parse_llm_response(raw_text: str) -> SummarizeResponse:
    """Parse raw LLM response text into a SummarizeResponse.

    Tries direct JSON parse first, then regex extraction as fallback.
    """
    # Attempt 1: direct parse
    try:
        data = json.loads(raw_text)
        data["technologies"] = _clean_technologies(data.get("technologies", []))
        return SummarizeResponse(**data)
    except (json.JSONDecodeError, TypeError, ValueError):
        pass

    # Attempt 2: extract JSON object with regex
    match = re.search(r"\{[\s\S]*\}", raw_text)
    if match:
        try:
            data = json.loads(match.group())
            data["technologies"] = _clean_technologies(data.get("technologies", []))
            return SummarizeResponse(**data)
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

    raise LLMError("Failed to parse LLM response into valid JSON.", status_code=500)


MAX_RETRIES = 3


async def _call_llm(
    client: AsyncOpenAI,
    context: str,
    model: str,
    temperature: float,
    max_tokens: int,
) -> str:
    """Make a single LLM API call and return raw response text."""
    try:
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": context},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
        )
    except Exception as e:
        # If response_format is not supported, retry without it
        if "response_format" in str(e).lower() or "unrecognized" in str(e).lower():
            response = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": context},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
        else:
            raise

    raw_text = response.choices[0].message.content
    if not raw_text:
        raise LLMError("LLM returned an empty response.", status_code=500)
    return raw_text


async def generate_summary(
    client: AsyncOpenAI,
    context: str,
    model: str,
    temperature: float = 0.2,
    max_tokens: int = 1024,
) -> SummarizeResponse:
    """Generate a repository summary with retry logic."""
    last_error: Exception | None = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            raw_text = await _call_llm(client, context, model, temperature, max_tokens)
            return _parse_llm_response(raw_text)
        except LLMError:
            raise  # parsing failures won't improve with retry
        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES:
                wait = 2**attempt
                logger.warning(
                    "LLM call attempt %d/%d failed: %s. Retrying in %ds...",
                    attempt,
                    MAX_RETRIES,
                    e,
                    wait,
                )
                await asyncio.sleep(wait)

    raise LLMError(f"LLM API error: {last_error}") from last_error
