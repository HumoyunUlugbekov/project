# Mini Search Engine

A search engine built from scratch in Python. It has a polite BFS web
crawler, an inverted index with a hand-written **Porter stemmer**, **BM25**
ranking boosted by **PageRank**, and a small Flask web UI.

![Search results for "encrypting messages": stemming also highlights encryption, encrypt and encrypted](docs/screenshot.png)

## Results

From a crawl of 1,000 Wikipedia pages, starting at
[Algorithm](https://en.wikipedia.org/wiki/Algorithm):

| | |
|---|---|
| Pages indexed | 1,000 (98 duplicate redirect pages skipped) |
| Unique terms | ~57,800 stems (from ~78,000 distinct words) |
| Postings (term, page) pairs | ~725,000 |
| Links in the PageRank graph | ~22,600 |
| Crawl time | ~13.5 min (polite 0.5 s delay between requests) |
| Index build time | ~3.2 s |
| **Average query time** | **~0.65 ms** for typical queries; ~0.85 ms for the most common words (`python search.py --bench`) |
| Highest PageRank | Mathematics, Computer science, Algorithm, Real number, Physics |

Exact numbers depend on the crawl and the machine.

## How it works

```
crawler.py ──> data/pages.jsonl ──> indexer.py ──> data/index.pkl ──> search.py / app.py
 (BFS crawl)    (one JSON per page)  (inverted index    (pickle)        (BM25 × PageRank)
                                      + PageRank)
```

| Step | File | What it does |
|------|------|--------------|
| 1. Crawl | `crawler.py` | BFS with a `deque` queue and a `seen` set, so no page is visited twice. Respects `robots.txt`, waits 0.5 s between requests and stops at `--max-pages`. On Wikipedia it follows only article links (it skips `File:`, `Talk:`, `Special:` and similar pages). |
| 2. Index | `indexer.py` | Tokenizes text (lowercase, split, remove stopwords, **stem**) and builds `term -> [(doc_id, count), ...]`. Also stores document lengths, the title terms of each page, and which real words map to each stem (used to highlight matches). |
| 2b. Stem | `stemmer.py` | The Porter stemmer, written from scratch: `sorted`, `sorting`, `sorts` → `sort`. Checked against NLTK's implementation of the same rules on 69,000 real words with zero differences. |
| 3. Rank | `search.py` | Looks up only the postings for the query terms and scores them with **BM25**, so rare words count more and long pages are penalized slightly. Adds a **title bonus** for query terms in the page title. Returns the top k with `heapq.nlargest`, plus a snippet with the matched words in bold. |
| 4. PageRank | `pagerank.py` | Runs 50 power iterations of `PR = (1-d)/N + d·Σ PR(q)/out(q)` with d = 0.85. Rank from dangling pages is spread over all pages. |
| 5. UI | `app.py` | Flask page with a search box, results, snippets and "X results in Y ms". |

### BM25

For a query term *t* in document *D*:

```
score(t, D) = IDF(t) · tf · (k1 + 1) / (tf + k1 · (1 − b + b · |D| / avgdl))
IDF(t)      = ln((N − df + 0.5) / (df + 0.5) + 1)          k1 = 1.5, b = 0.75
```

### Final score

```
score(D) = (Σ BM25(t, D) + 1.0 · Σ IDF(t) for t in title(D)) × (1 + 0.3 · PageRank(D))
```

PageRank is scaled to 0..1, so the most-linked page gets at most a 30% boost.

## Stemming: before and after

The same 1,000 pages, searched without and with stemming:

| Query | Matching pages | Top 3 with stemming |
|-------|----------------|---------------------|
| encrypting messages | 85 → 152 | Encryption, Cryptography, Public-key cryptography |
| compiled languages | 335 → 591 | Compiler, History of compiler construction, Programming language |
| turing machine | 403 → 434 | Turing machine, Post–Turing machine, Multitape Turing machine |
| sorted lists | 160 → 619 | Merge sort, List of algorithms, Algorithm |
| operating systems | 599 → 839 | Operating system, History of operating systems, *Operations research* |

Without stemming, "encrypting" only matched pages containing that exact word,
so *Cryptography* was not in the top 3. Without stemming, "turing machine"
ranked *Algorithm* second. The last row shows the cost: Porter reduces both "operating" and "operations" to `oper`, so
*Operations research* now matches "operating systems".

Snippets highlight every form of a query word. The index stores which words
were reduced to each stem, so a single precompiled regex finds "sorting" and
"sorts" for the query "sorted". An earlier version stemmed every word of each
page while building the snippet, and that doubled the query time.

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
`robots.txt`, `max_pages`, staying on one site), the indexer, the stemmer
(examples from Porter's paper), PageRank, BM25 ranking, the title bonus,
snippets (including HTML escaping) and the Flask app.

## What real data taught me

The first version passed all its tests on a small test site. Real Wikipedia
crawls still turned up these problems:

1. **Noise in the index.** The most common indexed words were `retrieved`,
   `https`, `org`, `php` and `oldid`, which come from reference lists, "[edit]"
   links and the "Retrieved from …" footer. The crawler now removes those page
   parts (by CSS class) before extracting text. A later look at the snippets
   found more: 293 of 1,000 pages had maintenance banners ("This article needs
   additional citations…") and 386 had hatnotes ("X redirects here. For other
   uses, see …") in their text. Both are removed now: afterwards 0 pages had
   banners and 0 had hatnotes (one match turned out to be article prose).
2. **Split words.** BeautifulSoup's `get_text(" ")` puts a space between
   *every* piece of text, so `<i>The Economist</i>'s` became
   "The Economist ' s" and pronunciation guides became "/ ˈ æ l ɡ ə r ɪ ð əm /".
   The crawler now unwraps inline tags (`<i>`, `<a>`, `<span>`…) first, so
   only block elements (paragraphs, list items, table cells) are separated.
   Joining words revealed hidden text (`display:none`), such as tracking
   labels that had been indexed all along, so hidden elements are removed too.
3. **Duplicate results.** "Merge sort" showed up twice, from `/wiki/Merge_sort`
   and `/wiki/Mergesort`. Wikipedia serves redirect pages under their own URL,
   without an HTTP redirect. The crawler now reads `<link rel="canonical">`,
   skips pages it has already saved, and keeps the other URLs as *aliases*, so
   links to a redirect still count for PageRank.
4. **Wrong PageRank winners.** The highest-ranked pages were *ISBN*, *Digital
   object identifier* and *PubMed*, because almost every citation links to
   them. Citations are now removed before links are collected: reference
   lists, citation templates, and whole "External links" / "Further reading"
   sections (found by their heading, since they are often plain lists). Links
   in "See also" and navigation boxes are kept, because they point to related
   articles.
5. **Stemming changed the ranking, not only the matches.** Stemming finds far
   more relevant pages, but stems such as `sort` are less rare than the exact
   word `sorted`, so they carry less IDF weight. Long, heavily linked pages
   started to win: *Algorithm* ranked above *Turing machine* for the query
   "turing machine". Repeating the title in the text did nothing, because BM25
   saturates term frequency on long pages. A separate title bonus
   (`1.0 × IDF` per query term in the title) fixed it. Weights of 2 and 3
   overdid it: with 3, *Turing machine* ranked #2 for "machine learning".

## Ideas for later

- Lemmatization or a lighter stemmer: Porter sometimes merges unrelated words
  (`operating` and `operations` both become `oper`)
- Phrase search with quotes
- "Did you mean?" spelling fixes with edit distance
- Multithreaded crawling
