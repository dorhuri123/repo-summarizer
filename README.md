# GitHub Repository Summarizer

A FastAPI service that takes a public GitHub repository URL and returns an LLM-generated summary of the project: what it does, what technologies are used, and how it's structured.

## Setup and Run

### Prerequisites

- Python 3.10+
- [uv](https://docs.astral.sh/uv/getting-started/installation/) package manager

### Installation

```bash
# Navigate to the project directory
cd nebius_project

# Install dependencies
uv sync
```

### Configuration

Set the required environment variable. You can either export it directly:

```bash
export NEBIUS_API_KEY="your-nebius-api-key"
```

Or create a `.env` file in the project root (see `.env.example`):

```bash
cp .env.example .env
# edit .env and fill in your key
```

Optional environment variables:

| Variable | Default | Description |
| --- | --- | --- |
| `NEBIUS_MODEL` | `Qwen/Qwen3-235B-A22B-Instruct-2507` | LLM model to use |
| `GITHUB_TOKEN` | (none) | GitHub token for higher API rate limits (60/hr without, 5000/hr with) |

### Start the server

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Test it

```bash
curl -X POST http://localhost:8000/summarize \
  -H "Content-Type: application/json" \
  -d '{"github_url": "https://github.com/psf/requests"}'
```

## Model Choice

I went with **Qwen3-235B-A22B-Instruct-2507** — it's one of the larger models on Nebius Token Factory and handles structured JSON output well. At ~$0.007 per request it felt like a good tradeoff between summary quality and cost.

## Repository Processing Approach

### What gets included

Files are selected using a priority scoring system:

1. **README files** (highest priority) — the primary source of project description
2. **Project definition files** (`package.json`, `pyproject.toml`, `Cargo.toml`, etc.) — reveal dependencies and technologies
3. **Container/deployment files** (`Dockerfile`, `docker-compose.yml`) — show deployment strategy
4. **CI/CD configs** (`.github/workflows/`) — reveal build/test infrastructure
5. **Build/lint configs** (`tsconfig.json`, `Makefile`, etc.) — tooling choices
6. **Entry points** (`main.py`, `app.js`, `index.ts`) — core application logic
7. **Source code** — general implementation files, shallower files preferred

### What gets skipped

- Binary files (images, fonts, archives, compiled artifacts)
- Lock files (`package-lock.json`, `yarn.lock`, `poetry.lock`)
- Generated/vendored directories (`node_modules/`, `dist/`, `build/`, `vendor/`, `__pycache__/`)
- Large data files (`.sqlite`, `.db`, `.bin`)
- Test/example/doc directories — still shown in the tree listing but their file contents aren't fetched, keeping the context focused on core code

### Context management

The main techniques used are **prioritization** and **truncation**:

- **Prioritization:** Files are scored by importance (README > project configs > source code) and added to the LLM context in that order. This ensures the most informative files are always included, even for large repos.
- **Truncation:** Individual files are capped (10K chars for README, 6K chars for others) and the total context budget is ~60K characters (~15K tokens). Once the budget is exhausted, remaining files are dropped.
- **Tree listing:** The full file tree (up to 300 entries) is always included so the LLM understands the project structure even for files whose content wasn't fetched.
- At most 20 files are fetched per request to keep the context focused and output concise.
