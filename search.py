"""Step 3: search with BM25 ranking, boosted by PageRank (step 4).

Usage:
    python search.py "sorting algorithm"     # one query
    python search.py                          # interactive mode
    python search.py --bench                  # measure average query time
"""

import argparse
import heapq
import html
import math
import os
import pickle
import re
import time

from indexer import DEFAULT_INDEX, count_terms, tokenize
from notes import DEFAULT_NOTES, NoteStore, index_all_notes

K1 = 1.5             # how fast repeated words stop adding score
B = 0.75             # how strongly long pages are penalized
TITLE_WEIGHT = 1.0   # bonus per query term in the title, times its IDF
PAGERANK_WEIGHT = 0.3
SNIPPET_CHARS = 200


class SearchEngine:
    def __init__(self, index_path=DEFAULT_INDEX):
        """Load the index built by indexer.py, or start empty if index_path
        is None (you can still add your own notes with add_document)."""
        data = {"index": {}, "doc_lengths": {}, "docs": {}, "pagerank": {},
                "word_forms": {}}
        if index_path is not None:
            with open(index_path, "rb") as f:
                data = pickle.load(f)
        self.index = data["index"]
        self.doc_lengths = data["doc_lengths"]
        self.docs = data["docs"]
        self.pagerank = data["pagerank"]
        self.word_forms = data["word_forms"]
        # term -> pages with that term in their title (a tiny inverted index),
        # so the title bonus only touches pages that actually get it.
        self.title_index = {}
        for doc_id, doc in self.docs.items():
            for term in doc["title_terms"]:
                self.title_index.setdefault(term, []).append(doc_id)
        self.total_length = sum(self.doc_lengths.values())
        self._update_stats()

    def _update_stats(self):
        """N and the average length are part of every BM25 score."""
        self.n_docs = len(self.docs)
        total = self.total_length
        self.avg_doc_length = total / self.n_docs if total else 1.0

    def add_document(self, doc_id, title, text, url, **extra):
        """Add one document to the index in memory (incremental indexing):
        it can be found right away, without running indexer.py again."""
        if doc_id in self.docs:
            self.remove_document(doc_id)
        counts, forms = count_terms(title, text)
        for term, count in counts.items():
            self.index.setdefault(term, []).append((doc_id, count))
        for term, words in forms.items():
            self.word_forms.setdefault(term, set()).update(words)
        self.doc_lengths[doc_id] = sum(counts.values())
        self.total_length += self.doc_lengths[doc_id]
        self.docs[doc_id] = {"url": url, "title": title, "text": text,
                             "title_terms": frozenset(tokenize(title)), **extra}
        for term in self.docs[doc_id]["title_terms"]:
            self.title_index.setdefault(term, []).append(doc_id)
        self._update_stats()

    def remove_document(self, doc_id):
        """Remove a document from the index. O(postings of its terms),
        because each of its terms' posting lists is filtered once."""
        doc = self.docs.pop(doc_id)
        counts, _ = count_terms(doc["title"], doc["text"])
        for term in counts:
            kept = [(d, n) for d, n in self.index[term] if d != doc_id]
            if kept:
                self.index[term] = kept
            else:
                del self.index[term]
        for term in doc["title_terms"]:
            kept = [d for d in self.title_index[term] if d != doc_id]
            if kept:
                self.title_index[term] = kept
            else:
                del self.title_index[term]
        # word_forms keeps the document's words: a word always maps to the
        # same stem, so an extra entry never highlights a wrong word.
        self.total_length -= self.doc_lengths.pop(doc_id)
        self._update_stats()

    def idf(self, word):
        """Rare words get a high weight, words on every page get ~0."""
        df = len(self.index.get(word, ()))
        return math.log((self.n_docs - df + 0.5) / (df + 0.5) + 1)

    def bm25_scores(self, terms):
        """Score only the documents that contain at least one query term."""
        scores = {}
        for word in set(terms):
            postings = self.index.get(word)
            if not postings:
                continue
            idf = self.idf(word)
            for doc_id, tf in postings:
                length_norm = 1 - B + B * self.doc_lengths[doc_id] / self.avg_doc_length
                score = idf * tf * (K1 + 1) / (tf + K1 * length_norm)
                scores[doc_id] = scores.get(doc_id, 0.0) + score
        return scores

    def scores(self, terms):
        """Final score = (BM25 + title bonus) x (1 + 0.3 x PageRank).

        The title bonus matters because BM25 saturates: on a long page that
        mentions a word 80 times, one more mention in the title adds almost
        nothing, so a page *about* "Turing machine" could lose to a long,
        popular page that only mentions it.
        """
        unique = set(terms)
        scores = self.bm25_scores(unique)
        for term in unique:
            bonus = TITLE_WEIGHT * self.idf(term)
            for doc_id in self.title_index.get(term, ()):
                if doc_id in scores:  # always true: titles are indexed too
                    scores[doc_id] += bonus
        for doc_id in scores:
            scores[doc_id] *= 1 + PAGERANK_WEIGHT * self.pagerank.get(doc_id, 0.0)
        return scores

    def search(self, query, k=10, kind=None):
        """Return (total_matches, top-k results). Each result is a dict.

        kind="note" (or "page") keeps only documents of that kind.
        """
        terms = tokenize(query)
        if not terms:
            return 0, []

        scores = self.scores(terms)
        if kind is not None:
            scores = {doc_id: score for doc_id, score in scores.items()
                      if self.docs[doc_id].get("kind", "page") == kind}
        top = heapq.nlargest(k, scores.items(), key=lambda item: item[1])
        # Bold every word form that was indexed under a query term:
        # the query "sorted" (stem "sort") highlights sort, sorting, sorts...
        forms = set().union(*(self.word_forms.get(term, ()) for term in terms))
        pattern = words_pattern(forms)
        results = []
        for doc_id, score in top:
            doc = self.docs[doc_id]
            results.append({
                "title": doc["title"],
                "url": doc["url"],
                "score": round(score, 3),
                "snippet": make_snippet(doc["text"], pattern),
                "kind": doc.get("kind", "page"),       # "page" or "note"
                "created": doc.get("created"),         # notes only
            })
        return len(scores), results


