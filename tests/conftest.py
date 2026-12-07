"""Suite-wide guards."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Production Sleeper delivery ledgers: tests must use tmp_path, never these files.
LEDGERS = (ROOT / "data/SleeperTrophyPosts.json", ROOT / "data/SleeperGuillotinePosts.json",
           ROOT / "data/SleeperDecidedPosts_Season.csv")


def _snapshot():
    return {path: path.read_bytes() if path.exists() else None for path in LEDGERS}


@pytest.fixture(autouse=True)
def production_ledgers_untouched():
    before = _snapshot()
    yield
    changed = [str(path.relative_to(ROOT)) for path, data in _snapshot().items() if data != before[path]]
    assert not changed, f"test created or changed production ledger(s): {changed}"
