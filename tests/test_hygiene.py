"""Repo hygiene: no em dash, no local paths, synthetic-looking data, money in integer cents,
packaging metadata that matches this domain, and no text left over from other projects."""

import csv
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "build", "dist", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv"}
TEXT_EXT = {".py", ".md", ".toml", ".csv", ".json", ".txt", ".html", ".yml", ".yaml", ".cfg",
            ".gitignore", ".gitattributes", ""}
EM_DASH = chr(0x2014)
LOCAL_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Built from pieces so the words never appear in the repository as written.
SKELETON = ("attend" + "ance", "absen" + "ce", "absen" + "t", "scho" + "ol", "stu" + "dent",
            "phar" + "m", "diver" + "sion", "supply" + "_par", "supply" + "-par", "AT0" + "01",
            "PD0" + "01", "SP0" + "01", "cabi" + "net", "witn" + "ess", "enroll" + "ment",
            "tru" + "ancy", "k-" + "12")
# Labels for people that a donor report should never use.
UNKIND = ("dead" + "beat", "cheap" + "skate", "sting" + "y", "free" + "loader", "tight" + "wad",
          "whal" + "e", "deserter")


def text_files():
    out = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS or part.endswith(".egg-info")
                                  for part in p.relative_to(ROOT).parts):
            continue
        if p.suffix in TEXT_EXT or p.name in {"LICENSE", ".gitignore", ".gitattributes"}:
            out.append(p)
    return sorted(out)


FILES = text_files()
PUBLIC = [p for p in FILES
          if p.relative_to(ROOT).parts[0] in ("docs", "examples") or p.name == "README.md"]
SRC = sorted((ROOT / "src" / "donor_retention").glob("*.py"))
WORDING = [ROOT / "README.md", *[p for p in PUBLIC if p.suffix in (".html", ".txt", ".json",
                                                                    ".toml")], *SRC]


def ids(p):
    return p.relative_to(ROOT).as_posix()


def test_found_text_files():
    names = {p.name for p in FILES}
    assert {"README.md", "pyproject.toml", "LICENSE", "ci.yml", "donors.csv", "gifts.csv",
            "pledges.csv", "campaigns.csv", "policy.toml", "findings.csv", "lybunt.csv",
            "sybunt.csv", "upgrades.csv", "segments.csv", "report.html", "report.json",
            "report.txt", "example-report.html", ".gitattributes"} <= names


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_no_em_dash(path):
    assert EM_DASH not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_unix_line_endings(path):
    assert b"\r" not in path.read_bytes()


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_no_email_addresses(path):
    assert not EMAIL.search(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", PUBLIC + SRC, ids=ids)
def test_no_local_paths(path):
    assert not LOCAL_PATH.search(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_no_leftover_text_from_other_projects(path):
    text = path.read_text(encoding="utf-8").lower()
    for word in SKELETON:
        assert word.lower() not in text, word


def test_leftover_check_sees_the_words_it_looks_for():
    assert all(w.lower() in " ".join(SKELETON).lower() for w in ("attend" + "ance",
                                                                 "phar" + "m"))


def test_local_path_regex_works():
    assert LOCAL_PATH.search("C:" + chr(92) + "x") and LOCAL_PATH.search("d:/x")
    assert LOCAL_PATH.search("/" + "home" + "/x")
    assert not LOCAL_PATH.search("https://github.com/chasebuilds/donor-retention")
    assert not LOCAL_PATH.search("DR003: refund of an unknown gift")


def test_email_regex_works():
    assert EMAIL.search("someone" + "@" + "example.org")
    assert not EMAIL.search("D00123+D00456")


@pytest.mark.parametrize("path", WORDING, ids=ids)
def test_no_unkind_labels_for_donors(path):
    text = path.read_text(encoding="utf-8").lower()
    for word in UNKIND:
        assert not re.search(rf"\b{word}", text), word


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_no_builtin_hash_or_global_seed(path):
    text = path.read_text(encoding="utf-8")
    assert "hash" + "(" not in text and "random.seed(" not in text


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_stdlib_only_imports(path):
    allowed = set(sys.stdlib_module_names) | {"donor_retention", "__future__"}
    for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", path.read_text(
            encoding="utf-8"), re.M):
        assert m.group(1) in allowed, m.group(1)


