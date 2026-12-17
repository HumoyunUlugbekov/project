"""The Porter stemmer (M. F. Porter, 1980), written from scratch.

Stemming maps related word forms to one "stem", so a search for "sorted"
also finds pages that say "sorting" or "sorts":

    connect, connected, connecting, connection, connections -> connect
    sort, sorted, sorting, sorts                             -> sort

A stem is not always a real word ("happiness" -> "happi"). It only has to be
the same for related words.

The algorithm removes suffixes in 5 steps. Each rule has a condition on the
"measure" m of what is left of the word (roughly, its number of syllables),
so short words such as "sing" or "bled" are not cut down too far.

This follows Martin Porter's reference implementation, including its two
small changes to the 1980 paper: words of 1 or 2 letters are not stemmed,
and step 2 uses "bli" -> "ble" (not "abli" -> "able") plus "logi" -> "log".
"""

from functools import lru_cache

VOWELS = frozenset("aeiou")


def _is_consonant(word, i):
    """a, e, i, o and u are vowels. y is a vowel after a consonant (in "by"),
    and a consonant at the start of a word or after a vowel (in "toy")."""
    ch = word[i]
    if ch in VOWELS:
        return False
    if ch == "y":
        return i == 0 or not _is_consonant(word, i - 1)
    return True


def _measure(stem):
    """m in [C](VC)^m[V]: the number of vowel->consonant sequences.

    tree, by -> 0      trouble, oats, trees -> 1      troubles, private -> 2
    """
    m = 0
    prev_is_vowel = False
    for i in range(len(stem)):
        is_vowel = not _is_consonant(stem, i)
        if prev_is_vowel and not is_vowel:
            m += 1
        prev_is_vowel = is_vowel
    return m


def _has_vowel(stem):
    return any(not _is_consonant(stem, i) for i in range(len(stem)))


def _ends_double_consonant(word):
    return (len(word) >= 2 and word[-1] == word[-2]
            and _is_consonant(word, len(word) - 1))


def _ends_cvc(word):
    """Consonant-vowel-consonant at the end, where the last consonant is not
    w, x or y ("hop", "fil" but not "snow" or "box")."""
    n = len(word)
    return (n >= 3
            and _is_consonant(word, n - 3)
            and not _is_consonant(word, n - 2)
            and _is_consonant(word, n - 1)
            and word[-1] not in "wxy")


def _m_above_0(stem):
    return _measure(stem) > 0


def _m_above_1(stem):
    return _measure(stem) > 1


def _apply_rules(word, rules):
    """Use only the rule with the longest matching suffix. Rules are ordered
    so that this is the first one that matches. If its condition fails, the
    word stays as it is (no shorter suffix is tried)."""
    for suffix, replacement, condition in rules:
        if word.endswith(suffix):
            stem = word[:len(word) - len(suffix)]
            return stem + replacement if condition(stem) else word
    return word


def _step1a(word):
    """Plurals: caresses -> caress, ponies -> poni, cats -> cat."""
    if word.endswith(("sses", "ies")):
        return word[:-2]
    if word.endswith("ss"):
        return word
    if word.endswith("s"):
        return word[:-1]
    return word


def _step1b(word):
    """-ed and -ing: feed -> feed, agreed -> agree, motoring -> motor."""
    if word.endswith("eed"):
        return word[:-1] if _measure(word[:-3]) > 0 else word
    for suffix in ("ed", "ing"):
        if word.endswith(suffix):
            stem = word[:-len(suffix)]
            if not _has_vowel(stem):      # "bled", "sing" stay as they are
                return word
            # Tidy up what is left: conflat(ed) -> conflate,
            # hopp(ing) -> hop, fil(ing) -> file.
            if stem.endswith(("at", "bl", "iz")):
                return stem + "e"
            if _ends_double_consonant(stem) and stem[-1] not in "lsz":
                return stem[:-1]
            if _measure(stem) == 1 and _ends_cvc(stem):
                return stem + "e"
            return stem
    return word


def _step1c(word):
    """happy -> happi, but sky -> sky."""
    if word.endswith("y") and _has_vowel(word[:-1]):
        return word[:-1] + "i"
    return word


STEP2_RULES = [(suffix, replacement, _m_above_0) for suffix, replacement in [
    ("ational", "ate"), ("tional", "tion"), ("enci", "ence"), ("anci", "ance"),
    ("izer", "ize"), ("bli", "ble"), ("alli", "al"), ("entli", "ent"),
    ("eli", "e"), ("ousli", "ous"), ("ization", "ize"), ("ation", "ate"),
    ("ator", "ate"), ("alism", "al"), ("iveness", "ive"), ("fulness", "ful"),
    ("ousness", "ous"), ("aliti", "al"), ("iviti", "ive"), ("biliti", "ble"),
    ("logi", "log"),
]]

STEP3_RULES = [(suffix, replacement, _m_above_0) for suffix, replacement in [
    ("icate", "ic"), ("ative", ""), ("alize", "al"), ("iciti", "ic"),
    ("ical", "ic"), ("ful", ""), ("ness", ""),
]]


def _ion_condition(stem):
    """-ion is removed only after s or t: adoption -> adopt, but not onion."""
    return _measure(stem) > 1 and stem.endswith(("s", "t"))


STEP4_RULES = [
    (suffix, "", _ion_condition if suffix == "ion" else _m_above_1)
    for suffix in ["al", "ance", "ence", "er", "ic", "able", "ible", "ant",
                   "ement", "ment", "ent", "ion", "ou", "ism", "ate", "iti",
                   "ous", "ive", "ize"]
]


def _step5(word):
    """Final -e and -ll: probate -> probat, rate -> rate, controll -> control."""
    if word.endswith("e"):
        stem = word[:-1]
        m = _measure(stem)
        if m > 1 or (m == 1 and not _ends_cvc(stem)):
            word = stem
    if word.endswith("ll") and _measure(word) > 1:
        word = word[:-1]
    return word


@lru_cache(maxsize=100_000)
def stem(word):
    """Return the Porter stem of a lowercase word."""
    if len(word) <= 2:
        return word
    word = _step1a(word)
    word = _step1b(word)
    word = _step1c(word)
    word = _apply_rules(word, STEP2_RULES)
    word = _apply_rules(word, STEP3_RULES)
    word = _apply_rules(word, STEP4_RULES)
    return _step5(word)
