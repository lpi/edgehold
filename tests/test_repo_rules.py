"""Rules of the repository that a script can check."""
import ast
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
STDLIB_OK = {"numpy", "edgehold", "__future__"}

TRUTH = re.compile(r"\b(motion|sim|validate|data|grades|fixture)\b")


def imports(p):
    for n in ast.walk(ast.parse(p.read_text())):
        if isinstance(n, ast.Import):
            yield from (a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            m = ("." * n.level) + (n.module or "")
            yield m
            if n.level or m.split(".")[0] == "edgehold":  # "from edgehold import motion" and "from .. import sim" hide the module in the name
                yield from (f"{m}.{a.name}" for a in n.names)


def test_phone_code_imports_only_numpy():
    import sys
    for d in ("analysis", "coach"):
        for p in (ROOT / "src/edgehold" / d).rglob("*.py"):
            for i in imports(p):
                top = i.split(".")[0]
                assert not top or top in STDLIB_OK or top in sys.stdlib_module_names, f"{p}: {i} is not available on the phone"


def test_import_rule_has_no_hole(tmp_path):
    (tmp_path / "x.py").write_text("from edgehold import motion\nfrom .. import sim\nfrom ..report import Turn\nfrom .types import TurnSeg\nimport numpy as np\n")
    bad = [i for i in imports(tmp_path / "x.py") if TRUTH.search(i)]
    assert bad == ["edgehold.motion", ".. sim".replace(" ", ".")]


def test_estimators_never_see_truth():
    for d in ("analysis", "coach"):
        for p in (ROOT / "src/edgehold" / d).rglob("*.py"):
            for i in imports(p):
                assert not TRUTH.search(i), f"{p} imports {i}: truth must not reach an estimator"


def test_cores_stay_independent():
    for a, b in (("core_a", "core_b"), ("core_b", "core_a")):
        d = ROOT / "src/edgehold/sim"
        for p in [*d.glob(f"{a}*"), *d.glob(f"{a}/**/*")]:
            if p.is_file() and p.suffix in (".py", ".cpp", ".hpp", ".c", ".h"):
                assert b not in p.read_text(), f"{p} mentions {b}"


def test_criteria_text_matches_file():
    text = (ROOT / "validation/CRITERIA.md").read_text()
    for k, c in json.loads((ROOT / "validation/criteria.json").read_text()).items():
        assert f"`{k}`" in text, f"{k} is missing from CRITERIA.md"
        row = next(x for x in text.splitlines() if f"`{k}`" in x and x.startswith("|"))
        assert re.search(rf"(?<![\d.]){re.escape(format(c['limit'], 'g'))}(?![\d.]*\d)", row), f"{k}: CRITERIA.md does not state the limit {c['limit']}"
