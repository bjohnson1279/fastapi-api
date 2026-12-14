"""Print every HTTP route this API serves as JSON: [{"method": "GET", "path": "/api/v1/jobs/{job_id}"}].

The parent repo's CI compares this list with shared/contracts/openapi.yaml (OpenAPI drift check).
It imports the app without starting it, so no database or scheduler is touched.

    python scripts/dump_routes.py routes.json   (or no argument to print to stdout)
"""
import json
import os
import sys
import warnings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("ENABLE_BACKGROUND_JOBS", "false")
warnings.filterwarnings("ignore")

from app.main import app  # noqa: E402

HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def main() -> None:
    schema = app.openapi()
    routes = sorted(
        {
            (method.upper(), path.rstrip("/") or "/")
            for path, operations in schema["paths"].items()
            for method in operations
            if method in HTTP_METHODS
        },
        key=lambda route: (route[1], route[0]),
    )
    text = json.dumps([{"method": m, "path": p} for m, p in routes], indent=1) + "\n"
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
