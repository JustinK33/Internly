"""How the Internly app runs the service, see `internly_common.launch`."""

import sys
from collections.abc import Callable

from fastapi import FastAPI
from internly_common import launch

from ats import __version__
from ats.app import create_app


def _setup() -> tuple[None, Callable[[str], FastAPI]]:
    return None, lambda token: create_app(token)


def main() -> int:
    return launch.run("ats", __version__, _setup)


if __name__ == "__main__":
    sys.exit(main())
