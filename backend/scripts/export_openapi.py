"""Write docs/openapi.json and the endpoint index in docs/api.md from the live FastAPI app.

Usage: python -m scripts.export_openapi
"""
import json
from pathlib import Path

from app.main import create_app

DOCS = Path(__file__).resolve().parents[2] / "docs"
START, END = "<!-- endpoints:start -->", "<!-- endpoints:end -->"

if __name__ == "__main__":
    spec = create_app().openapi()
    (DOCS / "openapi.json").write_text(json.dumps(spec, indent=2))
    rows = ["| Method | Path | Summary | Query parameters |", "|---|---|---|---|"]
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            params = ", ".join(f"`{p['name']}`" for p in op.get("parameters", []) if p["in"] == "query")
            summary = (op.get("description") or op.get("summary") or "").split("\n")[0].strip()
            rows.append(f"| {method.upper()} | `{path}` | {summary} | {params} |")
    api = DOCS / "api.md"
    text = api.read_text()
    a, b = text.index(START) + len(START), text.index(END)
    api.write_text(text[:a] + "\n" + "\n".join(rows) + "\n" + text[b:])
    print(f"{sum(len(v) for v in spec['paths'].values())} operations written")
