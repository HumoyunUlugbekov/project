"""End-to-end tests against a tiny website served locally.

Run with:  python -m pytest
"""

import functools
import http.server
import json
import threading

import pytest

import crawler
from indexer import build_index, load_pages, tokenize
from pagerank import build_graph, pagerank
from search import (PAGERANK_WEIGHT, TITLE_WEIGHT, SearchEngine, make_snippet,
                    words_pattern)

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


@pytest.fixture(scope="module")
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


@pytest.fixture(scope="module")
def pages(site, tmp_path_factory):
    out = tmp_path_factory.mktemp("data") / "pages.jsonl"
    crawler.crawl(site + "index.html", max_pages=50, delay=0, output_path=str(out))
    return load_pages(out)


@pytest.fixture(scope="module")
def engine(pages, tmp_path_factory):
    import pickle
    path = tmp_path_factory.mktemp("idx") / "index.pkl"
    with open(path, "wb") as f:
        pickle.dump(build_index(pages), f)
    return SearchEngine(str(path))


# ---- crawler -------------------------------------------------------------

def test_crawler_visits_each_page_once(pages):
    urls = [p["url"] for p in pages]
    assert len(urls) == len(set(urls))
    assert {u.rsplit("/", 1)[1] for u in urls} == {
        "index.html", "sorting.html", "graphs.html", "trees.html"}


def test_crawler_respects_robots_and_stays_on_site(pages):
    for page in pages:
        assert "private" not in page["url"]
        for link in page["links"]:
            assert "example.com" not in link
            assert "#" not in link


def test_crawler_respects_max_pages(site, tmp_path):
    out = tmp_path / "pages.jsonl"
    assert crawler.crawl(site + "index.html", max_pages=2, delay=0,
                         output_path=str(out)) == 2
    assert len(out.read_text().splitlines()) == 2


def test_crawler_skips_scripts(pages):
    sorting = next(p for p in pages if p["title"] == "Sorting algorithms")
    assert "should not be indexed" not in sorting["text"]


def test_parse_page_strips_wikipedia_boilerplate():
    html = """<html><head><title>Quicksort - Wikipedia</title></head><body>
        <div id="mw-content-text">
          <div class="hatnote">"Qsort" redirects here. For other uses, see <a href="/wiki/Qsort_(disambiguation)">Qsort</a>.</div>
          <table class="ambox"><tr><td>This article needs additional citations.
            <a href="/wiki/Help:Referencing">Learn how</a></td></tr></table>
          <p>Quicksort is fast<sup class="reference">[1]</sup> .
            It is Hoare<span typeof="mw:Entity">'</span>s idea, in <i>The Economist</i>'s
            list<span style="display:none">tracking label</span> of <a href="/wiki/Algorithm">algorithm</a>s
            since 10<sup>9</sup> uses.</p>
          <span class="mw-editsection">[edit]</span>
          <div class="navbox"><a href="/wiki/Heapsort">Heapsort</a></div>
          <table class="sidebar"><tr><td>Treap
            <div class="navbar"><a href="/wiki/Template:X">v</a></div></td></tr></table>
          <ol class="references"><li>Retrieved 2020 from https://x.org
            <a href="/wiki/ISBN_(identifier)">ISBN</a></li></ol>
          <section><h2>See also</h2><ul><li><a href="/wiki/Merge_sort">Merge sort</a></li></ul></section>
          <section><h2>Further reading</h2>
            <ul><li>Cormen. Introduction to Algorithms. <a href="/wiki/ISBN_(identifier)">ISBN</a>
            </li></ul></section>
          <section><h2>External links</h2>
            <ul><li>Demo at the <a href="/wiki/Wayback_Machine">Wayback Machine</a></li></ul></section>
          <cite class="citation book">Knuth. <a href="/wiki/Doi_(identifier)">doi</a></cite>
          <div class="refbegin"><ul><li>Bell (1971). <a href="/wiki/ISBN_(identifier)">ISBN</a>
            0-07-004357-4. Archived at the <a href="/wiki/Wayback_Machine">Wayback Machine</a>
          </li></ul></div>
          <div class="printfooter">Retrieved from https://en.wikipedia.org/w/index.php?oldid=1</div>
        </div></body></html>"""
    page = crawler.parse_page("https://en.wikipedia.org/wiki/Quicksort", html)
    assert page["title"] == "Quicksort"
    assert page["text"] == ("Quicksort is fast. It is Hoare's idea, in The Economist's "
                            "list of algorithms since 10 9 uses. See also Merge sort")
    assert not any("disambiguation" in link for link in page["links"])  # hatnote
    assert "https://en.wikipedia.org/wiki/Heapsort" in page["links"]  # navbox kept
    assert "https://en.wikipedia.org/wiki/Merge_sort" in page["links"]  # "See also" kept
    assert not any("identifier" in link or "Wayback" in link     # citations not
                   for link in page["links"])


