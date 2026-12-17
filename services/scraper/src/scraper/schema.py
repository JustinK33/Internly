"""Write contract/jobs.schema.json from the models. Run: python -m scraper.schema"""

import json
from pathlib import Path

from scraper.models import Jobs

PATH = Path(__file__).parents[2] / "contract" / "jobs.schema.json"

if __name__ == "__main__":
    PATH.write_text(json.dumps(Jobs.model_json_schema(by_alias=True), indent=2) + "\n")
