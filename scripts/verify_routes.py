"""Verify that every endpoint listed in docs/API_REQUIREMENTS.yaml exists in FastAPI OpenAPI."""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import app


def main() -> int:
    req_path = Path("docs/API_REQUIREMENTS.yaml")
    if not req_path.exists():
        print(f"ERROR: {req_path} not found.")
        return 1

    data = yaml.safe_load(req_path.read_text(encoding="utf-8"))
    requirements = data.get("endpoints", [])

    openapi = app.openapi()
    registered: set[tuple[str, str]] = set()
    for path, methods in openapi.get("paths", {}).items():
        for method in methods:
            if method.lower() in {"get", "post", "put", "delete", "patch"}:
                registered.add((method.upper(), path))

    missing = []
    found = 0
    for req in requirements:
        method = req["method"].upper()
        path = req["path"]
        if (method, path) in registered:
            found += 1
        else:
            missing.append((method, path))

    print(f"Required endpoints: {len(requirements)}")
    print(f"Matched in OpenAPI: {found}")
    print(f"Missing endpoints:  {len(missing)}")
    if missing:
        for m, p in missing:
            print(f"  MISSING: {m} {p}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
