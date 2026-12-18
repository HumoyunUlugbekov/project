"""Shared test fixtures: a tiny website served locally, crawled and indexed
once per test run, and the Flask app pointed at that index."""

import functools
import http.server
import threading

import pytest

import crawler
from indexer import build_index, load_pages
from search import SearchEngine

SITE = {
    "robots.txt": "User-agent: *\nDisallow: /private/\n",
    "index.html": """<html><head><title>Home</title></head><body>
        <a href="sort-alias.html">Sorting (redirect)</a>
        <a href="sorting.html">Sorting</a> <a href="graphs.html#top">Graphs</a>
        <a href="private/secret.html">Secret</a>
        <a href="https://example.com/outside">Outside</a>
        <p>Welcome to the algorithms site.</p></body></html>""",
    "sorting.html": """<html><head><title>Sorting algorithms</title></head><body>
        <p>A sorting algorithm puts elements in order. Merge sort and quick
        sort are popular sorting methods. Sorting is everywhere.</p>
        <a href="index.html">Home</a> <a href="graphs.html">Graphs</a>
        <script>var sorting = "should not be indexed";</script></body></html>""",
    "sort-alias.html": """<html><head><title>Sorting algorithms</title>
        <link rel="canonical" href="sorting.html"></head><body>
        <p>A sorting algorithm puts elements in order. Merge sort and quick
        sort are popular sorting methods. Sorting is everywhere.</p>
        <a href="index.html">Home</a> <a href="graphs.html">Graphs</a></body></html>""",
    "graphs.html": """<html><head><title>Graph algorithms</title></head><body>
        <p>Breadth first search explores a graph level by level. Dijkstra
        finds shortest paths. Graph search can also be used for sorting
        a topological order.</p>
        <a href="index.html">Home</a> <a href="sorting.html">Sorting</a>
        <a href="trees.html">Trees</a></body></html>""",
    "trees.html": """<html><head><title>Trees</title></head><body>
        <p>A binary search tree keeps keys sorted.</p>
        <a href="graphs.html">Graphs</a></body></html>""",
    "private/secret.html": """<html><head><title>Secret</title></head><body>
        <p>sorting secret</p></body></html>""",
}


@pytest.fixture(scope="session")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("site")
    for name, body in SITE.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(QuietHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.fixture(scope="session")
def pages(site, tmp_path_factory):
    out = tmp_path_factory.mktemp("data") / "pages.jsonl"
    crawler.crawl(site + "index.html", max_pages=50, delay=0, output_path=str(out))
    return load_pages(out)


@pytest.fixture(scope="session")
def index_path(pages, tmp_path_factory):
    import pickle
    path = tmp_path_factory.mktemp("idx") / "index.pkl"
    with open(path, "wb") as f:
        pickle.dump(build_index(pages), f)
    return str(path)


@pytest.fixture(scope="session")
def engine(index_path):
    return SearchEngine(index_path)


@pytest.fixture
def webapp(index_path, tmp_path, monkeypatch):
    """The Flask app with a fresh copy of the test index and no notes."""
    import app as webapp
    monkeypatch.setattr(webapp, "INDEX_PATH", index_path)
    monkeypatch.setattr(webapp, "NOTES_PATH", str(tmp_path / "notes.json"))
    monkeypatch.setattr(webapp, "_engine", None)
    monkeypatch.setattr(webapp, "_notes", None)
    return webapp
