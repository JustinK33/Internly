"""Writes contract/*.schema.json: `python -m ats.schema contract`."""

import json
import sys
from pathlib import Path

from ats.models import Request, Result


def schemas() -> dict[str, str]:
    return {
        "request.schema.json": json.dumps(Request.model_json_schema(), indent=2) + "\n",
        "result.schema.json": json.dumps(Result.model_json_schema(), indent=2) + "\n",
    }


def main() -> None:
    for name, text in schemas().items():
        (Path(sys.argv[1]) / name).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
