"""Copy the built dashboard into the Python package, so the wheel ships it.

    (cd dashboard && npm ci && npm run build)
    python packaging/bundle_dashboard.py
    python -m build engine
"""

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "dashboard" / "dist"
DST = ROOT / "engine" / "persona" / "dashboard"


def main() -> None:
    if not (SRC / "index.html").is_file():
        raise SystemExit("dashboard/dist is missing: run `npm run build` in dashboard/ first.")
    shutil.rmtree(DST, ignore_errors=True)
    shutil.copytree(SRC, DST)
    print(f"Copied {SRC} -> {DST}")


if __name__ == "__main__":
    main()
