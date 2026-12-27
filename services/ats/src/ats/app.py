"""The API. Nothing is stored: what arrives with a request is gone after the answer."""

import httpx2 as httpx
from fastapi import FastAPI
from internly_common.auth import require_token

from ats import __version__, posting
from ats.extract import Unreadable, read
from ats.models import Description, Link, Request, Result
from ats.score import score


def create_app(token: str | None = None) -> FastAPI:
    app = FastAPI(title="Internly ATS", version=__version__)
    if token:
        require_token(app, token)

    @app.get("/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    # Not async: reading a PDF is CPU work and must not hold up the event loop.
    @app.post("/v1/score")
    def post_score(request: Request) -> Result:
        if not request.description.strip():
            return Result(reason="This opening has no description to score against.")
        try:
            resume = read(request.filename, request.resume)
        except Unreadable as error:
            return Result(reason=str(error))
        return score(resume, request.description, request.experience)

    @app.post("/v1/description")
    async def post_description(link: Link) -> Description:
        async with httpx.AsyncClient(timeout=15) as client:
            try:
                return Description(description=await posting.description(link.url, client))
            except posting.NotFound as error:
                return Description(reason=str(error))

    return app
