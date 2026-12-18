# KB Sync Assistant

Automated knowledge-base scraper, Gemini File Search Store uploader, and daily delta-sync job.

## Setup

1. Create and activate a Python 3.11+ virtual environment, then install dependencies:
   ```bash
   python -m venv .venv
   # Windows (Git Bash): source .venv/Scripts/activate | Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Copy the environment template and set your Gemini API key:
   ```bash
   cp .env.sample .env
   # Set GEMINI_API_KEY=... in .env
   ```

## Chunking Strategy

- Articles are normalized from Zendesk Help Center API HTML into clean Markdown (`src/scraper.py`), preserving headings, fenced code blocks, and links while stripping navigation, scripts, and ads.
- Each `<slug>.md` file prepends `Article URL`, `Article ID`, and `Updated At` headers so retrieved chunks retain source URLs for citation.
- **Chunking:** Gemini File Search indexes documents using `white_space_config` (`max_tokens_per_chunk=500`, `max_overlap_tokens=50`), mirrored deterministically by `src/chunker.py` for embedded chunk logging. A 500-token window keeps multi-step guides intact while 50-token overlap preserves context across boundaries.

## How to Run Locally & via Docker

- **Run full scrape + delta sync once:**
  ```bash
  python main.py
  ```
- **Query the assistant:**
  ```bash
  python -m src.ask "How do I add a YouTube video?"
  ```
- **Run unit tests:**
  ```bash
  pytest -v
  ```
- **Run with Docker (single run, exits 0):**
  ```bash
  docker build -t kb-sync-assistant:latest .
  docker run --rm -e API_KEY="YOUR_GEMINI_API_KEY" kb-sync-assistant:latest main.py
  ```

## Daily Job Logs

Scheduled daily at `01:00 UTC` via GitHub Actions (`.github/workflows/daily-sync.yml`), which builds the `Dockerfile`, runs `main.py`, and archives `daily-sync-log`:

- Latest verified run: [Daily KB Sync #1](https://github.com/phongperry1/kb-sync-assistant/actions/runs/50310564047/job/155187496983)
- Workflow run history: [Daily KB Sync Workflow](https://github.com/phongperry1/kb-sync-assistant/actions/workflows/daily-sync.yml)

## Assistant Screenshot

![Assistant answering "How do I add a YouTube video?" with Article URL citation](docs/screenshot.png)
