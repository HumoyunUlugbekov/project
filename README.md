# Mini Search Engine

A search engine built from scratch in Python. It has a polite BFS web
crawler, an inverted index, **BM25** ranking boosted by **PageRank**, and a
small Flask web UI.

<!-- Add a screenshot after your first run: save it as docs/screenshot.png -->
<!-- ![Screenshot](docs/screenshot.png) -->

## How it works

```
crawler.py ──> data/pages.jsonl ──> indexer.py ──> data/index.pkl ──> search.py / app.py
 (BFS crawl)    (one JSON per page)  (inverted index    (pickle)        (BM25 × PageRank)
                                      + PageRank)
```

| Step | File | What it does |
|------|------|--------------|
| 1. Crawl | `crawler.py` | BFS with a `deque` queue and a `seen` set, so no page is visited twice. Respects `robots.txt`, waits 0.5 s between requests and stops at `--max-pages`. On Wikipedia it follows only article links (it skips `File:`, `Talk:`, `Special:` and similar pages). |
| 2. Index | `indexer.py` | Tokenizes text (lowercase, split, remove stopwords) and builds `word -> [(doc_id, count), ...]`. Also stores document lengths. |
| 3. Rank | `search.py` | Looks up only the postings for the query words and scores them with **BM25**, so rare words count more and long pages are penalized slightly. Returns the top k with `heapq.nlargest`, plus a snippet with the matched words in bold. |
| 4. PageRank | `pagerank.py` | Runs 50 power iterations of `PR = (1-d)/N + d·Σ PR(q)/out(q)` with d = 0.85. Rank from dangling pages is spread over all pages. Final score = `BM25 × (1 + 0.3 × PageRank)`, with PageRank scaled to 0..1. |
| 5. UI | `app.py` | Flask page with a search box, results, snippets and "X results in Y ms". |

### BM25

For a query term *t* in document *D*:

```
score(t, D) = IDF(t) · tf · (k1 + 1) / (tf + k1 · (1 − b + b · |D| / avgdl))
IDF(t)      = ln((N − df + 0.5) / (df + 0.5) + 1)          k1 = 1.5, b = 0.75
```

## Complexity

| Operation | Time | Notes |
|-----------|------|-------|
| Crawl | O(V + E) | V pages and E links; each URL is queued at most once |
| Build index | O(T) | T = total tokens in all pages |
| Search | O(P + m log k) | P = postings of the query terms, m = matching docs, k = results |
| PageRank | O(I · (N + E)) | I = 50 iterations |
| Index size | O(U + P_total) | U = unique words, P_total = all postings |

## Run it

```bash
python -m venv venv
source venv/bin/activate              # Windows: venv\Scripts\activate
pip install -r requirements.txt

python crawler.py https://en.wikipedia.org/wiki/Algorithm --max-pages 1000
python indexer.py
python search.py "sorting algorithm"  # command line search
python search.py --bench              # average query time
python app.py                         # open http://127.0.0.1:5000
```

Crawling 1,000 pages takes roughly 10–15 minutes because of the polite 0.5 s delay.

## Tests

```bash
python -m pytest
```

The tests start a tiny local website and check the crawler (no duplicates,
`robots.txt`, `max_pages`, staying on one site), the indexer, PageRank, BM25
ranking, snippets (including HTML escaping) and the Flask app.

## Ideas for later

- Stemming ("running" → "run")
- Phrase search with quotes
- "Did you mean?" spelling fixes with edit distance
- Multithreaded crawling
