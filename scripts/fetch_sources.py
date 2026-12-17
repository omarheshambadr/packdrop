#!/usr/bin/env python3
"""Smart source fetcher for the Max Compress GitHub Action.

Each non-empty line in --sources-file may be:
  * a direct file URL
  * a directory-listing (autoindex) URL -> every linked file is downloaded
  * a GitHub /tree/ or /blob/ URL      -> the whole repo tarball is downloaded
  * @URL                               -> the URL is treated as a list of URLs
  * # ...                              -> comment, ignored
"""
from __future__ import annotations

import argparse
import html.parser
import os
import re
import shutil
import sys
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (compatible; max-compress-action/1.0)"
TMP = ""


def log(msg: str) -> None:
    print(f"[fetch] {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"[fetch] WARNING: {msg}", file=sys.stderr, flush=True)


def clean_name(raw: str, default: str = "download") -> str:
    raw = urllib.parse.unquote(raw.split("?", 1)[0].split("#", 1)[0])
    name = os.path.basename(raw.rstrip("/"))
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return (name or default)[:180]


def unique_path(directory: str, name: str) -> str:
    base = os.path.join(directory, name)
    if not os.path.exists(base):
        return base
    stem, ext = os.path.splitext(name)
    i = 2
    while True:
        cand = os.path.join(directory, f"{stem}_{i}{ext}")
        if not os.path.exists(cand):
            return cand
        i += 1


class Links(html.parser.HTMLParser):
    def __init__(self, base: str):
        super().__init__()
        self.base = base
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() not in ("a", "area"):
            return
        href = dict(attrs).get("href")
        if href:
            self.links.append(urllib.parse.urljoin(self.base, href))


def headers_for(url: str, token: str) -> dict:
    headers = {"User-Agent": UA, "Accept": "*/*"}
    if token and "github.com" in urllib.parse.urlparse(url).netloc:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def download_to_tmp(url: str, token: str):
    req = urllib.request.Request(url, headers=headers_for(url, token))
    with urllib.request.urlopen(req, timeout=300) as resp, open(TMP, "wb") as fh:
        shutil.copyfileobj(resp, fh)
        return (
            resp.geturl(),
            resp.headers.get_content_type(),
            resp.headers.get("Content-Disposition", ""),
        )


def looks_like_html(ctype: str, path: str) -> bool:
    if "html" in ctype:
        return True
    with open(path, "rb") as fh:
        head = fh.read(2048).lower().lstrip()
    return (
        head.startswith(b"<!doctype html")
        or head.startswith(b"<html")
        or b"<a href" in head[:1024]
    )


def filename_from(url: str, cd: str, default: str) -> str:
    match = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd, re.I)
    if match:
        return clean_name(match.group(1), default)
    return clean_name(urllib.parse.urlparse(url).path, default)


def save_file(
    url: str,
    dest_dir: str,
    seen: set,
    token: str,
    depth: int,
    max_depth: int,
) -> None:
    url = url.strip()
    if not url or url in seen:
        return
    seen.add(url)

    # GitHub repository / folder link -> fetch full repo tarball via codeload.
    gh = re.match(
        r"^https?://github\.com/([^/]+)/([^/]+)/(?:tree|blob)/([^/]+)(/.*)?$", url
    )
    if gh:
        owner, repo, ref = gh.group(1), gh.group(2), gh.group(3)
        tar_url = (
            f"https://codeload.github.com/{owner}/{repo}/tar.gz/"
            f"{urllib.parse.quote(ref, safe='/')}"
        )
        name = f"repo_{clean_name(owner)}_{clean_name(repo)}_{clean_name(ref)}.tar.gz"
        path = unique_path(dest_dir, name)
        log(f"GitHub repo -> {tar_url}")
        try:
            _, _, _ = download_to_tmp(tar_url, token)
            shutil.move(TMP, path)
            log(f"saved {os.path.basename(path)} ({os.path.getsize(path)} bytes)")
        except Exception as exc:
            warn(f"failed {tar_url}: {exc}")
        return

    try:
        final, ctype, cd = download_to_tmp(url, token)
    except Exception as exc:
        warn(f"failed {url}: {exc}")
        return

    if looks_like_html(ctype, TMP):
        parse_listing(final or url, dest_dir, seen, token, depth, max_depth)
        return

    name = filename_from(final or url, cd, "download")
    path = unique_path(dest_dir, name)
    shutil.move(TMP, path)
    log(f"saved {os.path.basename(path)} ({os.path.getsize(path)} bytes)")


def parse_listing(
    url: str,
    dest_dir: str,
    seen: set,
    token: str,
    depth: int,
    max_depth: int,
) -> None:
    log(f"directory listing detected: {url}")
    parser = Links(url)
    with open(TMP, "r", encoding="utf-8", errors="ignore") as fh:
        parser.feed(fh.read())

    parsed = urllib.parse.urlparse(url)
    prefix = url[: url.rfind("/") + 1]
    host = parsed.netloc
    label = clean_name(parsed.path.rstrip("/").split("/")[-1], "listing")
    child_dir = os.path.join(dest_dir, label)
    os.makedirs(child_dir, exist_ok=True)

    count = 0
    for link in parser.links:
        if not link.startswith(("http://", "https://")):
            continue
        p = urllib.parse.urlparse(link)
        if p.netloc != host or not link.startswith(prefix):
            continue
        if re.search(r"[?&](sort|order|C=N|D=M|S=A|O=[AD])", link, re.I):
            continue
        last = p.path.rstrip("/").split("/")[-1]
        if last in (".", ".."):
            continue
        if link.rstrip("/") == url.rstrip("/"):
            continue
        if link.endswith("/"):
            if depth < max_depth:
                save_file(link, child_dir, seen, token, depth + 1, max_depth)
            continue
        save_file(link, child_dir, seen, token, depth, max_depth)
        count += 1
    log(f"listing yielded {count} file(s) (depth {depth}/{max_depth})")


def main() -> None:
    global TMP
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources-file", required=True)
    ap.add_argument("--payload", required=True)
    ap.add_argument("--token", default="")
    ap.add_argument("--max-depth", type=int, default=1)
    args = ap.parse_args()

    os.makedirs(args.payload, exist_ok=True)
    TMP = os.path.join(args.payload, ".download.tmp")
    seen: set = set()

    with open(args.sources_file, "r", encoding="utf-8", errors="ignore") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("@"):
                list_url = line[1:].strip()
                log(f"URL-list source: {list_url}")
                try:
                    _, _, _ = download_to_tmp(list_url, args.token)
                    with open(TMP, "r", encoding="utf-8", errors="ignore") as lf:
                        for sub in lf:
                            sub = sub.strip()
                            if sub.startswith(("http://", "https://")):
                                save_file(
                                    sub, args.payload, seen, args.token, 0, args.max_depth
                                )
                except Exception as exc:
                    warn(f"failed URL list {list_url}: {exc}")
                continue
            save_file(line, args.payload, seen, args.token, 0, args.max_depth)

    if os.path.exists(TMP):
        os.remove(TMP)

    entries = [f for f in os.listdir(args.payload) if not f.startswith(".")]
    if not entries:
        print("ERROR: no files were downloaded", file=sys.stderr)
        sys.exit(1)
    log(f"done: {len(entries)} top-level payload entry/entries")


if __name__ == "__main__":
    main()
