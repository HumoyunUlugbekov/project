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


# Page parts that are not article text. Their words ("retrieved", "https",
# "oldid") appear on every page and would only add noise to the index.
BOILERPLATE_TAGS = ["script", "style", "nav", "footer", "noscript"]

# Removed before links are collected: not article text, and their links do
# not point to related articles. Almost every citation links to pages like
# "ISBN" or "Digital object identifier"; keeping those links would make them
# the highest-PageRank pages and waste crawl budget on them.
NON_CONTENT_CSS = ", ".join([
    ".reflist", ".references", ".mw-references-wrap",
    ".citation",            # cited books/papers, also in "Further reading"
    ".refbegin",            # hand-written bibliography lists
    "sup.reference",        # "[1]" citation markers
    ".authority-control",   # library catalogue identifiers
    ".mw-editsection",      # "[edit]" links
    ".navbar",              # "v t e" (view/talk/edit) links
    ".printfooter",         # "Retrieved from https://...oldid=..."
    ".catlinks",
    ".ambox",               # banners: "This article needs additional citations..."
    ".hatnote",             # "X redirects here. For other uses, see ..."
])

# Whole sections (by their heading) that only list sources. "External links"
# and "Further reading" are often plain lists without any CSS class.
REFERENCE_SECTIONS = {
    "references", "notes", "footnotes", "citations", "sources",
    "bibliography", "works cited", "further reading", "external links",
}

# Removed after links are collected: their links show which pages are
# related (useful for crawling and PageRank) but their text is not content.
NAVIGATION_CSS = ", ".join([
    ".navbox", ".vertical-navbox", ".sidebar", ".sistersitebox",
    ".noprint", ".mw-empty-elt",
])
HIDDEN_STYLE_RE = re.compile(r"display\s*:\s*none")

# Tags that format text inside a line. <sup>/<sub> are left out on purpose:
# joining them would turn 10<sup>9</sup> into "109". MathML tags are left out
# too, so formulas keep spaces between their symbols.
INLINE_TAGS = ["a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn",
               "em", "i", "kbd", "mark", "q", "s", "samp", "small", "span",
               "strong", "time", "u", "var"]
SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?%)\]])")


def remove_reference_sections(content):
    """Delete sections such as "External links" (Wikipedia wraps every
    section in a <section> tag that starts with its <h2> heading)."""
    for heading in content.find_all("h2"):
        if heading.decomposed:  # already removed with an earlier section
            continue
        if heading.get_text(" ", strip=True).lower() in REFERENCE_SECTIONS:
            section = heading.find_parent("section")
            if section is not None:
                section.decompose()


def parse_page(url, html):
    """Extract the canonical URL, title, text and links from an HTML page.

    Wikipedia serves redirect pages (e.g. /wiki/Mergesort) under their own
    URL, but each page names its real address in <link rel="canonical">.
    Using it lets the crawler notice it already saved the same article.
    """
    soup = BeautifulSoup(html, "html.parser")

    canonical = soup.find("link", rel="canonical", href=True)
    if canonical:
        canonical_url = normalize_url(url, canonical["href"])
        if urlparse(canonical_url).netloc == urlparse(url).netloc:
            url = canonical_url

    title = soup.title.get_text(strip=True) if soup.title else url
    title = title.removesuffix(" - Wikipedia")

    # Wikipedia keeps the article body in #mw-content-text; elsewhere use <body>.
    content = soup.find(id="mw-content-text") or soup.body or soup

    for tag in content.find_all(BOILERPLATE_TAGS):
        tag.decompose()
    for tag in content.select(NON_CONTENT_CSS):
        tag.decompose()
    # Hidden elements, e.g. machine-readable copies of dates ("1912-06-23")
    # and tracking labels ("Pages displaying short descriptions ...").
    for tag in content.find_all(style=HIDDEN_STYLE_RE):
        tag.decompose()
    remove_reference_sections(content)

    links = [normalize_url(url, a["href"]) for a in content.find_all("a", href=True)]

    for tag in content.select(NAVIGATION_CSS):
        tag.decompose()

    # get_text(" ") puts a space between *all* text pieces, also inside a word:
    # <i>The Economist</i>'s -> "The Economist ' s". Inline tags don't break
    # words on screen, so unwrap them and merge their text with the text
    # around it; only block elements (paragraphs, list items, cells...) are
    # then separated by spaces.
    for tag in content.find_all(INLINE_TAGS):
        tag.unwrap()
    content.smooth()
    text = " ".join(content.get_text(separator=" ").split())
    text = SPACE_BEFORE_PUNCT_RE.sub(r"\1", text)  # "word ," -> "word,"
    return {"url": url, "title": title, "text": text, "links": links}


def crawl(start_url, max_pages=100, delay=0.5, output_path=DEFAULT_OUTPUT):
    """BFS crawl from start_url. Returns the number of pages saved."""
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    robots = RobotsCache(session)
    start_netloc = urlparse(start_url).netloc

    queue = deque([start_url])
    seen = {start_url}  # URLs ever added to the queue -> never visited twice
    saved_urls = set()  # canonical URLs of saved pages -> no duplicate pages
    saved = 0

    with open(output_path, "w", encoding="utf-8") as out:
        while queue and saved < max_pages:
            requested = queue.popleft()

            if not robots.can_fetch(requested):
                print(f"  skip (robots.txt) {requested}")
                continue

            try:
                resp = session.get(requested, timeout=10)
            except requests.RequestException as exc:
                print(f"  error {requested}: {exc}")
                continue
            finally:
                time.sleep(delay)  # be polite, even after errors

            content_type = resp.headers.get("Content-Type", "")
            if resp.status_code != 200 or "text/html" not in content_type:
                continue

            final_url = urldefrag(resp.url)[0]  # after HTTP redirects
            page = parse_page(final_url, resp.text)
            url = page["url"]                   # after <link rel="canonical">
            seen.update((final_url, url))
            if url in saved_urls:
                print(f"  skip (duplicate of {url}) {requested}")
                continue
            saved_urls.add(url)

            # Keep only links we are allowed to follow; dedupe, keep order.
            good_links = list(dict.fromkeys(
                link for link in page["links"] if is_allowed_link(link, start_netloc)
            ))

            record = {
                "id": saved,
                "url": url,
                # Other URLs that showed this page, so links to them still
                # count for PageRank.
                "aliases": sorted({requested, final_url} - {url}),
                "title": page["title"],
                "text": page["text"],
                "links": good_links,
            }
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            saved += 1
            print(f"[{saved}/{max_pages}] {page['title']}")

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
