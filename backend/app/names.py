"""Finding the proper names in a text, shared by article checks and speech-to-text hints."""

import re

# Capitalised words that are not names a learner has to remember.
NOT_NAMES = {
    "I", "AI", "US", "UK", "EU", "UN",
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December",
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
}  # fmt: skip
# Titles are dropped: "Dr. Carina van den Hoven" is the name "Carina van den Hoven".
TITLES = {"Dr", "Mr", "Mrs", "Ms", "Prof", "Sir", "Dame"}
# Small words that join the parts of one name: "Council of Antiquities", "van den Hoven".
CONNECTORS = {"of", "van", "von", "den", "der", "de", "da", "del", "la", "le", "du", "el", "al", "bin"}


def proper_names(text: str) -> list[str]:
    """Distinct proper names in the text, as runs of capitalised words inside sentences.

    A heuristic: a name that only ever starts a sentence is missed, which errs on the side
    of accepting a draft rather than rejecting a good one.
    """
    # The full stop of a title does not end a sentence.
    text = re.sub(rf"\b({'|'.join(TITLES)})\.", r"\1", text)
    runs: list[list[str]] = []
    for sentence in re.split(r"(?<=[.!?:])\s+|\n+", text):
        tokens = sentence.split()
        run: list[str] = []
        # The first word is capitalised anyway, so it is skipped.
        for position in range(1, len(tokens)):
            raw = tokens[position]
            word = raw.strip("\"'“”‘’()[],;.!?:")
            possessive = re.search(r"[’']s$", word) is not None
            word = re.sub(r"[’']s$", "", word)  # "Egypt's" -> "Egypt"
            if word in TITLES:
                continue
            # A connector joins only when the name goes on after it ("van den Hoven").
            following = next((t for t in tokens[position + 1 :] if t not in CONNECTORS), "")
            if run and word in CONNECTORS and raw == word and following[:1].isupper():
                run.append(word)
                continue
            if not (word[:1].isupper() and word not in NOT_NAMES):
                runs.append(run)
                run = []
                continue
            run.append(word)
            # "Alice, Bob" is two names, and so is "Egypt's Supreme Council".
            if possessive or raw != raw.rstrip(',;:)]"”’'):
                runs.append(run)
                run = []
        runs.append(run)

    names: dict[str, str] = {}
    for run in runs:
        if run:
            name = " ".join(run)
            names.setdefault(name.lower(), name)
    return list(names.values())
