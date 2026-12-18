"""Step 5: Flask web UI for the search engine, plus your own notes.

Usage:
    python app.py          # then open http://127.0.0.1:5000
"""

import os
import threading
import time

from flask import Flask, abort, redirect, render_template, request, url_for

from notes import DEFAULT_NOTES, NoteStore, index_all_notes, index_note, note_doc_id
from search import DEFAULT_INDEX, SearchEngine

app = Flask(__name__)
INDEX_PATH = os.environ.get("INDEX_PATH", DEFAULT_INDEX)
NOTES_PATH = os.environ.get("NOTES_PATH", DEFAULT_NOTES)

# The development server answers requests in parallel threads. The lock
# stops a search from reading the index while a note is being added to it.
_lock = threading.Lock()
_engine = None
_notes = None


def load():
    """Load the crawled index (if there is one) and the notes, once."""
    global _engine, _notes
    if _engine is None:
        _engine = SearchEngine(INDEX_PATH if os.path.exists(INDEX_PATH) else None)
        _notes = NoteStore(NOTES_PATH)
        index_all_notes(_engine, _notes)
    return _engine, _notes


@app.route("/")
def home():
    query = request.args.get("q", "").strip()
    only_notes = request.args.get("only") == "notes"
    with _lock:
        engine, notes = load()
        n_notes = len(notes.notes)
        context = {"query": query, "results": [], "total": 0, "ms": 0.0,
                   "only_notes": only_notes,
                   "n_pages": engine.n_docs - n_notes, "n_notes": n_notes}
        if query:
            start = time.perf_counter()
            kind = "note" if only_notes else None
            context["total"], context["results"] = engine.search(query, kind=kind)
            context["ms"] = (time.perf_counter() - start) * 1000
    return render_template("index.html", **context)


@app.route("/notes")
def list_notes():
    with _lock:
        _, notes = load()
        all_notes = notes.all()
    return render_template("notes.html", notes=all_notes)


@app.route("/notes/new", methods=["GET", "POST"])
def new_note():
    title = request.form.get("title", "")
    text = request.form.get("text", "")
    if request.method == "GET":
        return render_template("note_form.html", note_title="", note_text="", error=None)
    if not text.strip():
        return render_template("note_form.html", note_title=title, note_text=text,
                               error="Write something in the note first."), 400
    with _lock:
        engine, notes = load()
        note = notes.add(title, text)
        index_note(engine, note)  # searchable right away
    return redirect(url_for("show_note", note_id=note["id"]))


@app.route("/notes/<int:note_id>")
def show_note(note_id):
    with _lock:
        _, notes = load()
        note = notes.get(note_id)
    if note is None:
        abort(404)
    return render_template("note.html", note=note)


@app.route("/notes/<int:note_id>/delete", methods=["POST"])
def delete_note(note_id):
    with _lock:
        engine, notes = load()
        if not notes.delete(note_id):
            abort(404)
        engine.remove_document(note_doc_id(note_id))
    return redirect(url_for("list_notes"))


if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
