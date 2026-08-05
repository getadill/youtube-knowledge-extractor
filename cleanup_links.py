import os
from typing import List


def load_clean_links(file_path: str) -> List[str]:
    """Read a text file of links, remove whitespace, and ignore empty lines."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Link file not found: {file_path}")

    with open(file_path, "r", encoding="utf-8") as handle:
        raw_lines = handle.readlines()

    cleaned_links: List[str] = []
    for raw_line in raw_lines:
        candidate = raw_line.strip()
        if not candidate:
            continue
        if candidate.startswith(("http://", "https://")):
            cleaned_links.append(candidate)
    return cleaned_links
