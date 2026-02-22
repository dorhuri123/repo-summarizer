"""Builds LLM context from repository tree and file contents."""

import os

from app.github_client import TreeEntry

# Directories excluded from everything (generated/vendored junk)
EXCLUDED_DIRS: set[str] = {
    ".git", "node_modules", "vendor", "dist", "build", "__pycache__",
    ".tox", ".mypy_cache", ".pytest_cache", "venv", ".venv", "env",
    "eggs", ".eggs", "bower_components", "jspm_packages",
    ".next", ".nuxt", "out", "coverage", ".nyc_output", "target",
}

# Directories excluded from content fetching (still shown in tree listing)
LOW_VALUE_DIRS: set[str] = {
    "test", "tests", "spec", "specs", "__tests__",
    "examples", "example", "samples", "fixtures",
    "benchmarks", "bench", "docs", "doc",
}

EXCLUDED_EXTENSIONS: set[str] = {
    ".lock", ".sum", ".min.js", ".min.css", ".map",
    # images
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".webp",
    # fonts
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    # archives / binary
    ".pdf", ".zip", ".tar", ".gz", ".bz2", ".7z", ".rar",
    ".exe", ".dll", ".so", ".dylib", ".o", ".a", ".class", ".jar",
    ".pyc", ".pyo", ".whl",
    # media
    ".mp3", ".mp4", ".avi", ".mov", ".wav",
    # data
    ".sqlite", ".db", ".bin", ".dat",
}

EXCLUDED_FILES: set[str] = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "Gemfile.lock", "poetry.lock", "composer.lock",
    "Cargo.lock", "go.sum", "flake.lock",
}

# Per-file character limits
MAX_FILE_CHARS = 6_000
MAX_README_CHARS = 10_000

# Total character budget (~15K tokens — tighter to produce focused output)
TOTAL_CHAR_BUDGET = 60_000

# Max files to fetch content for
MAX_FILES_TO_FETCH = 20

# Max entries in displayed tree
MAX_TREE_DISPLAY_ENTRIES = 300

# README filenames (case-insensitive matching done in score_file)
_README_NAMES = {"readme.md", "readme.rst", "readme.txt", "readme"}

# Project definition files
_PROJECT_FILES = {
    "package.json", "pyproject.toml", "setup.py", "setup.cfg",
    "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts",
    "Gemfile", "composer.json", "mix.exs", "deno.json", "deno.jsonc",
    "pubspec.yaml", "CMakeLists.txt",
}

# Container / deployment files
_CONTAINER_FILES = {
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml",
    "Containerfile",
}

# Build / lint config files
_CONFIG_FILES = {
    "tsconfig.json", "webpack.config.js", "webpack.config.ts",
    "vite.config.js", "vite.config.ts", "next.config.js", "next.config.mjs",
    "rollup.config.js", "esbuild.config.js",
    "Makefile", ".eslintrc.json", ".eslintrc.js", ".eslintrc.yml",
    "jest.config.js", "jest.config.ts", "vitest.config.ts",
    "tox.ini", "pytest.ini", "mypy.ini",
}

# Source code extensions
_SOURCE_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx",
    ".go", ".rs", ".java", ".kt", ".scala",
    ".rb", ".ex", ".exs", ".erl",
    ".cpp", ".c", ".h", ".hpp", ".cs",
    ".swift", ".m", ".dart", ".lua",
    ".sh", ".bash", ".zsh", ".fish",
    ".sql", ".r", ".R",
}

# Entry-point basenames (without extension)
_ENTRY_BASENAMES = {"main", "app", "index", "server", "cli", "manage"}


def _is_excluded(path: str) -> bool:
    """Check if a file path should be excluded entirely."""
    parts = path.split("/")
    for part in parts[:-1]:
        if part in EXCLUDED_DIRS:
            return True
    filename = parts[-1]
    if filename in EXCLUDED_FILES:
        return True
    _, ext = os.path.splitext(filename)
    if ext.lower() in EXCLUDED_EXTENSIONS:
        return True
    return False


def _is_low_value(path: str) -> bool:
    """Check if a file is in a low-value directory (tests, docs, examples)."""
    parts = path.split("/")
    for part in parts[:-1]:
        if part in LOW_VALUE_DIRS:
            return True
    return False


def filter_tree(tree: list[TreeEntry]) -> list[TreeEntry]:
    """Filter tree for content fetching — excludes junk AND low-value dirs."""
    return [
        entry for entry in tree
        if entry.type == "blob"
        and not _is_excluded(entry.path)
        and not _is_low_value(entry.path)
    ]


