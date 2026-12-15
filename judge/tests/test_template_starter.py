import ast
import json
from pathlib import Path


def test_all_template_sources_parse_and_bind_to_unique_files():
    root = Path(__file__).resolve().parents[2] / "backend/src/main/resources/online-templates/score-analysis/v1"
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "score-analysis"
    assert len(manifest["nodes"]) == 7
    assert len({node["file"] for node in manifest["nodes"]}) == 7
    for node in manifest["nodes"]:
        source = (root / "starter" / node["file"]).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=node["file"])
        function = node["entry"].split("(", 1)[0]
        assert any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == function
                   for n in tree.body)
    assert len(list((root / "starter").glob("*.py"))) == 7

