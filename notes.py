"""Your own notes, searchable together with the crawled pages.

Notes are saved in data/notes.json, separately from the crawl, so running
crawler.py or indexer.py again never deletes them.
"""

import json
import os
from datetime import datetime

DEFAULT_NOTES = os.path.join("data", "notes.json")


class NoteStore:
    def __init__(self, path=DEFAULT_NOTES):
        self.path = path
        self.notes = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.notes = {note["id"]: note for note in json.load(f)}

    def _save(self):
        """Write to a temporary file first, then swap it in, so a crash in
        the middle of saving can't leave a half-written notes file."""
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(list(self.notes.values()), f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def add(self, title, text):
        """Save a new note and return it. Without a title, the first words
        of the text are used."""
        text = text.strip()
        title = title.strip() or make_title(text)
        note_id = max(self.notes, default=0) + 1
        note = {"id": note_id, "title": title, "text": text,
                "created": datetime.now().strftime("%Y-%m-%d %H:%M")}
        self.notes[note_id] = note
        self._save()
        return note

    def get(self, note_id):
        return self.notes.get(note_id)

    def delete(self, note_id):
        """Delete a note. Returns False if there was no such note."""
        if self.notes.pop(note_id, None) is None:
            return False
        self._save()
        return True

    def all(self):
        """All notes, newest first."""
        return sorted(self.notes.values(), key=lambda n: n["id"], reverse=True)


def make_title(text, max_chars=60):
    first_line = text.splitlines()[0] if text else ""
    if len(first_line) <= max_chars:
        return first_line or "Untitled note"
    return first_line[:max_chars].rsplit(" ", 1)[0] + "..."


def note_doc_id(note_id):
    """Notes get ids like "note-3" in the search index; crawled pages use
    numbers, so the two can never clash."""
    return f"note-{note_id}"


def index_note(engine, note):
    """Add one note to a SearchEngine, so it can be found right away."""
    engine.add_document(note_doc_id(note["id"]), note["title"], note["text"],
                        url=f"/notes/{note['id']}", kind="note",
                        created=note["created"])


def index_all_notes(engine, store):
    for note in store.all():
        index_note(engine, note)