def test_crawler_saves_redirect_pages_once(pages):
    titles = [p["title"] for p in pages]
    assert titles.count("Sorting algorithms") == 1
    sorting = next(p for p in pages if p["title"] == "Sorting algorithms")
    assert sorting["url"].endswith("/sorting.html")
    assert [a.rsplit("/", 1)[1] for a in sorting["aliases"]] == ["sort-alias.html"]

    # A link to the redirect URL still counts as a link to the real page.
    home = next(p for p in pages if p["title"] == "Home")
    assert sorting["id"] in build_graph(pages)[home["id"]]


def test_wikipedia_link_filter():
    netloc = "en.wikipedia.org"
    ok = crawler.is_allowed_link
    assert ok("https://en.wikipedia.org/wiki/Quicksort", netloc)
    assert not ok("https://en.wikipedia.org/wiki/File:Sort.gif", netloc)
    assert not ok("https://en.wikipedia.org/wiki/Special:Random", netloc)
    assert not ok("https://en.wikipedia.org/w/index.php?title=X", netloc)
    assert not ok("https://de.wikipedia.org/wiki/Algorithmus", netloc)


# ---- indexer -------------------------------------------------------------

def test_tokenize_removes_stopwords_and_stems():
    assert tokenize("The Sorting is AND fast, a b c42") == ["sort", "fast", "c42"]


def test_index_counts(pages):
    data = build_index(pages)
    sorting_id = next(p["id"] for p in pages if p["title"] == "Sorting algorithms")
    postings = dict(data["index"]["sort"])
    assert postings[sorting_id] >= 4          # title + body occurrences
    assert "the" not in data["index"]
    assert set(data["doc_lengths"]) == {p["id"] for p in pages}


# ---- pagerank ------------------------------------------------------------

def test_pagerank_sums_to_one_and_favors_linked_pages():
    graph = {0: [1], 1: [2], 2: [1], 3: [1]}   # everyone links to 1
    ranks = pagerank(graph)
    assert abs(sum(ranks.values()) - 1) < 1e-9
    assert max(ranks, key=ranks.get) == 1


def test_pagerank_handles_dangling_pages():
    ranks = pagerank({0: [1], 1: []})
    assert abs(sum(ranks.values()) - 1) < 1e-9


def test_build_graph_ignores_uncrawled_links(pages):
    graph = build_graph(pages)
    ids = set(graph)
    assert all(set(targets) <= ids for targets in graph.values())


# ---- search --------------------------------------------------------------

def test_search_ranks_most_relevant_first(engine):
    total, results = engine.search("sorting")
    assert total >= 2
    assert results[0]["title"] == "Sorting algorithms"


def test_title_match_bonus(engine):
    terms = tokenize("graph")
    bm25 = engine.bm25_scores(terms)
    final = engine.scores(terms)
    graphs = next(d for d, doc in engine.docs.items() if doc["title"] == "Graph algorithms")
    boost = 1 + PAGERANK_WEIGHT * engine.pagerank[graphs]
    assert final[graphs] == pytest.approx(
        (bm25[graphs] + TITLE_WEIGHT * engine.idf("graph")) * boost)


def test_search_unknown_and_empty_queries(engine):
    assert engine.search("xyzzy") == (0, [])
    assert engine.search("") == (0, [])
    assert engine.search("the and is") == (0, [])


def test_search_top_k(engine):
    _, results = engine.search("graph sorting search", k=2)
    assert len(results) == 2
    assert results[0]["score"] >= results[1]["score"]


def test_search_finds_other_word_forms(engine):
    # "sorted" only appears in Trees ("keeps keys sorted"), but stemming
    # makes it match "sorting" and "sort" on the other pages too.
    total, results = engine.search("sorted")
    assert total >= 3
    assert results[0]["title"] == "Sorting algorithms"
    assert "<b>sorting</b>" in results[0]["snippet"].lower()


def test_snippet_bolds_and_escapes():
    pattern = words_pattern({"sort", "sorting"})
    snippet = make_snippet("<i>x</i> Quick Sort is fast, sorting too", pattern)
    assert "<b>Sort</b>" in snippet and "<b>sorting</b>" in snippet
    assert "<i>" not in snippet

    # Bolding must not break HTML entities created by escaping.
    snippet = make_snippet("AT&T amp", words_pattern({"amp"}))
    assert snippet == "AT&amp;T <b>amp</b>"


def test_index_records_word_forms(pages):
    data = build_index(pages)
    assert {"sorting", "sort", "sorted"} <= data["word_forms"]["sort"]


# ---- web app -------------------------------------------------------------

def test_flask_app(engine, monkeypatch):
    import app as webapp
    monkeypatch.setattr(webapp, "_engine", engine)
    client = webapp.app.test_client()

    home = client.get("/")
    assert home.status_code == 200 and b"pages indexed" in home.data

    resp = client.get("/?q=sorting")
    body = resp.get_data(as_text=True)
    assert "Sorting algorithms" in body
    assert "<b>sorting</b>" in body.lower()
    assert " ms" in body

    resp = client.get("/?q=<script>alert(1)</script>")
    assert "<script>alert(1)</script>" not in resp.get_data(as_text=True)