def words_pattern(words):
    """A regex that finds any of the given words as whole words, any case."""
    if not words:
        return None
    # Longest first, so "sorting" is preferred over "sort".
    alternatives = "|".join(map(re.escape, sorted(words, key=len, reverse=True)))
    return re.compile(rf"(?<![A-Za-z0-9])(?:{alternatives})(?![A-Za-z0-9])",
                      re.IGNORECASE)


def make_snippet(text, pattern, width=SNIPPET_CHARS):
    """Return an HTML-safe snippet around the first match, matches in <b>."""
    match = pattern.search(text) if pattern else None
    center = match.start() if match else 0
    start = max(0, center - width // 3)
    end = min(len(text), start + width)

    # Don't cut words in half.
    if start > 0:
        space = text.find(" ", start)
        start = space + 1 if 0 <= space < center else start
    if end < len(text):
        space = text.rfind(" ", start, end)
        end = space if space > center else end

    # Escape the text between matches, not the whole snippet first: otherwise
    # a query word like "amp" could be bolded inside "&amp;" and break the HTML.
    parts, last = [], start
    for m in (pattern.finditer(text, start, end) if pattern else ()):
        parts.append(html.escape(text[last:m.start()]))
        parts.append(f"<b>{html.escape(m.group())}</b>")
        last = m.end()
    parts.append(html.escape(text[last:end]))
    snippet = "".join(parts)
    return ("..." if start > 0 else "") + snippet + ("..." if end < len(text) else "")


def strip_tags(snippet):
    return re.sub(r"</?b>", "", html.unescape(snippet))


def benchmark(engine, rounds=200):
    """Average query time over a set of queries built from the vocabulary."""
    words = heapq.nlargest(50, engine.index, key=lambda w: len(engine.index[w]))
    queries = [" ".join(words[i:i + 2]) for i in range(0, len(words), 2)]
    start = time.perf_counter()
    for i in range(rounds):
        engine.search(queries[i % len(queries)])
    elapsed_ms = (time.perf_counter() - start) * 1000 / rounds
    print(f"{engine.n_docs} docs, {len(engine.index)} words: "
          f"{elapsed_ms:.2f} ms per query (avg of {rounds})")


def main():
    parser = argparse.ArgumentParser(description="Search the index")
    parser.add_argument("query", nargs="*")
    parser.add_argument("--index", default=DEFAULT_INDEX)
    parser.add_argument("--notes", default=DEFAULT_NOTES,
                        help="your notes file, searched together with the pages")
    parser.add_argument("-k", type=int, default=10, help="number of results")
    parser.add_argument("--bench", action="store_true")
    args = parser.parse_args()

    has_index = os.path.exists(args.index)
    if args.bench:
        if not has_index:
            raise SystemExit(f"{args.index} not found: run crawler.py and indexer.py first")
        benchmark(SearchEngine(args.index))
        return

    engine = SearchEngine(args.index if has_index else None)
    index_all_notes(engine, NoteStore(args.notes))
    if engine.n_docs == 0:
        raise SystemExit("Nothing to search yet: run crawler.py and indexer.py, "
                         "or add notes in the web app (python app.py)")

    def run(query):
        start = time.perf_counter()
        total, results = engine.search(query, args.k)
        ms = (time.perf_counter() - start) * 1000
        print(f"\n{total} results in {ms:.1f} ms")
        for i, r in enumerate(results, 1):
            where = f"[my note, {r['created']}]" if r["kind"] == "note" else r["url"]
            print(f"{i:2}. {r['title']}  ({r['score']})\n    {where}\n"
                  f"    {strip_tags(r['snippet'])}")

    if args.query:
        run(" ".join(args.query))
    else:
        try:
            while True:
                query = input("\nsearch> ").strip()
                if query:
                    run(query)
        except (EOFError, KeyboardInterrupt):
            print()


if __name__ == "__main__":
    main()