@pytest.mark.parametrize("path", [p for p in SRC if p.name not in ("__init__.py", "__main__.py",
                                                                  "_style.py")],
                         ids=lambda p: p.name)
def test_source_is_typed_with_future_annotations(path):
    assert "from __future__ import annotations" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_has_a_docstring_or_is_tiny(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith('"""') or len(text) < 100


@pytest.mark.parametrize("path", [p for p in SRC if p.name not in ("html_report.py", "demo.py")],
                         ids=lambda p: p.name)
def test_no_float_conversion_in_logic(path):
    """Money is integer cents and rates are fractions; floats appear only to place SVG marks
    (html_report.py) and in the generator's random draws (demo.py)."""
    text = path.read_text(encoding="utf-8")
    assert "float(" not in text and "import math" not in text


def test_generator_uses_an_explicit_seeded_random_and_no_clock():
    text = (ROOT / "src" / "donor_retention" / "demo.py").read_text(encoding="utf-8")
    assert "random.Random(seed)" in text
    for s in ("import time", "datetime.now", "today(", "import math", "gauss(", "expovariate"):
        assert s not in text, s


def test_outputs_are_written_with_lf():
    for name in ("demo.py", "cli.py"):
        text = (ROOT / "src" / "donor_retention" / name).read_text(encoding="utf-8")
        assert 'newline="\\n"' in text


def test_gitattributes_pins_lf():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    for s in ("* text=auto eol=lf", "*.csv text eol=lf", "*.html text eol=lf", "*.png binary"):
        assert s in text, s


def _rows(name):
    with (ROOT / "examples" / "demo" / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.mark.parametrize("name,col,pattern", [
    ("donors.csv", "donor_id", r"D\d{5}"), ("gifts.csv", "donor_id", r"D\d{5}"),
    ("pledges.csv", "donor_id", r"D\d{5}"), ("donors.csv", "household_id", r"(H\d{5})?"),
    ("lybunt.csv", "donor", r"D\d{5}"), ("upgrades.csv", "donor", r"D\d{5}"),
    ("segments.csv", "donor", r"D\d{5}")])
def test_demo_people_are_ids_only(name, col, pattern):
    rows = _rows(name) if name.endswith(("donors.csv", "gifts.csv", "pledges.csv")) else \
        _rows("out/" + name)
    assert rows and all(re.fullmatch(pattern, r[col]) for r in rows)


def test_demo_campaigns_are_generic():
    for r in _rows("campaigns.csv"):
        assert re.fullmatch(r"FY\d{2}-[A-Z]+|[A-Z]+(-[A-Z]+)?", r["campaign"]), r["campaign"]


@pytest.mark.parametrize("name", ["donors.csv", "gifts.csv", "pledges.csv", "campaigns.csv"])
def test_demo_has_no_identifying_columns(name):
    head = (ROOT / "examples" / "demo" / name).read_text(encoding="utf-8").splitlines()[0]
    cols = head.lower().split(",")
    for word in ("name", "dob", "birth", "address", "street", "zip", "phone", "email", "ssn",
                 "tax_id", "card", "account", "race", "ethnic", "gender", "employer"):
        assert not any(word in c for c in cols), (name, word)


@pytest.mark.parametrize("name,cols", [
    ("gifts.csv", ("amount_cents",)), ("pledges.csv", ("amount_cents",)),
    ("out/lybunt.csv", ("last_fy_cents", "last_gift_cents", "lifetime_cents", "largest_cents")),
    ("out/sybunt.csv", ("last_fy_cents", "last_gift_cents", "lifetime_cents")),
    ("out/upgrades.csv", ("ask_cents", "last_gift_cents", "largest_cents")),
    ("out/segments.csv", ("window_cents",))])
def test_money_columns_are_integer_cents(name, cols):
    rows = _rows(name)
    assert rows and set(cols) <= set(rows[0])
    for r in rows:
        for c in cols:
            assert r[c] == "" or re.fullmatch(r"-?\d+", r[c]), (name, c, r[c])


def test_readme_says_synthetic_plainly():
    text = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert "All data in this repository is synthetic" in text
    for s in ("no real donor, nonprofit or platform", "modeled on common "
              "fundraising-effectiveness metrics", "not financial, tax or legal advice",
              "not a CRM"):
        assert s.lower() in text.lower(), s


@pytest.fixture(scope="module")
def pyproject():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_pyproject_script_and_python(pyproject):
    assert pyproject["project"]["scripts"]["donor-retention"] == "donor_retention.cli:main"
    assert pyproject["project"]["requires-python"] == ">=3.11"
    assert pyproject["project"]["dependencies"] == []
    assert pyproject["build-system"]["build-backend"] == "setuptools.build_meta"


def test_pyproject_identity_matches_this_domain(pyproject):
    proj = pyproject["project"]
    assert proj["authors"] == [{"name": "chasebuilds"}] and proj["name"] == "donor-retention"
    assert proj["urls"]["Homepage"] == "https://github.com/chasebuilds/donor-retention"
    about = " ".join([proj["description"], *proj["keywords"]]).lower()
    for w in ("donor", "retention", "lybunt", "sybunt", "rfm", "nonprofit", "synthetic",
              "fiscal-year", "recurring", "not financial, tax or legal advice"):
        assert w in about, w
    for w in ("attend" + "ance", "chronic", "k-" + "12", "scho" + "ol", "phar" + "macy",
              "cabi" + "net", "par-level", "hospital", "inventory"):
        assert w not in about, w


def test_pyproject_keywords(pyproject):
    kw = pyproject["project"]["keywords"]
    assert {"nonprofit", "fundraising", "donor-retention", "lybunt", "sybunt", "rfm"} <= set(kw)


def test_pytest_and_ruff_config(pyproject):
    assert pyproject["tool"]["pytest"]["ini_options"]["pythonpath"] == ["src"]
    assert {"build", "dist"} <= set(pyproject["tool"]["ruff"]["extend-exclude"])


def test_license_text():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License") and "Copyright (c) 2026 chasebuilds" in text


def test_ci_workflow():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for s in ("ubuntu-latest", "windows-latest", '"3.11"', '"3.14"', "actions/checkout@v7",
              "actions/setup-python@v7", "contents: read", "ruff check .", "pytest"):
        assert s in ci, s


def test_gitignore_covers_caches():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for s in (".venv/", "__pycache__/", ".pytest_cache/", ".ruff_cache/", "*.egg-info/"):
        assert s in text


def test_version_matches(pyproject):
    from donor_retention import __version__

    assert pyproject["project"]["version"] == __version__


def test_all_source_modules_present():
    assert {p.name for p in SRC} == {
        "__init__.py", "__main__.py", "_style.py", "analysis.py", "cli.py", "dates.py",
        "demo.py", "html_report.py", "loader.py", "model.py", "policy.py", "reports.py",
        "rules.py", "stats.py"}


def test_readme_urls_are_allowlisted():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for url in re.findall(r"https?://[^\s)\]>\"'`]+", text):
        assert url.startswith(("https://github.com/chasebuilds/", "https://img.shields.io/",
                               "https://chasebuilds.github.io/")), url


@pytest.mark.parametrize("path", PUBLIC, ids=ids)
def test_public_file_urls_are_allowlisted(path):
    for url in re.findall(r"https?://[^\s)\]>\"'`<]+", path.read_text(encoding="utf-8")):
        assert url.startswith(("https://github.com/chasebuilds/", "https://img.shields.io/",
                               "https://chasebuilds.github.io/", "http://www.w3.org/2000/svg"
                               )), url


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_no_long_hex_or_base64_blobs(path):
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".html":
        text = re.sub(r"#[0-9a-fA-F]{3,8}", "", text)
    assert not re.search(r"\b[0-9a-fA-F]{32,}\b", text)
    assert not re.search(r"[A-Za-z0-9+/]{40,}={0,2}", text.replace("-", " ").replace("_", " "))
