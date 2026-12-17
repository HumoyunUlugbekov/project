import pytest

from stemmer import _measure, stem

# Examples from Porter's 1980 paper, run through the whole algorithm.
PAPER_EXAMPLES = {
    "caresses": "caress", "ponies": "poni", "cats": "cat", "feed": "feed",
    "agreed": "agre", "plastered": "plaster", "bled": "bled",
    "motoring": "motor", "sing": "sing", "conflated": "conflat",
    "hopping": "hop", "falling": "fall", "hissing": "hiss", "filing": "file",
    "happy": "happi", "sky": "sky", "relational": "relat",
    "conditional": "condit", "rational": "ration", "vietnamization": "vietnam",
    "hopefulness": "hope", "sensibiliti": "sensibl", "electrical": "electr",
    "goodness": "good", "allowance": "allow", "adjustment": "adjust",
    "adoption": "adopt", "effective": "effect", "probate": "probat",
    "rate": "rate", "cease": "ceas", "controll": "control", "roll": "roll",
}


@pytest.mark.parametrize("word, expected", PAPER_EXAMPLES.items())
def test_paper_examples(word, expected):
    assert stem(word) == expected


@pytest.mark.parametrize("forms", [
    ["sort", "sorted", "sorting", "sorts"],
    ["connect", "connected", "connecting", "connection", "connections"],
    ["algorithm", "algorithms", "algorithmic"],
    ["run", "running", "runs"],
])
def test_related_forms_share_a_stem(forms):
    assert len({stem(word) for word in forms}) == 1


def test_short_words_are_not_stemmed():
    assert stem("is") == "is"
    assert stem("as") == "as"


@pytest.mark.parametrize("word, m", [
    ("tr", 0), ("ee", 0), ("tree", 0), ("by", 0),
    ("trouble", 1), ("oats", 1), ("trees", 1), ("ivy", 1),
    ("troubles", 2), ("private", 2), ("oaten", 2), ("orrery", 2),
])
def test_measure(word, m):
    assert _measure(word) == m
