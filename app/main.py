"""FastAPI application for GitHub Repository Summarizer."""

import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.context_builder import build_llm_context, select_files_to_fetch
from app.github_client import (
    GitHubClientError,
    fetch_default_branch,
    fetch_file_contents,
    fetch_repo_tree,
    parse_repo_url,
)
from app.llm_client import LLMError, create_client, generate_summary
from app.schemas import SummarizeRequest, SummarizeResponse

# --- Configuration ---

load_dotenv()

NEBIUS_API_KEY = os.environ.get("NEBIUS_API_KEY")
NEBIUS_BASE_URL = "https://api.tokenfactory.nebius.com/v1/"
NEBIUS_MODEL = os.environ.get(
    "NEBIUS_MODEL", "Qwen/Qwen3-235B-A22B-Instruct-2507"
)
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")

if not NEBIUS_API_KEY:
    raise RuntimeError(
        "NEBIUS_API_KEY environment variable is required. "
        "Set it before starting the application."
    )

# --- App setup ---

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("repo_summarizer")

app = FastAPI(
    title="GitHub Repository Summarizer",
    description="Fetches a GitHub repo and generates an LLM-powered summary.",
    version="1.0.0",
)

llm_client = create_client(api_key=NEBIUS_API_KEY, base_url=NEBIUS_BASE_URL)


# --- Exception handlers ---


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    """Convert Pydantic validation errors to the required error format."""
    errors = exc.errors()
    if errors:
        msg = errors[0].get("msg", "Validation error")
        # Strip Pydantic's "Value error, " prefix for cleaner messages
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
    else:
        msg = "Validation error"
    return JSONResponse(
        status_code=400,
        content={"status": "error", "message": msg},
    )


@app.exception_handler(GitHubClientError)
async def github_error_handler(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={"status": "error", "message": exc.message},
    )


@app.exception_handler(LLMError)
async def llm_error_handler(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={"status": "error", "message": exc.message},
    )


# --- Endpoint ---


@app.post("/summarize", response_model=SummarizeResponse)
async def summarize_repo(request: SummarizeRequest) -> SummarizeResponse:
    """Summarize a GitHub repository using LLM analysis."""
    # 1. Parse URL
    repo_info = parse_repo_url(request.github_url)
    logger.info("Summarizing %s/%s", repo_info.owner, repo_info.repo)

    # 2. Fetch default branch
    branch = await fetch_default_branch(
        repo_info.owner, repo_info.repo, github_token=GITHUB_TOKEN
    )

    # 3. Fetch file tree
    tree = await fetch_repo_tree(
        repo_info.owner, repo_info.repo, branch=branch, github_token=GITHUB_TOKEN
    )

    # 4. Select files to fetch
    files_to_fetch = select_files_to_fetch(tree)
    if not files_to_fetch:
        raise GitHubClientError(
            "No readable source files found in repository.", 400
        )

    logger.info(
        "Selected %d files to fetch for %s/%s",
        len(files_to_fetch),
        repo_info.owner,
        repo_info.repo,
    )

    # 5. Fetch file contents
    file_contents = await fetch_file_contents(
        repo_info.owner,
        repo_info.repo,
        branch,
        files_to_fetch,
        github_token=GITHUB_TOKEN,
    )
    if not file_contents:
        raise GitHubClientError(
            "Could not fetch any file contents from repository.", 400
        )

    # 6. Build context
    context = build_llm_context(
        repo_info.owner, repo_info.repo, tree, file_contents
    )

    # 7. Generate summary
    result = await generate_summary(
        client=llm_client,
        context=context,
        model=NEBIUS_MODEL,
    )

    logger.info("Successfully summarized %s/%s", repo_info.owner, repo_info.repo)
    return result
