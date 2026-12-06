"""The README says what the code does: its story lines, rules, commands, inputs, precedence,
screenshots and test count all match the real thing."""

import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest
from demo_data import AN, DS

from donor_retention.cli import build_parser
from donor_retention.demo import PLANTED
from donor_retention.model import CAMPAIGN_COLUMNS, DONOR_COLUMNS, GIFT_COLUMNS, PLEDGE_COLUMNS
from donor_retention.policy import SECTIONS
from donor_retention.reports import story_lines
from donor_retention.rules import GIFT_PRECEDENCE, RULES

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
FLAT = " ".join(README.split())


def section(title):
    return README.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]


def test_sections_in_order():
    heads = re.findall(r"^## (.+)$", README, re.M)
    assert heads == ["What it answers", "Quick start", "Input", "Method", "Rules",
                     "Honesty and limits", "Tests", "Development", "License"]


@pytest.mark.parametrize("line", story_lines(AN))
def test_story_line_is_quoted_verbatim(line):
    assert f"- {line}\n" in section("What it answers")


def test_no_story_line_in_readme_that_the_demo_does_not_write():
    quoted = [ln[2:] for ln in section("What it answers").splitlines() if ln.startswith("- ")]
    assert quoted == story_lines(AN)


def test_demo_size_claim():
    assert "about 4,700 donor records" in FLAT and round(len(DS.donors), -2) == 4700
    assert "FY2022 to FY2026, July to June" in FLAT


@pytest.mark.parametrize("rid", list(RULES))
def test_rule_table_row(rid):
    r = RULES[rid]
    assert f"| {rid} | {r.scope} | {r.title} | {r.effect} |" in README


def test_rule_table_has_every_rule_once():
    assert len(re.findall(r"^\| DR\d{3} \|", README, re.M)) == len(RULES)


def test_precedence_matches_the_code():
    assert "in the order " + ", ".join(GIFT_PRECEDENCE) + "." in FLAT


def test_planted_total_claim():
    assert f"({sum(PLANTED.values())} in all)" in FLAT


def _commands():
    sub = next(a for a in build_parser()._actions if a.dest == "cmd")
    return sorted(sub.choices)


@pytest.mark.parametrize("cmd", _commands())
def test_every_command_in_quick_start(cmd):
    assert f"donor-retention {cmd} " in section("Quick start")


@pytest.mark.parametrize("flag", ["--policy", "--as-of", "--households", "-o", "--rule",
                                  "--format", "--action", "--segment"])
def test_flags_documented(flag):
    assert f"`{flag}" in README or f" {flag} " in section("Quick start")


@pytest.mark.parametrize("name,cols", [("donors.csv", DONOR_COLUMNS), ("gifts.csv", GIFT_COLUMNS),
                                       ("pledges.csv", PLEDGE_COLUMNS),
                                       ("campaigns.csv", CAMPAIGN_COLUMNS)])
def test_input_table_lists_every_column(name, cols):
    row = next(ln for ln in section("Input").splitlines() if ln.startswith(f"| `{name}`"))
    assert re.findall(r"`([a-z_]+)`", row.split("|")[2]) == list(cols)


@pytest.mark.parametrize("key", ["start_month", "sybunt_years", "merge_households",
                                 "major_gift_cents", "stopped_after_missed", "cap_pct"])
def test_policy_keys_named_in_method(key):
    assert f"`{key}" in section("Method")


def test_policy_sections_exist():
    assert {"fiscal", "lapse", "donors", "recurring", "asks", "rfm"} <= SECTIONS


@pytest.mark.parametrize("name,dark", [("overview-light.png", False),
                                       ("waterfall-dark.png", True)])
def test_screenshot_is_a_1280_wide_png(name, dark):
    data = (ROOT / "docs" / name).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    assert width == 1280 and height > 600
    assert f"(docs/{name})" in README


def test_related_repos():
    for repo in ("grant-track", "cohort-lab"):
        assert f"(https://github.com/chasebuilds/{repo})" in README


def test_example_report_linked():
    assert "(docs/example-report.html)" in README


def _collected():
    """Count the whole suite in a child pytest, whatever subset this run selected. Uses the
    running interpreter and the repo root, so it works the same on Linux and Windows CI."""
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p",
                        "no:cacheprovider", str(ROOT / "tests")], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       check=False, timeout=600)
    m = re.search(r"(\d+) tests? collected", r.stdout)
    assert r.returncode == 0 and m, r.stdout[-2000:] + r.stderr[-2000:]
    return int(m.group(1))


def test_readme_test_count_is_honest():
    m = re.search(r"([\d,]+) tests \(the suite collects", section("Tests"))
    claimed = int(m.group(1).replace(",", ""))
    got = _collected()
    assert claimed >= 700 and abs(got - claimed) <= 25, (claimed, got)


def test_test_breakdown_adds_up():
    nums = [int(n.replace(",", "")) for n in
            re.findall(r"([\d,]+) (?:are|compare) ", " ".join(section("Tests").split()))]
    claimed = int(re.search(r"([\d,]+) tests \(", section("Tests")).group(1).replace(",", ""))
    assert len(nums) == 4 and abs(sum(nums) - claimed) <= 10, (nums, claimed)
