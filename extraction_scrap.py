import json
import os
import re
import sys
import time
from pathlib import Path

import requests
import yt_dlp
from dotenv import load_dotenv
from youtube_transcript_api import YouTubeTranscriptApi, TranscriptsDisabled, NoTranscriptFound, VideoUnavailable
from youtube_transcript_api.proxies import GenericProxyConfig

from cleanup_links import load_clean_links

load_dotenv(Path(__file__).with_name(".env"))

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()
REQUEST_DELAY_SECONDS = 0.5
LINKS_FILE = os.path.join(SCRIPT_DIR, "youtube_links.txt")
PROGRESS_FILE = os.path.join(SCRIPT_DIR, "extraction_progress.json")
KNOWLEDGE_BASE_FILE = os.path.join(SCRIPT_DIR, "transcript_knowledge_base.json")
TRAINING_DATA_FILE = os.path.join(SCRIPT_DIR, "transcript_training_dataset.jsonl")


def clean_caption_text(raw_text: str) -> str:
    cleaned = re.sub(r"<[^>]+>", "", raw_text)
    cleaned = re.sub(r"^WEBVTT.*", "", cleaned, flags=re.IGNORECASE | re.MULTILINE)
    lines = []
    for line in cleaned.splitlines():
        line = line.strip()
        if not line:
            continue
        if re.match(r"^\d{2}:\d{2}:\d{2}\.\d{3}.*", line):
            continue
        if "-->" in line:
            continue
        if re.match(r"^\d+$", line):
            continue
        if line.startswith("NOTE"):
            continue
        lines.append(line)
    return " ".join(lines)


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract_plain_text_from_caption_payload(raw_text: str) -> str:
    if not raw_text:
        return ""

    try:
        payload = json.loads(raw_text)
    except Exception:
        payload = None

    if isinstance(payload, dict):
        events = payload.get("events") or []
        pieces = []
        for event in events:
            segs = event.get("segs") or []
            for seg in segs:
                utf8 = seg.get("utf8")
                if isinstance(utf8, str) and utf8.strip():
                    pieces.append(utf8.strip())
        if pieces:
            return normalize_text(" ".join(pieces))

    return normalize_text(clean_caption_text(raw_text))


def get_video_metadata(video_id: str):
    if not YOUTUBE_API_KEY:
        return None

    url = "https://www.googleapis.com/youtube/v3/videos"
    params = {
        "part": "snippet,contentDetails,status",
        "id": video_id,
        "key": YOUTUBE_API_KEY,
    }

    try:
        response = requests.get(url, params=params, timeout=20)
        response.raise_for_status()
        payload = response.json()
        if payload.get("items"):
            return payload["items"][0]
    except Exception:
        return None

    return None


