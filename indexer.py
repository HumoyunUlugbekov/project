"""Step 2: build an inverted index from data/pages.jsonl.

index = {"sorting": [(doc_id, count), ...], ...}

Everything the search engine needs (index, document lengths, page metadata
and PageRank scores) is saved with pickle to data/index.pkl.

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


def tokenize(text):
    """Lowercase, split into words, drop stopwords and 1-letter tokens."""
    return [
        word for word in TOKEN_RE.findall(text.lower())
        if len(word) > 1 and word not in STOPWORDS
    ]


def load_pages(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_index(pages):
    """Return the data structure saved to index.pkl."""
    index = {}
    doc_lengths = {}
    docs = {}

    for page in pages:
        doc_id = page["id"]
        # The title is counted too, so pages *about* a word score higher.
        tokens = tokenize(page["title"] + " " + page["text"])
        doc_lengths[doc_id] = len(tokens)
        docs[doc_id] = {"url": page["url"], "title": page["title"],
                        "text": page["text"]}
        for word, count in Counter(tokens).items():
            index.setdefault(word, []).append((doc_id, count))

    n_docs = len(pages)
    avg_len = sum(doc_lengths.values()) / n_docs if n_docs else 0.0
    ranks = normalize(pagerank(build_graph(pages)))

    return {
        "index": index,
        "doc_lengths": doc_lengths,
        "avg_doc_length": avg_len,
        "docs": docs,
        "pagerank": ranks,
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
