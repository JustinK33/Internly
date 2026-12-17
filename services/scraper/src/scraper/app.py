from fastapi import FastAPI

from scraper import __version__
from scraper.models import Health, Jobs

app = FastAPI(title="Internly scraper", version=__version__)


@app.get("/v1/health")
def health() -> Health:
    return Health(version=__version__)


@app.get("/v1/jobs")
def jobs() -> Jobs:
    # Phase 1 stub: no sources yet. See docs/scraper-service/roadmap.md.
    return Jobs()
