"""The demo, generated and analyzed once and shared by the test modules that need it."""

import csv
import io
from collections import Counter

from donor_retention.analysis import analyze
from donor_retention.demo import demo_inputs
from donor_retention.loader import load_text
from donor_retention.policy import default_policy

POLICY = default_policy()
INPUTS = demo_inputs()
DS = load_text(INPUTS, POLICY.as_of)
AN = analyze(DS, POLICY)
COUNTS = Counter(f.rule for f in AN.findings)
T = AN.totals


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


DONORS = rows(INPUTS["donors"])
GIFTS = rows(INPUTS["gifts"])
PLEDGES = rows(INPUTS["pledges"])
CAMPAIGNS = rows(INPUTS["campaigns"])
