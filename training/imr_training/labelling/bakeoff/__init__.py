"""The bake-off: three judge prompt versions tried on the same 600 prompts before the dataset is labelled.

    sample.py     the prompts: ours, exam questions and rated issues whose real difficulty is known
    runs.py       one labelling run per version (and one more for the prompts asked twice), under one cap
    stats.py      scores against known difficulty, and when a gap between two versions is real
    rule.py       the rule that names the winner, fixed before any reply was seen
    findings.py   the finished runs read into the numbers the rule needs, and its verdict
    report.py     docs/BAKEOFF-REPORT.md: GO or NO-GO first, then the evidence; the lock on the winner

`python -m imr_training.labelling.bakeoff` runs it; ./start_labeling.sh runs it first.
"""
