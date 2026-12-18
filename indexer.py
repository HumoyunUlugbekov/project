"""Step 2: build an inverted index from data/pages.jsonl.

index = {"sort": [(doc_id, count), ...], ...}   (words are stemmed)

Everything the search engine needs (index, document lengths, page metadata,
PageRank scores and the word forms behind each stem, used to highlight
matches) is saved with pickle to data/index.pkl.

Usage:
    python indexer.py
"""

import argparse
import json
import os
import pickle
import re
import time
from collections import Counter

from pagerank import build_graph, normalize, pagerank
from stemmer import stem

DEFAULT_PAGES = os.path.join("data", "pages.jsonl")
DEFAULT_INDEX = os.path.join("data", "index.pkl")

STOPWORDS = frozenset("""
a about above after again against all am an and any are as at be because been
before being below between both but by can could did do does doing down during
each few for from further had has have having he her here hers herself him
himself his how i if in into is it its itself just me more most my myself no
nor not now of off on once only or other our ours ourselves out over own same
she should so some such than that the their theirs them themselves then there
these they this those through to too under until up very was we were what when
where which while who whom why will with would you your yours yourself
yourselves also may one two used use using
""".split())

TOKEN_RE = re.compile(r"[a-z0-9]+")


def index_term(word):
    """The index term for one lowercase word: its stem, or None for
    stopwords and 1-letter words, which are not indexed."""
    if len(word) < 2 or word in STOPWORDS:
        return None
    return stem(word)


def tokenize(text):
    """Lowercase, split into words, drop stopwords, stem: the same steps for
    pages and queries, so "Sorted" in a query finds "sorting" on a page."""
    terms = (index_term(word) for word in TOKEN_RE.findall(text.lower()))
    return [term for term in terms if term]


def count_terms(title, text):
    """Count the index terms of one document (title + text), and remember
    which real words were reduced to each term: "sort" -> {"sorted", ...}.

    Same steps as tokenize(), but each distinct word is stemmed only once
    instead of at every occurrence, which is much faster for long pages.
    The title is counted too, so pages *about* a word score higher.
    """
    words = Counter(TOKEN_RE.findall((title + " " + text).lower()))
    counts, forms = Counter(), {}
    for word, count in words.items():
        term = index_term(word)
        if term:
            counts[term] += count
            forms.setdefault(term, set()).add(word)
    return counts, forms


def load_pages(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_index(pages):
    """Return the data structure saved to index.pkl."""
    index = {}
    doc_lengths = {}
    docs = {}
    word_forms = {}  # stem -> words seen in pages, e.g. "sort" -> {"sorted", ...}

    for page in pages:
        doc_id = page["id"]
        docs[doc_id] = {"url": page["url"], "title": page["title"],
                        "text": page["text"],
                        "title_terms": frozenset(tokenize(page["title"]))}

        term_counts, forms = count_terms(page["title"], page["text"])
        for term, words in forms.items():
            word_forms.setdefault(term, set()).update(words)

        doc_lengths[doc_id] = sum(term_counts.values())
        for term, count in term_counts.items():
            index.setdefault(term, []).append((doc_id, count))

    n_docs = len(pages)
    avg_len = sum(doc_lengths.values()) / n_docs if n_docs else 0.0
    ranks = normalize(pagerank(build_graph(pages)))

    return {
        "index": index,
        "doc_lengths": doc_lengths,
        "avg_doc_length": avg_len,
        "docs": docs,
        "pagerank": ranks,
        "word_forms": word_forms,
    }


def main():
    parser = argparse.ArgumentParser(description="Build the inverted index")
    parser.add_argument("--pages", default=DEFAULT_PAGES)
    parser.add_argument("--output", default=DEFAULT_INDEX)
    args = parser.parse_args()

    start = time.time()
    pages = load_pages(args.pages)
    data = build_index(pages)
    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    with open(args.output, "wb") as f:
        pickle.dump(data, f)

    print(f"Indexed {len(pages)} pages, {len(data['index'])} unique words "
          f"in {time.time() - start:.2f}s -> {args.output}")
    top = sorted(data["index"].items(), key=lambda kv: len(kv[1]), reverse=True)
    print("Most common words:", ", ".join(word for word, _ in top[:10]))


if __name__ == "__main__":
    main()
