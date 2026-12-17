"""Step 5: Flask web UI for the search engine.

Usage:
    python app.py          # then open http://127.0.0.1:5000
"""

import os
import time

from flask import Flask, render_template, request

from search import DEFAULT_INDEX, SearchEngine

app = Flask(__name__)
INDEX_PATH = os.environ.get("INDEX_PATH", DEFAULT_INDEX)
_engine = None


def get_engine():
    """Load the index once, on the first search."""
    global _engine
    if _engine is None and os.path.exists(INDEX_PATH):
        _engine = SearchEngine(INDEX_PATH)
    return _engine


@app.route("/")
def home():
    query = request.args.get("q", "").strip()
    engine = get_engine()
    context = {"query": query, "results": [], "total": 0, "ms": 0.0,
               "error": None, "n_docs": engine.n_docs if engine else 0}

    if engine is None:
        context["error"] = ("No index found. Run crawler.py and indexer.py first.")
    elif query:
        start = time.perf_counter()
        context["total"], context["results"] = engine.search(query)
        context["ms"] = (time.perf_counter() - start) * 1000

    return render_template("index.html", **context)


if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
