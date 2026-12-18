"""Tests for your own notes: saving, searching and deleting them."""

import json

from notes import NoteStore, index_all_notes, make_title
from search import SearchEngine


def test_note_store_saves_to_disk(tmp_path):
    path = tmp_path / "notes.json"
    store = NoteStore(str(path))
    first = store.add("Shopping", "Buy milk and eggs")
    second = store.add("", "Call the dentist on Monday\nNumber is in my phone")

    assert second["title"] == "Call the dentist on Monday"   # title from text
    assert [n["id"] for n in store.all()] == [2, 1]          # newest first

    reloaded = NoteStore(str(path))                          # survives a restart
    assert reloaded.get(1)["text"] == "Buy milk and eggs"
    assert reloaded.delete(first["id"]) and not reloaded.delete(99)
    assert [n["id"] for n in json.loads(path.read_text())] == [2]


def test_make_title():
    assert make_title("") == "Untitled note"
    assert make_title("short") == "short"
    assert make_title("word " * 30).endswith("...")
    assert len(make_title("word " * 30)) <= 63


def test_engine_add_and_remove_documents():
    engine = SearchEngine(None)  # no crawled pages at all
    assert engine.search("milk") == (0, [])

    engine.add_document("note-1", "Shopping", "Buy milk and eggs", url="/notes/1")
    engine.add_document("note-2", "Recipe", "Pancakes need milk, flour and eggs",
                        url="/notes/2")
    total, results = engine.search("eggs")
    assert total == 2
    assert engine.n_docs == 2

    engine.remove_document("note-1")
    total, results = engine.search("shopping eggs")
    assert total == 1 and results[0]["title"] == "Recipe"
    assert "shop" not in engine.index and "shop" not in engine.title_index
    assert engine.avg_doc_length == engine.doc_lengths["note-2"]

    # Adding a document with an existing id replaces it.
    engine.add_document("note-2", "Recipe", "Pancakes need milk", url="/notes/2")
    assert engine.n_docs == 1 and engine.search("eggs") == (0, [])
    assert engine.total_length == sum(engine.doc_lengths.values()) == 4  # recip, pancak, need, milk


def test_notes_are_searched_with_crawled_pages(index_path, tmp_path):
    engine = SearchEngine(index_path)
    n_pages = engine.n_docs
    store = NoteStore(str(tmp_path / "notes.json"))
    store.add("Quicksort trick", "Pick the median of three as the pivot when sorting")
    index_all_notes(engine, store)

    assert engine.n_docs == n_pages + 1
    total, results = engine.search("sorted pivot")
    assert results[0]["title"] == "Quicksort trick"
    assert results[0]["kind"] == "note" and results[0]["url"] == "/notes/1"
    assert "<b>sorting</b>" in results[0]["snippet"]

    # The "My notes" filter keeps only notes; kind="page" keeps only pages.
    assert total > 1
    assert engine.search("sorted pivot", kind="note") == (1, results[:1])
    page_total, page_results = engine.search("sorted pivot", kind="page")
    assert page_total == total - 1
    assert all(r["kind"] == "page" for r in page_results)


def test_web_my_notes_filter(webapp):
    client = webapp.app.test_client()
    client.post("/notes/new", data={"title": "", "text": "Bubble sorting is slow"})

    every = " ".join(client.get("/?q=sorting").get_data(as_text=True).split())
    assert "Sorting algorithms" in every and "Bubble sorting is slow" in every
    assert '<a href="/?q=sorting" class="active">All</a>' in every

    mine = " ".join(client.get("/?q=sorting&only=notes").get_data(as_text=True).split())
    assert "Bubble sorting is slow" in mine and "Sorting algorithms" not in mine
    assert "1 result in" in mine
    assert 'class="active">My notes</a>' in mine
    assert '<input type="hidden" name="only" value="notes">' in mine  # next search keeps the filter


def test_web_add_search_and_delete_a_note(webapp):
    client = webapp.app.test_client()

    resp = client.post("/notes/new", data={"title": "Wifi password",
                                           "text": "The guest wifi password is <b>tulip42</b>"})
    assert resp.status_code == 302 and resp.headers["Location"] == "/notes/1"

    page = client.get("/notes/1").get_data(as_text=True)
    assert "Wifi password" in page
    assert "&lt;b&gt;tulip42&lt;/b&gt;" in page   # your text is shown, not run as HTML

    results = client.get("/?q=wifi").get_data(as_text=True)
    assert "My note" in results and 'href="/notes/1"' in results
    assert "1 page" not in results               # it is the note, not a crawled page

    assert "Wifi password" in client.get("/notes").get_data(as_text=True)

    resp = client.post("/notes/1/delete")
    assert resp.status_code == 302
    assert "Nothing matches" in client.get("/?q=wifi").get_data(as_text=True)
    assert client.get("/notes/1").status_code == 404
    assert client.post("/notes/1/delete").status_code == 404


def test_web_rejects_empty_note(webapp):
    client = webapp.app.test_client()
    resp = client.post("/notes/new", data={"title": "Only a title", "text": "   "})
    assert resp.status_code == 400
    assert "Write something" in resp.get_data(as_text=True)
    assert "Only a title" in resp.get_data(as_text=True)   # what you typed is kept


def test_web_works_without_crawled_pages(webapp, tmp_path, monkeypatch):
    monkeypatch.setattr(webapp, "INDEX_PATH", str(tmp_path / "missing.pkl"))
    client = webapp.app.test_client()
    assert "Nothing to search yet" in client.get("/").get_data(as_text=True)

    client.post("/notes/new", data={"title": "", "text": "Exam on Friday at 9"})
    results = client.get("/?q=exam").get_data(as_text=True)
    assert "Exam on Friday at 9" in results
