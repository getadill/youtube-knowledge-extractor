# youtube-knowledge-extractor

Automated YouTube transcript extraction pipeline using yt-dlp and YouTube APIs to clean, process, and export structured transcript datasets for downstream LLM and RAG workflows.

## What this project does

- Reads YouTube links from `youtube_links.txt` (private/local)
- Extracts video metadata and transcript text
- Writes a structured JSON knowledge base
- Writes JSONL training-ready records
- Stores progress so long runs can resume

## Project files

- `extraction_scrap.py`: main extraction pipeline
- `cleanup_links.py`: link loader and sanitizer
- `inspect_yta.py`: helper script for inspecting youtube-transcript-api behavior
- `youtube_links.txt`: private input list of YouTube URLs (ignored by git)
- `transcript_knowledge_base.json`: generated structured output
- `transcript_training_dataset.jsonl`: generated training records
- `extraction_progress.json`: generated resume/progress state

## Requirements

- Python 3.10+
- A valid YouTube Data API key

Install dependencies:

```bash
pip install -r requirements.txt
```

## Environment setup

Create a `.env` file in the project root:

```env
YOUTUBE_API_KEY=your_api_key_here
```

### How to get a YouTube Data API key

1. Set up a Google account
	- Go to https://console.cloud.google.com/.
	- If you do not have a Google account, click Create account and complete registration.
	- If you already have one, sign in.

2. Create a Google Cloud project
	- In Google Cloud Console, click the Project Dropdown near the top-left (next to the Google Cloud logo).
	- Click New Project in the top-right of the project modal.
	- Enter a project name (for example: YouTube Data Extractor), then click Create.

3. Enable YouTube Data API v3
	- In the left sidebar, open APIs & Services > Library.
	- Search for YouTube Data API v3.
	- Select YouTube Data API v3 from the results.
	- Click Enable.

4. Generate an API key
	- Open APIs & Services > Credentials.
	- Click + Create Credentials.
	- Select API key.
	- Copy the generated key.

5. Save the key in your local environment file
	- In the project root, create or edit the .env file and add:

```env
YOUTUBE_API_KEY=your_api_key_here
```

Optional proxy variables (if needed):

- `HTTP_PROXY`
- `HTTPS_PROXY`

## Run

Process all links:

```bash
python extraction_scrap.py
```

Process only a subset (useful for testing):

```bash
python extraction_scrap.py --limit 25
```

## Output behavior

- Results are written incrementally during processing.
- If interrupted, the script resumes using `extraction_progress.json`.
- Successful records are labeled `SUCCESS`.
- Failed records are labeled `FAILED` with error details.

## Git hygiene

The repository ignores local/generated artifacts through `.gitignore`, including:

- `.env`
- `.venv/`
- `__pycache__/`
- `youtube_links.txt`
- `transcript_knowledge_base.json`
- `extraction_progress.json`
- `transcript_training_dataset.jsonl`
