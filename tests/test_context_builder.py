"""Tests for file filtering, scoring, and context assembly."""

from app.context_builder import (
    build_llm_context,
    filter_tree,
    format_tree_listing,
    score_file,
    select_files_to_fetch,
)
from app.github_client import TreeEntry


def _blob(path: str, size: int = 100) -> TreeEntry:
    return TreeEntry(path=path, type="blob", size=size)


def _tree_dir(path: str) -> TreeEntry:
    return TreeEntry(path=path, type="tree", size=None)


# --- Filtering ---


class TestFilterTree:
    def test_keeps_source_files(self):
        tree = [_blob("main.py"), _blob("src/app.ts"), _blob("README.md")]
        result = filter_tree(tree)
        assert len(result) == 3

    def test_excludes_node_modules(self):
        tree = [_blob("node_modules/lodash/index.js"), _blob("src/app.js")]
        result = filter_tree(tree)
        assert len(result) == 1
        assert result[0].path == "src/app.js"

    def test_excludes_binary_extensions(self):
        tree = [_blob("logo.png"), _blob("font.woff2"), _blob("main.py")]
        result = filter_tree(tree)
        assert len(result) == 1
        assert result[0].path == "main.py"

    def test_excludes_lock_files(self):
        tree = [
            _blob("package-lock.json"),
            _blob("yarn.lock"),
            _blob("poetry.lock"),
            _blob("package.json"),
        ]
        result = filter_tree(tree)
        assert len(result) == 1
        assert result[0].path == "package.json"

    def test_excludes_pycache(self):
        tree = [_blob("__pycache__/module.cpython-312.pyc"), _blob("app.py")]
        result = filter_tree(tree)
        assert len(result) == 1

    def test_excludes_venv(self):
        tree = [_blob(".venv/lib/site-packages/pip.py"), _blob("main.py")]
        result = filter_tree(tree)
        assert len(result) == 1

    def test_skips_tree_entries(self):
        tree = [_tree_dir("src"), _blob("src/main.py")]
        result = filter_tree(tree)
        assert len(result) == 1
        assert result[0].path == "src/main.py"


# --- Scoring ---


class TestScoreFile:
    def test_readme_highest(self):
        assert score_file("README.md") == 100

    def test_readme_case_insensitive(self):
        # README.rst at root should still score high
        assert score_file("README.rst") >= 90

    def test_package_json_high(self):
        assert score_file("package.json") == 90

    def test_pyproject_toml_high(self):
        assert score_file("pyproject.toml") == 90

    def test_dockerfile_above_source(self):
        assert score_file("Dockerfile") > score_file("src/utils.py")

    def test_shallow_source_beats_deep(self):
        assert score_file("app.py") > score_file("src/lib/deep/module.py")

    def test_entry_point_beats_regular_source(self):
        assert score_file("main.py") > score_file("utils.py")

    def test_nested_readme_lower_than_root(self):
        assert score_file("README.md") > score_file("docs/README.md")


# --- File selection ---


class TestSelectFilesToFetch:
    def test_respects_max_files(self):
        tree = [_blob(f"file{i}.py") for i in range(100)]
        result = select_files_to_fetch(tree, max_files=10)
        assert len(result) == 10

    def test_readme_always_first(self):
        tree = [
            _blob("src/utils.py"),
            _blob("README.md"),
            _blob("package.json"),
        ]
        result = select_files_to_fetch(tree)
        assert result[0] == "README.md"

    def test_config_before_source(self):
        tree = [
            _blob("src/deep/module.py"),
            _blob("pyproject.toml"),
        ]
        result = select_files_to_fetch(tree)
        assert result[0] == "pyproject.toml"


# --- Tree listing ---


class TestFormatTreeListing:
    def test_small_tree(self):
        tree = [_blob("a.py"), _blob("b.py")]
        text = format_tree_listing(tree)
        assert "a.py" in text
        assert "b.py" in text

    def test_truncation_message(self):
        tree = [_blob(f"file{i}.py") for i in range(10)]
        text = format_tree_listing(tree, max_entries=3)
        assert "... and 7 more files" in text


# --- Context building ---


class TestBuildLLMContext:
    def test_includes_repo_name(self):
        tree = [_blob("README.md")]
        contents = {"README.md": "# Hello"}
        ctx = build_llm_context("owner", "repo", tree, contents)
        assert "Repository: owner/repo" in ctx

    def test_includes_file_tree(self):
        tree = [_blob("README.md"), _blob("src/main.py")]
        contents = {"README.md": "# Hello"}
        ctx = build_llm_context("owner", "repo", tree, contents)
        assert "## File Tree" in ctx
        assert "src/main.py" in ctx

    def test_includes_file_contents(self):
        tree = [_blob("README.md")]
        contents = {"README.md": "# My Project\nSome description"}
        ctx = build_llm_context("owner", "repo", tree, contents)
        assert "# My Project" in ctx
        assert "Some description" in ctx

    def test_truncates_large_files(self):
        tree = [_blob("big.py")]
        contents = {"big.py": "x" * 50_000}
        ctx = build_llm_context("owner", "repo", tree, contents)
        assert "[truncated]" in ctx
        # Should not contain the full 50K chars
        assert len(ctx) < 50_000

    def test_respects_budget(self):
        tree = [_blob(f"file{i}.py") for i in range(20)]
        contents = {f"file{i}.py": "a" * 5000 for i in range(20)}
        ctx = build_llm_context("owner", "repo", tree, contents, budget=20_000)
        assert len(ctx) <= 20_500  # small buffer for headers
