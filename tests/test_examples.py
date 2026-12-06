"""The committed demo folder and docs page are exactly what the code produces today."""

import json
from pathlib import Path

import pytest

from donor_retention.cli import main
from donor_retention.demo import PLANTED, write_demo
from donor_retention.policy import POLICY_TOML

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
COMMITTED = ["campaigns.csv", "donors.csv", "gifts.csv", "out/findings.csv", "out/lybunt.csv",
             "out/report.html", "out/report.json", "out/report.txt", "out/segments.csv",
             "out/sybunt.csv", "out/upgrades.csv", "pledges.csv", "policy.toml"]


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    folder = tmp_path_factory.mktemp("demo")
    write_demo(folder)
    return folder


def test_committed_file_list():
    got = sorted(p.relative_to(EX).as_posix() for p in EX.rglob("*") if p.is_file())
    assert got == COMMITTED


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_file_matches_a_fresh_demo_byte_for_byte(fresh, name):
    assert (EX / name).read_bytes() == (fresh / name).read_bytes(), name


@pytest.mark.parametrize("name", COMMITTED)
def test_lf_and_final_newline(name):
    data = (EX / name).read_bytes()
    assert b"\r" not in data and data.endswith(b"\n")


def test_docs_page_is_the_demo_report():
    assert (ROOT / "docs" / "example-report.html").read_bytes() == (
        EX / "out" / "report.html").read_bytes()


def test_report_json_counts_match_the_planted_counts():
    data = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
    got: dict[str, int] = {}
    for f in data["findings"]:
        got[f["rule"]] = got.get(f["rule"], 0) + 1
    assert got == PLANTED


def test_policy_file_is_the_example_policy():
    assert (EX / "policy.toml").read_text(encoding="utf-8") == POLICY_TOML


@pytest.mark.parametrize("cmd,name", [(["check"], "findings.csv"), (["lybunt"], "lybunt.csv"),
                                      (["sybunt"], "sybunt.csv"), (["upgrades"], "upgrades.csv"),
                                      (["segments"], "segments.csv"),
                                      (["report"], "report.txt"),
                                      (["report", "--format", "json"], "report.json"),
                                      (["report", "--format", "html"], "report.html")])
def test_cli_on_committed_inputs_reproduces_committed_outputs(capsys, cmd, name):
    main([cmd[0], str(EX), *cmd[1:]])
    assert capsys.readouterr().out == (EX / "out" / name).read_text(encoding="utf-8")


def test_validate_on_committed_inputs_is_clean(capsys):
    assert main(["validate", str(EX)]) == 0
    assert capsys.readouterr().out == "file,line,problem\n"
