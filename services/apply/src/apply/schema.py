"""Writes contract/*.schema.json: `python -m apply.schema contract`."""

import json
import sys
from pathlib import Path

from apply.models import Application, ApplyRequest


def schemas() -> dict[str, str]:
    return {
        "request.schema.json": json.dumps(ApplyRequest.model_json_schema(), indent=2) + "\n",
        "application.schema.json": json.dumps(Application.model_json_schema(), indent=2) + "\n",
    }


def main() -> None:
    for name, text in schemas().items():
        (Path(sys.argv[1]) / name).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
