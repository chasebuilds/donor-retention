"""The command line: every command, its exit codes, its filters and its errors."""

import csv
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import donor, gift, monthly, texts

from donor_retention import __version__
from donor_retention.analysis import ACTIONS, SEGMENTS
from donor_retention.cli import main
from donor_retention.model import FILES
from donor_retention.policy import POLICY_TOML
from donor_retention.rules import RULES

ROOT = Path(__file__).resolve().parents[1]
EX = str(ROOT / "examples" / "demo")


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def _folder(tmp_path, donors=None, gifts=(), policy=None):
    for k, text in texts(donors, gifts).items():
        (tmp_path / FILES[k]).write_text(text, encoding="utf-8")
    if policy:
        (tmp_path / "policy.toml").write_text(policy, encoding="utf-8")
    return str(tmp_path)


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0 and __version__ in capsys.readouterr().out


def test_no_command_is_an_error():
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


def test_rules_command(capsys):
    assert main(["rules"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == len(RULES) and out[0].startswith("DR001  gift")


def test_policy_command(capsys, tmp_path):
    assert main(["policy"]) == 0 and capsys.readouterr().out == POLICY_TOML
    p = tmp_path / "p.toml"
    assert main(["policy", "-o", str(p)]) == 0
    assert p.read_bytes() == POLICY_TOML.encode("utf-8")


def test_validate_clean_and_dirty(capsys, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert main(["validate", _folder(a, gifts=[gift()])]) == 0
    assert capsys.readouterr().out == "file,line,problem\n"
    dirty = _folder(b, gifts=[gift(cents="x")])
    assert main(["validate", dirty]) == 1
    assert "gifts.csv,2," in capsys.readouterr().out


def test_check_exit_codes(capsys, tmp_path):
    assert main(["check", _folder(tmp_path, gifts=[gift()])]) == 0
    capsys.readouterr()
    (tmp_path / "gifts.csv").write_text(texts(gifts=[gift(cents=0)])["gifts"], encoding="utf-8")
    assert main(["check", str(tmp_path)]) == 1
    assert rows(capsys.readouterr().out)[0]["rule"] == "DR008"


@pytest.mark.parametrize("rid", ["DR003", "dr003"])
def test_check_one_rule(capsys, rid):
    assert main(["check", EX, "--rule", rid]) == 1
    got = rows(capsys.readouterr().out)
    assert got and {r["rule"] for r in got} == {"DR003"}


def test_check_unknown_rule(capsys):
    assert main(["check", EX, "--rule", "DR099"]) == 2
    assert "unknown rule" in capsys.readouterr().err


@pytest.mark.parametrize("fmt,start", [("text", "donor-retention "), ("json", "{"),
                                       ("html", "<!doctype html>")])
def test_report_formats(capsys, tmp_path, fmt, start):
    folder = _folder(tmp_path, gifts=[gift(), gift("2022-09-01")])
    assert main(["report", folder, "--format", fmt]) == 0
    out = capsys.readouterr().out
    assert out.startswith(start)
    if fmt == "json":
        assert json.loads(out)["tool"] == "donor-retention"


def test_output_file_is_lf(tmp_path):
    folder = _folder(tmp_path, gifts=[gift()])
    out = tmp_path / "r.txt"
    assert main(["report", folder, "-o", str(out)]) == 0
    assert b"\r" not in out.read_bytes() and out.read_bytes().startswith(b"donor-retention")


@pytest.mark.parametrize("cmd,first", [("lybunt", "rank,donor,last_fy_cents"),
                                       ("sybunt", "rank,donor,last_fy,"),
                                       ("upgrades", "rank,donor,action,ask_cents"),
                                       ("segments", "donor,segment,r,f,m")])
def test_list_commands(capsys, cmd, first):
    assert main([cmd, EX]) == 0
    out = capsys.readouterr().out
    assert out.startswith(first) and len(out.splitlines()) > 50


@pytest.mark.parametrize("action", ACTIONS)
def test_upgrades_action_filter(capsys, action):
    assert main(["upgrades", EX, "--action", action]) == 0
    got = rows(capsys.readouterr().out)
    assert got and {r["action"] for r in got} == {action}


@pytest.mark.parametrize("segment", SEGMENTS)
def test_segments_filter(capsys, segment):
    assert main(["segments", EX, "--segment", segment]) == 0
    got = rows(capsys.readouterr().out)
    assert got and {r["segment"] for r in got} == {segment}


def test_households_flag_merges(capsys, tmp_path):
    d = [donor("A", hh="H1"), donor("B", hh="H1")]
    folder = _folder(tmp_path, d, [gift("2024-09-01", 100, "A"), gift("2024-10-01", 100, "B")])
    assert main(["lybunt", folder, "--as-of", "2026-06-30"]) == 0
    assert len(rows(capsys.readouterr().out)) == 2
    assert main(["lybunt", folder, "--households", "--as-of", "2026-06-30"]) == 0
    assert [r["donor"] for r in rows(capsys.readouterr().out)] == ["H1"]


def test_as_of_flag(capsys, tmp_path):
    folder = _folder(tmp_path, gifts=[gift("2022-09-01")])
    assert main(["check", folder, "--as-of", "2022-08-31"]) == 1
    assert rows(capsys.readouterr().out)[0]["rule"] == "DR007"


def test_bad_as_of(capsys, tmp_path):
    assert main(["report", _folder(tmp_path), "--as-of", "soon"]) == 2
    assert "--as-of" in capsys.readouterr().err


def test_folder_policy_is_used(capsys, tmp_path):
    folder = _folder(tmp_path, gifts=monthly(2026, 1, 2),
                     policy='[policy]\nas_of = "2026-06-30"\n'
                            "[recurring]\nstopped_after_missed = 9\n")
    assert main(["report", folder, "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["totals"]["monthly"]["lagging"] == 1


def test_policy_flag_beats_folder_policy(capsys, tmp_path):
    folder = _folder(tmp_path, gifts=[gift()], policy="[policy\n")
    p = tmp_path / "ok.toml"
    p.write_text("[policy]\nname = 'Mine'\n", encoding="utf-8")
    assert main(["report", folder, "--policy", str(p)]) == 0
    assert "Mine" in capsys.readouterr().out
    assert main(["report", folder]) == 2
    assert "not valid TOML" in capsys.readouterr().err


def test_missing_folder(capsys, tmp_path):
    assert main(["report", str(tmp_path / "nope")]) == 2
    assert "error: cannot read donors.csv" in capsys.readouterr().err


def test_no_gifts_and_no_as_of(capsys, tmp_path):
    folder = _folder(tmp_path, policy="[policy]\nname = 'x'\n")
    assert main(["report", folder]) == 2
    assert "no as_of date" in capsys.readouterr().err


def test_demo_inputs_only(tmp_path, capsys):
    assert main(["demo", str(tmp_path), "--inputs-only"]) == 0
    assert "wrote 5 files" in capsys.readouterr().out
    assert sorted(p.name for p in tmp_path.iterdir()) == ["campaigns.csv", "donors.csv",
                                                          "gifts.csv", "pledges.csv",
                                                          "policy.toml"]


def test_module_entry_point():
    r = subprocess.run([sys.executable, "-m", "donor_retention", "rules"], capture_output=True,
                       text=True, cwd=ROOT, check=False,
                       env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")})
    assert r.returncode == 0 and "DR012" in r.stdout
