"""Step 1: a polite breadth-first web crawler.

Downloads pages starting from a seed URL, extracts title, text and links,
and writes one JSON object per line to data/pages.jsonl.

Usage:
    python crawler.py https://en.wikipedia.org/wiki/Algorithm --max-pages 100
"""

import argparse
import json
import os
import re
import time
from collections import deque
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

USER_AGENT = "MiniSearchEngineBot/1.0 (educational project)"
DEFAULT_OUTPUT = os.path.join("data", "pages.jsonl")


def normalize_url(base, href):
    """Turn a (possibly relative) link into an absolute URL without #fragment."""
    url, _fragment = urldefrag(urljoin(base, href))
    return url


def is_allowed_link(url, start_netloc):
    """Only follow http(s) links on the same site as the seed URL.

    For Wikipedia, only follow real articles (/wiki/Title), skipping special
    namespaces like /wiki/File:..., /wiki/Talk:... and /wiki/Special:...
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    if parsed.netloc != start_netloc:
        return False
    if parsed.netloc.endswith("wikipedia.org"):
        if not parsed.path.startswith("/wiki/"):
            return False
        title = parsed.path[len("/wiki/"):]
        if ":" in title or parsed.query or title == "Main_Page":
            return False
    return True


class RobotsCache:
    """Downloads and caches robots.txt once per site."""

    def __init__(self, session):
        self.session = session
        self.parsers = {}

    def can_fetch(self, url):
        parsed = urlparse(url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        if root not in self.parsers:
            parser = RobotFileParser()
            try:
                resp = self.session.get(root + "/robots.txt", timeout=10)
                if resp.status_code == 200:
                    parser.parse(resp.text.splitlines())
                else:
                    parser.parse([])  # no robots.txt -> everything allowed
            except requests.RequestException:
                parser.parse([])
            self.parsers[root] = parser
        return self.parsers[root].can_fetch(USER_AGENT, url)


# Page parts that are not article text: they would fill the index with words
# like "retrieved", "https" and "oldid" that appear on every page.
BOILERPLATE_TAGS = ["script", "style", "nav", "footer", "noscript"]
BOILERPLATE_CSS = ", ".join([
    ".mw-editsection",      # "[edit]" links
    "sup.reference",        # "[1]" citation markers
    ".reflist", ".references", ".mw-references-wrap",
    ".navbox", ".vertical-navbox", ".sidebar", ".sistersitebox",
    ".navbar",              # "v t e" (view/talk/edit) links
    ".printfooter",         # "Retrieved from https://...oldid=..."
    ".catlinks", ".noprint", ".mw-empty-elt",
])
SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?%)\]])")


def parse_page(url, html):
    """Extract (title, text, links) from an HTML page."""
    soup = BeautifulSoup(html, "html.parser")

    title = soup.title.get_text(strip=True) if soup.title else url
    title = title.removesuffix(" - Wikipedia")

    # Wikipedia keeps the article body in #mw-content-text; elsewhere use <body>.
    content = soup.find(id="mw-content-text") or soup.body or soup

    # Collect links before removing boilerplate: navigation boxes still tell
    # the crawler (and PageRank) which pages are related.
    links = [normalize_url(url, a["href"]) for a in content.find_all("a", href=True)]

    for tag in content.find_all(BOILERPLATE_TAGS):
        tag.decompose()
    for tag in content.select(BOILERPLATE_CSS):
        tag.decompose()
    text = " ".join(content.get_text(separator=" ").split())
    text = SPACE_BEFORE_PUNCT_RE.sub(r"\1", text)  # "word ," -> "word,"
    return title, text, links


def crawl(start_url, max_pages=100, delay=0.5, output_path=DEFAULT_OUTPUT):
    """BFS crawl from start_url. Returns the number of pages saved."""
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    robots = RobotsCache(session)
    start_netloc = urlparse(start_url).netloc

    queue = deque([start_url])
    seen = {start_url}  # URLs ever added to the queue -> never visited twice
    saved = 0

    with open(output_path, "w", encoding="utf-8") as out:
        while queue and saved < max_pages:
            url = queue.popleft()

            if not robots.can_fetch(url):
                print(f"  skip (robots.txt) {url}")
                continue

            try:
                resp = session.get(url, timeout=10)
            except requests.RequestException as exc:
                print(f"  error {url}: {exc}")
                continue
            finally:
                time.sleep(delay)  # be polite, even after errors

            content_type = resp.headers.get("Content-Type", "")
            if resp.status_code != 200 or "text/html" not in content_type:
                continue

            final_url = urldefrag(resp.url)[0]  # after redirects
            seen.add(final_url)
            title, text, links = parse_page(final_url, resp.text)

            # Keep only links we are allowed to follow; dedupe, keep order.
            good_links = list(dict.fromkeys(
                link for link in links if is_allowed_link(link, start_netloc)
            ))

            page = {
                "id": saved,
                "url": final_url,
                "title": title,
                "text": text,
                "links": good_links,
            }
            out.write(json.dumps(page, ensure_ascii=False) + "\n")
            saved += 1
            print(f"[{saved}/{max_pages}] {title}")

            for link in good_links:
                if link not in seen:
                    seen.add(link)
                    queue.append(link)

    return saved


def main():
    parser = argparse.ArgumentParser(description="Polite BFS web crawler")
    parser.add_argument("start_url", nargs="?",
                        default="https://en.wikipedia.org/wiki/Algorithm")
    parser.add_argument("--max-pages", type=int, default=100)
    parser.add_argument("--delay", type=float, default=0.5,
                        help="seconds to wait between requests")
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    start = time.time()
    count = crawl(args.start_url, args.max_pages, args.delay, args.output)
    print(f"Saved {count} pages to {args.output} in {time.time() - start:.1f}s")


if __name__ == "__main__":
    main()
