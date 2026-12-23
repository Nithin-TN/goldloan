"""Write the JSON Schemas in contracts/ from the models. Run it after changing contracts.py."""

from pathlib import Path

from goldloan.contracts import SCHEMAS, schema

for name, model in SCHEMAS.items():
    path = Path("contracts") / f"{name}.schema.json"
    path.write_text(schema(model), encoding="utf-8")
    print(f"Wrote {path}")
