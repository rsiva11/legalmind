"""Run shared database initialization from a source checkout."""
import os
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

if __name__ == "__main__":
    os.chdir(BACKEND)
    from app.database.initialize import main
    raise SystemExit(main())
