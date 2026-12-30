from app.config import Settings
from app.judging.chunks import split_into_chunks
from evals.scan.cases import SETUPS, load_cases
from evals.scan.score import read_labels, score


def test_every_document_takes_the_chunked_path_and_has_true_labels():
    limit = Settings(_env_file=None).direct_path_max_tokens
    cases = load_cases()

    assert len(cases) == 4
    for case in cases:
        assert case.document.token_count > limit
        texts = {block.id: " ".join(block.text.split()) for block in case.document.blocks}
        assert all(texts.values()), "an empty block means a picture without text"
        for label in case.labels:
            assert label["rule"] in {rule.id for rule in case.rules}
            # Text in pictures was read by OCR and a model, so it can differ slightly.
            if not label.get("missing") and "picture" not in label:
                assert " ".join(label["quote"].split()) in texts[label["block"]]
        for setup in SETUPS:
            chunks = split_into_chunks(case.document.blocks, limit=setup.chunk_tokens)
            assert {b.id for chunk in chunks for b in chunk} == texts.keys()


def test_scores_of_a_perfect_an_empty_and_a_failed_scan():
    cases = load_cases()
    labels = read_labels(cases)

    def check(place, **result):
        return {"document": place[0], "rule": place[1], "flagged": [], "unscanned": [], **result}

    perfect = score([check(p, flagged=[p[2]]) for p in labels.violations], labels, cases)
    assert (perfect.missed, perfect.look_alikes, perfect.failed_chunks) == (set(), 0, 0)
    assert 0 < perfect.flagged_share < 0.05

    assert score([], labels, cases).missed == labels.violations.keys()

    failed = score([check(p, unscanned=[[p[2]]]) for p in labels.violations], labels, cases)
    assert failed.missed == labels.violations.keys()
    assert failed.failed_chunks == len(labels.violations)
