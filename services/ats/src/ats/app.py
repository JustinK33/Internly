"""The API. Nothing is stored: the resume arrives with the request and is gone after the answer."""

from fastapi import FastAPI
from internly_common.auth import require_token

from ats import __version__
from ats.extract import Unreadable, read
from ats.models import Request, Result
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

    return app
