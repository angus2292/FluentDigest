from scripts.compare_stt import align, reference_words, words


def test_alignment_counts_dropped_words_and_fillers():
    reference = words("Um, so the the article is about, uh, solar buses.")
    hypothesis = words("So the article is about solar busses.")
    counts, missing = align(reference, hypothesis)
    assert counts.reference == 10
    assert counts.deletions == 3  # um, one "the", uh
    assert counts.substitutions == 1  # buses -> busses
    assert counts.insertions == 0
    assert (counts.fillers_said, counts.fillers_kept) == (2, 0)
    assert sorted(missing) == ["the", "uh", "um"]


def test_identical_text_has_no_errors():
    counts, missing = align(words("It works."), words("it works"))
    assert (counts.substitutions, counts.deletions, counts.insertions, missing) == (0, 0, 0, [])


def test_marked_slips_count_as_kept_only_when_transcribed_unchanged():
    reference, slips = reference_words("The company *want* a new factory, and they *is* happy.")
    assert reference[2] == "want" and slips == {2, 8}
    counts, _ = align(reference, words("The company wants a new factory, and they is happy."), slips)
    assert (counts.slips_said, counts.slips_kept) == (2, 1)
