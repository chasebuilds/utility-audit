"""The demo, generated and analyzed once and shared by the test modules that need it."""

import csv
import io
from collections import Counter

from utility_audit.analysis import analyze
from utility_audit.demo import demo_inputs
from utility_audit.loader import load_text
from utility_audit.policy import default_policy

POLICY = default_policy()
INPUTS = demo_inputs()
DS = load_text(INPUTS)
AN = analyze(DS, POLICY)
COUNTS = Counter(f.rule for f in AN.findings)
T = AN.totals


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


SITES = rows(INPUTS["sites"])
ACCOUNTS = rows(INPUTS["accounts"])
BILLS = rows(INPUTS["bills"])
TARIFFS = rows(INPUTS["tariffs"])
WEATHER = rows(INPUTS["weather"])
