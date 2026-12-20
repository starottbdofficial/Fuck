import json
import os
import re
from datetime import datetime, timezone
import requests

# Default logo URL (used when an item has no tvg-logo)
DEFAULT_LOGO = os.getenv("DEFAULT_LOGO", "https://github.com/starottbdofficial/Adult-/blob/main/Format.jpg?raw=true").strip()

# Add your authorized .txt or .m3u source URLs here.
# GitHub "blob" URLs are automatically converted to raw URLs.
SOURCES = [
    {"url": "https://raw.githubusercontent.com/meerl/jackson0829/cf5dcbd57770c825ca2c7406f3e67bb1539c7770/AV3.txt", "group": "Adult"},
]

OUTPUT_M3U = "playlist.m3u"
OUTPUT_JSON = "movies.json"
REQUEST_TIMEOUT = 20
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; AutoPlaylistBuilder/1.0)"}


def to_raw_github_url(url):
    url = url.strip().split("#", 1)[0]
    match = re.match(r"^https?://github\.com/([^/]+)/([^/]+)/blob/(.+)$", url, re.IGNORECASE)
    if match:
        owner, repo, rest = match.groups()
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{rest}"
    return url


def is_valid_url(url):
    return isinstance(url, str) and url.strip().lower().startswith(("http://", "https://"))


def fetch_text(url):
    raw_url = to_raw_github_url(url)
    if not is_valid_url(raw_url):
        print(f"Skipping invalid URL: {url!r}")
        return None
    try:
        response = requests.get(raw_url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        response.encoding = response.encoding or "utf-8"
        return response.text
    except requests.RequestException as exc:
        print(f"Error fetching {raw_url}: {exc}")
        return None


def _split_extinf_name(extinf_line):
    in_quote = None
    for idx, ch in enumerate(extinf_line):
        if ch in ('"', "'"):
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
        elif ch == "," and in_quote is None:
            return extinf_line[:idx], extinf_line[idx + 1 :].strip()
    return extinf_line, "Unknown"


def _extract_attr(header_part, attr_name):
    pattern = rf'{re.escape(attr_name)}\s*=\s*(?:"([^"]*)"|\'([^\']*)\')'
    match = re.search(pattern, header_part, re.IGNORECASE)
    if not match:
        return ""
    return (match.group(1) if match.group(1) is not None else match.group(2)).strip()


def parse_m3u(text, default_group="OTHERS"):
    items = []
    current = None
    extra_lines = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        upper = line.upper()
        if upper.startswith("#EXTINF:") or upper.startswith("EXTINF:"):
            header, name = _split_extinf_name(line)
            logo = _extract_attr(header, "tvg-logo") or DEFAULT_LOGO
            group = _extract_attr(header, "group-title") or default_group
            tvg_name = _extract_attr(header, "tvg-name")
            current = {
                "name": (name or tvg_name or "Unknown").strip(),
                "logo": logo,
                "group": group,
            }
            extra_lines = []
        elif line.startswith("#"):
            if current is not None and (
                upper.startswith("#EXTVLCOPT:")
                or upper.startswith("#KODIPROP:")
                or upper.startswith("#EXTHTTP:")
            ):
                extra_lines.append(line)
        else:
            if current is not None and is_valid_url(line):
                current["url"] = line
                current["extra_lines"] = extra_lines
                items.append(current)
                current = None
                extra_lines = []

    return items


def parse_txt(text, default_group="OTHERS"):
    items = []
    current_group = default_group

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "," not in line:
            continue

        left, right = line.split(",", 1)
        left, right = left.strip(), right.strip()

        if right.lower() == "#genre#":
            if left:
                current_group = left
            continue

        for candidate_url in right.split("#"):
            url = candidate_url.strip()
            if is_valid_url(url):
                items.append({
                    "name": left or "Unknown",
                    "logo": DEFAULT_LOGO,
                    "group": current_group,
                    "url": url,
                    "extra_lines": [],
                })
                break

    return items


def parse_playlist(text, default_group="OTHERS"):
    if not text:
        return []
    if "#EXTINF:" in text.upper() or text.lstrip().upper().startswith("#EXTM3U"):
        return parse_m3u(text, default_group=default_group)
    return parse_txt(text, default_group=default_group)


def write_m3u(items, output_path, updated_at):
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        f.write(f"# Playlist update: {updated_at}\n")
        f.write(f"# Total items: {len(items)}\n\n")
        for item in items:
            logo = item.get("logo") or DEFAULT_LOGO
            group = item.get("group") or "OTHERS"
            name = item.get("name") or "Unknown"
            f.write(f'#EXTINF:-1 tvg-logo="{logo}" group-title="{group}",{name}\n')
            for opt in item.get("extra_lines", []):
                f.write(f"{opt}\n")
            f.write(f'{item["url"]}\n\n')


def write_json(items, output_path):
    payload = [
        {
            "name": item["name"],
            "logo": item.get("logo") or DEFAULT_LOGO,
            "group": item.get("group") or "OTHERS",
            "url": item["url"],
        }
        for item in items
    ]
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def main():
    if not SOURCES:
        print("No sources configured in SOURCES. Add your .txt or .m3u URLs in main.py and re-run.")
        return

    all_items = []
    for src in SOURCES:
        url = src["url"] if isinstance(src, dict) else src
        group = src.get("group", "OTHERS") if isinstance(src, dict) else "OTHERS"
        print(f"Fetching: {url}")
        text = fetch_text(url)
        if not text:
            continue
        parsed = parse_playlist(text, default_group=group)
        print(f"  Parsed {len(parsed)} items.")
        all_items.extend(parsed)

    unique_items, seen_urls = [], set()
    for item in all_items:
        url = item["url"].strip()
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        unique_items.append(item)

    if not unique_items:
        print("ERROR: No valid entries fetched. Existing outputs were NOT overwritten.")
        return

    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    write_m3u(unique_items, OUTPUT_M3U, updated_at)
    write_json(unique_items, OUTPUT_JSON)
    print(f"Updated {OUTPUT_M3U} and {OUTPUT_JSON} with {len(unique_items)} unique items at {updated_at}")


if __name__ == "__main__":
    main()
