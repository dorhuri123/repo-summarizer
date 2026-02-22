"""GitHub API client for fetching repository tree and file contents."""

import asyncio
from dataclasses import dataclass

import httpx


@dataclass
class RepoInfo:
    owner: str
    repo: str


@dataclass
class TreeEntry:
    path: str
    type: str  # "blob" or "tree"
    size: int | None


class GitHubClientError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class RepoNotFoundError(GitHubClientError):
    def __init__(self):
        super().__init__(
            "Repository not found. It may be private or does not exist.", 404
        )


class RateLimitError(GitHubClientError):
    def __init__(self):
        super().__init__(
            "GitHub API rate limit exceeded. Try again later or set GITHUB_TOKEN.",
            429,
        )


class EmptyRepoError(GitHubClientError):
    def __init__(self):
        super().__init__("Repository appears to be empty.", 400)


def parse_repo_url(url: str) -> RepoInfo:
    """Extract owner and repo name from a GitHub URL."""
    parts = url.rstrip("/").split("/")
    return RepoInfo(owner=parts[-2], repo=parts[-1].removesuffix(".git"))


def _github_headers(token: str | None) -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


async def fetch_default_branch(
    owner: str,
    repo: str,
    github_token: str | None = None,
) -> str:
    """Fetch the default branch name for a repository."""
    url = f"https://api.github.com/repos/{owner}/{repo}"
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            resp = await client.get(url, headers=_github_headers(github_token))
    except httpx.HTTPError as e:
        raise GitHubClientError(f"Failed to connect to GitHub: {e}", 502) from e

    if resp.status_code == 404:
        raise RepoNotFoundError()
    if resp.status_code == 403 and resp.headers.get("x-ratelimit-remaining") == "0":
        raise RateLimitError()
    if resp.status_code != 200:
        raise GitHubClientError(
            f"GitHub API error: {resp.status_code}", resp.status_code
        )

    return resp.json()["default_branch"]


async def fetch_repo_tree(
    owner: str,
    repo: str,
    branch: str,
    github_token: str | None = None,
) -> list[TreeEntry]:
    """Fetch the full recursive file tree of a repository."""
    url = f"https://api.github.com/repos/{owner}/{repo}/git/trees/{branch}?recursive=1"
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            resp = await client.get(url, headers=_github_headers(github_token))
    except httpx.HTTPError as e:
        raise GitHubClientError(f"Failed to connect to GitHub: {e}", 502) from e

    if resp.status_code == 404:
        raise RepoNotFoundError()
    if resp.status_code == 403 and resp.headers.get("x-ratelimit-remaining") == "0":
        raise RateLimitError()
    if resp.status_code != 200:
        raise GitHubClientError(
            f"GitHub API error: {resp.status_code}", resp.status_code
        )

    data = resp.json()
    tree = data.get("tree", [])
    if not tree:
        raise EmptyRepoError()

    return [
        TreeEntry(
            path=entry["path"],
            type=entry["type"],
            size=entry.get("size"),
        )
        for entry in tree
    ]


async def fetch_file_contents(
    owner: str,
    repo: str,
    branch: str,
    file_paths: list[str],
    github_token: str | None = None,
    max_concurrent: int = 10,
) -> dict[str, str]:
    """Fetch raw content of multiple files concurrently.

    Returns dict mapping file_path -> file_content.
    Files that fail to fetch or are binary are silently skipped.
    """
    results: dict[str, str] = {}
    semaphore = asyncio.Semaphore(max_concurrent)

    async def _fetch_one(client: httpx.AsyncClient, path: str) -> None:
        url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"
        async with semaphore:
            try:
                resp = await client.get(url)
                if resp.status_code != 200:
                    return
                # Skip binary content
                content_type = resp.headers.get("content-type", "")
                if "text" not in content_type and "json" not in content_type and "xml" not in content_type and "yaml" not in content_type:
                    return
                text = resp.text
                # Heuristic: skip files with null bytes (binary)
                if "\x00" in text:
                    return
                results[path] = text
            except (httpx.HTTPError, UnicodeDecodeError):
                return

    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        tasks = [_fetch_one(client, path) for path in file_paths]
        await asyncio.gather(*tasks)

    return results