def extract_transcript_with_yt_dlp(video_id: str):
    ydl_opts = {
        "skip_download": True,
        "quiet": True,
        "no_warnings": True,
        "extractor_args": {"youtube": {"player_client": ["android"]}},
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    except Exception:
        return None

    caption_sources = info.get("automatic_captions") or info.get("subtitles") or {}
    preferred_languages = ["en", "en-US", "en-GB", "en-CA"]

    for lang in preferred_languages:
        if lang in caption_sources:
            for fmt in caption_sources[lang]:
                url = fmt.get("url")
                if not url:
                    continue
                try:
                    response = requests.get(url, timeout=30)
                    response.raise_for_status()
                    text = response.text
                    if text:
                        return extract_plain_text_from_caption_payload(text)
                except Exception:
                    continue
    return None


raw_links = load_clean_links(LINKS_FILE)

if not raw_links:
    raise SystemExit("No valid links were found in youtube_links.txt")


def load_progress_state(progress_path: str, total_links: int):
    if not os.path.exists(progress_path):
        return 0, 0

    try:
        with open(progress_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return 0, 0

    if isinstance(payload, dict):
        next_index = payload.get("next_index", 0)
        completed_count = payload.get("completed_count", 0)
    else:
        next_index = int(payload)
        completed_count = 0

    next_index = max(0, min(int(next_index), total_links))
    completed_count = max(0, int(completed_count))
    return next_index, completed_count


def save_progress_state(progress_path: str, completed_count: int, next_index: int, total_links: int) -> None:
    payload = {
        "completed_count": max(0, completed_count),
        "next_index": max(0, min(next_index, total_links)),
    }
    with open(progress_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)


def extract_video_id(url_or_id):
    """Extracts the 11-character video ID from a YouTube link or raw ID."""
    match = re.search(r"(?:v=|\/)([0-9A-Za-z_-]{11})", url_or_id)
    return match.group(1) if match else url_or_id.strip()


def load_existing_dataset(output_path: str, total_links: int):
    if not os.path.exists(output_path):
        return {}

    try:
        with open(output_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return {}

    if not isinstance(payload, list):
        return {}

    dataset_by_index = {}
    for idx, item in enumerate(payload):
        if not isinstance(item, dict):
            continue
        link_index = item.get("link_index")
        if link_index is None:
            link_index = idx
        try:
            link_index = int(link_index)
        except (TypeError, ValueError):
            continue
        if 0 <= link_index < total_links:
            dataset_by_index[link_index] = item
    return dataset_by_index


def build_ordered_dataset(dataset_by_index, total_links):
    ordered = []
    for index in range(total_links):
        if index in dataset_by_index:
            ordered.append(dataset_by_index[index])
    return ordered


def write_results(output_path, dataset_by_index, total_links):
    ordered_dataset = build_ordered_dataset(dataset_by_index, total_links)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(ordered_dataset, f, indent=2, ensure_ascii=False)


def write_training_data(output_path, dataset_by_index, total_links):
    records = []
    for item in build_ordered_dataset(dataset_by_index, total_links):
        if item.get("status") != "SUCCESS":
            continue
        transcript = item.get("transcript") or ""
        title = item.get("title") or ""
        if not transcript:
            continue
        record = {
            "id": item.get("video_id"),
            "title": title,
            "url": item.get("url"),
            "text": f"Title: {title}\n\nTranscript:\n{transcript}"
        }
        records.append(record)

    with open(output_path, "w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


limit = None
if len(sys.argv) > 1 and sys.argv[1] == "--limit":
    if len(sys.argv) < 3:
        raise SystemExit("Usage: python extraction_scrap.py --limit <number>")
    limit = int(sys.argv[2])

output_file = KNOWLEDGE_BASE_FILE
dataset_by_index = load_existing_dataset(output_file, len(raw_links))

start_index, completed_count = load_progress_state(PROGRESS_FILE, len(raw_links))
if start_index >= len(raw_links):
    print("All videos already processed. Nothing left to do.")
    raise SystemExit(0)

completed_count = max(completed_count, sum(1 for item in dataset_by_index.values() if item.get("status") == "SUCCESS"))

if limit is None:
    end_index = len(raw_links)
else:
    end_index = min(start_index + limit, len(raw_links))
links_to_process = raw_links[start_index:end_index]

http_proxy = os.getenv("HTTP_PROXY") or os.getenv("http_proxy")
os.getenv("HTTPS_PROXY") or os.getenv("https_proxy")
https_proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy")
proxy_config = None
if http_proxy or https_proxy:
    proxy_config = GenericProxyConfig(http_url=http_proxy, https_url=https_proxy)
transcript_api = YouTubeTranscriptApi(proxy_config=proxy_config) if proxy_config else YouTubeTranscriptApi()

print(f"Resuming from item {start_index + 1} of {len(raw_links)}...")
print(f"Starting extraction for {len(links_to_process)} videos...\n")

for offset, item in enumerate(links_to_process):
    current_index = start_index + offset
    vid_id = extract_video_id(item)
    video_url = f"https://www.youtube.com/watch?v={vid_id}"

    print(f"[{current_index + 1}/{len(raw_links)}] Processing ID: {vid_id}...")

    try:
        metadata = get_video_metadata(vid_id)
        if metadata:
            title = metadata.get("snippet", {}).get("title", "")
            channel_title = metadata.get("snippet", {}).get("channelTitle", "")
        else:
            title = ""
            channel_title = ""

        full_text = extract_transcript_with_yt_dlp(vid_id)
        if not full_text:
            transcript_list = transcript_api.fetch(vid_id)
            if hasattr(transcript_list, "to_raw_data"):
                transcript_list = transcript_list.to_raw_data()
            if isinstance(transcript_list, list):
                full_text = normalize_text(" ".join([str(entry.get("text", "")) for entry in transcript_list if isinstance(entry, dict)]))
            else:
                full_text = ""

        full_text = normalize_text(full_text)

        record = {
            "status": "SUCCESS",
            "link_index": current_index,
            "video_id": vid_id,
            "url": video_url,
            "title": title,
            "channel_title": channel_title,
            "transcript": full_text
        }
        dataset_by_index[current_index] = record
        completed_count += 1
        save_progress_state(PROGRESS_FILE, completed_count, current_index + 1, len(raw_links))
        write_results(output_file, dataset_by_index, len(raw_links))
        write_training_data(TRAINING_DATA_FILE, dataset_by_index, len(raw_links))

    except TranscriptsDisabled:
        error_msg = "ERROR: Transcripts are disabled for this video."
        record = {
            "status": "FAILED",
            "link_index": current_index,
            "video_id": vid_id,
            "url": video_url,
            "error_type": "TranscriptsDisabled",
            "transcript": f"[{error_msg}]",
            "notes": f"Manual action required. Open link: {video_url}"
        }
        dataset_by_index[current_index] = record
        save_progress_state(PROGRESS_FILE, completed_count, current_index + 1, len(raw_links))
        write_results(output_file, dataset_by_index, len(raw_links))
        print(f"  └─ {error_msg}")
        continue

    except NoTranscriptFound:
        error_msg = "ERROR: No suitable transcript/captions found for this language."
        record = {
            "status": "FAILED",
            "link_index": current_index,
            "video_id": vid_id,
            "url": video_url,
            "error_type": "NoTranscriptFound",
            "transcript": f"[{error_msg}]",
            "notes": f"Manual action required. Open link: {video_url}"
        }
        dataset_by_index[current_index] = record
        save_progress_state(PROGRESS_FILE, completed_count, current_index, len(raw_links))
        write_results(output_file, dataset_by_index, len(raw_links))
        print(f"  └─ {error_msg}")
        break

    except VideoUnavailable:
        error_msg = "ERROR: Video is private, deleted, or unavailable."
        record = {
            "status": "FAILED",
            "link_index": current_index,
            "video_id": vid_id,
            "url": video_url,
            "error_type": "VideoUnavailable",
            "transcript": f"[{error_msg}]",
            "notes": f"Manual action required. Open link: {video_url}"
        }
        dataset_by_index[current_index] = record
        save_progress_state(PROGRESS_FILE, completed_count, current_index, len(raw_links))
        write_results(output_file, dataset_by_index, len(raw_links))
        print(f"  └─ {error_msg}")
        break

    except Exception as e:
        error_msg = f"ERROR: Unexpected issue - {str(e)}"
        record = {
            "status": "FAILED",
            "link_index": current_index,
            "video_id": vid_id,
            "url": video_url,
            "error_type": "OtherError",
            "transcript": f"[{error_msg}]",
            "notes": f"Manual action required. Open link: {video_url}"
        }
        dataset_by_index[current_index] = record
        save_progress_state(PROGRESS_FILE, completed_count, current_index, len(raw_links))
        write_results(output_file, dataset_by_index, len(raw_links))
        print(f"  └─ {error_msg}")
        break

    finally:
        if offset < len(links_to_process) - 1:
            time.sleep(REQUEST_DELAY_SECONDS)

write_results(output_file, dataset_by_index, len(raw_links))
write_training_data(TRAINING_DATA_FILE, dataset_by_index, len(raw_links))

success_count = sum(1 for item in dataset_by_index.values() if item.get("status") == "SUCCESS")
failed_count = sum(1 for item in dataset_by_index.values() if item.get("status") == "FAILED")

print("\n" + "=" * 40)
print(f"FINISHED! Results saved to '{output_file}'")
print(f"Successfully processed: {success_count}")
print(f"Failed / Missing captions: {failed_count}")
print("=" * 40)