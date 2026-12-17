import hashlib
import importlib.util
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[3] / "Scripts" / "make_lock.py"
LOCK = Path(__file__).parents[1] / "requirements.lock"


def test_the_lock_lists_every_wheel_with_the_hash_of_its_bytes(tmp_path: Path) -> None:
    (tmp_path / "Some_Pkg-1.2.3-py3-none-any.whl").write_bytes(b"first")
    (tmp_path / "other-0.9-cp313-cp313-macosx_11_0_arm64.whl").write_bytes(b"second")
    (tmp_path / "notes.txt").write_bytes(b"ignored")
    out = subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path)], capture_output=True, text=True, check=True
    ).stdout
    first, second = hashlib.sha256(b"first").hexdigest(), hashlib.sha256(b"second").hexdigest()
    assert "other==0.9 \\\n    --hash=sha256:" + second in out
    assert "some-pkg==1.2.3 \\\n    --hash=sha256:" + first in out  # names are normalized
    assert out.index("other==") < out.index("some-pkg==")  # stable order
    assert "notes" not in out


def test_the_committed_lock_pins_everything_with_a_hash_and_nothing_for_development() -> None:
    lines = [line for line in LOCK.read_text().splitlines() if not line.startswith("#")]
    pins = [line for line in lines if "==" in line]
    assert len(pins) >= 10
    assert all(line.endswith("\\") for line in pins)
    assert sum("--hash=sha256:" in line for line in lines) == len(pins)
    names = {line.split("==")[0] for line in pins}
    assert {"fastapi", "uvicorn", "httpx2", "pydantic-core"} <= names
    assert not names & {"pytest", "ruff", "mypy", "pip", "setuptools"}
    assert importlib.util.find_spec("scraper") is not None