def score_file(path: str) -> int:
    """Compute a priority score for a file. Higher = more important."""
    filename = os.path.basename(path)
    filename_lower = filename.lower()
    _, ext = os.path.splitext(filename)
    ext_lower = ext.lower()
    depth = path.count("/")

    # README files — highest priority
    if filename_lower in _README_NAMES:
        return max(1, 100 - depth)

    # Project definition files
    if filename in _PROJECT_FILES:
        return max(1, 90 - depth)

    # Container / deployment
    if filename in _CONTAINER_FILES:
        return max(1, 80 - depth)

    # CI/CD configs
    if ".github/workflows" in path or filename in {
        ".gitlab-ci.yml", "Jenkinsfile", ".circleci/config.yml",
        ".travis.yml",
    }:
        return max(1, 70 - depth)

    # Build / lint configs
    if filename in _CONFIG_FILES:
        return max(1, 60 - depth)

    # Entry points (only shallow files, depth <= 2)
    basename_no_ext = os.path.splitext(filename)[0]
    if basename_no_ext in _ENTRY_BASENAMES and depth <= 2:
        return max(1, 50 - depth)

    # __init__.py at top level or src level
    if filename == "__init__.py" and depth <= 2:
        return max(1, 45 - depth)

    # Source code files
    if ext_lower in _SOURCE_EXTENSIONS:
        return max(1, 30 - depth)

    # Other markdown docs
    if ext_lower in {".md", ".rst"}:
        return max(1, 20 - depth)

    # Everything else
    return max(1, 10 - depth)


def select_files_to_fetch(
    tree: list[TreeEntry], max_files: int = MAX_FILES_TO_FETCH
) -> list[str]:
    """Select which files to fetch, ordered by priority (highest first)."""
    filtered = filter_tree(tree)
    scored = [(entry.path, score_file(entry.path)) for entry in filtered]
    scored.sort(key=lambda x: -x[1])
    return [path for path, _ in scored[:max_files]]


def format_tree_listing(
    tree: list[TreeEntry], max_entries: int = MAX_TREE_DISPLAY_ENTRIES
) -> str:
    """Format the repository tree as a readable text listing."""
    entries = [entry.path for entry in tree if entry.type == "blob"]
    entries.sort()

    if len(entries) <= max_entries:
        return "\n".join(entries)

    shown = entries[:max_entries]
    remaining = len(entries) - max_entries
    return "\n".join(shown) + f"\n... and {remaining} more files"


def _is_readme(path: str) -> bool:
    return os.path.basename(path).lower() in _README_NAMES


def build_llm_context(
    owner: str,
    repo: str,
    tree: list[TreeEntry],
    file_contents: dict[str, str],
    budget: int = TOTAL_CHAR_BUDGET,
) -> str:
    """Assemble the complete context string for the LLM prompt.

    Combines formatted tree listing and file contents, respecting
    the character budget. Files added in priority order until budget exhausted.
    """
    sections: list[str] = []
    remaining = budget

    # Header
    header = f"Repository: {owner}/{repo}\n"
    sections.append(header)
    remaining -= len(header)

    # File tree
    tree_text = "## File Tree\n" + format_tree_listing(tree) + "\n"
    if len(tree_text) > remaining:
        tree_text = tree_text[:remaining] + "\n... [tree truncated]\n"
    sections.append(tree_text)
    remaining -= len(tree_text)

    # File contents in priority order
    sections.append("\n## File Contents\n")
    remaining -= len("\n## File Contents\n")

    # Re-score and sort the fetched files by priority
    scored_paths = sorted(
        file_contents.keys(),
        key=lambda p: -score_file(p),
    )

    for path in scored_paths:
        if remaining <= 200:  # need at least some room
            break

        content = file_contents[path]
        max_chars = MAX_README_CHARS if _is_readme(path) else MAX_FILE_CHARS

        if len(content) > max_chars:
            content = content[:max_chars] + "\n... [truncated]"

        file_section = f"\n### {path}\n```\n{content}\n```\n"

        if len(file_section) > remaining:
            # Try truncating to fit
            available = remaining - len(f"\n### {path}\n```\n") - len("\n... [truncated]\n```\n")
            if available > 500:  # only include if meaningful content fits
                content = content[:available] + "\n... [truncated]"
                file_section = f"\n### {path}\n```\n{content}\n```\n"
            else:
                break

        sections.append(file_section)
        remaining -= len(file_section)

    return "".join(sections)
