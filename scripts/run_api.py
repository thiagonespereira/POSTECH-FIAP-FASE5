"""Inicia a API FastAPI (Modulo 6a) — projeto trabalho-final-fase5 ONLY."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "src"))

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "modulo6_api.api:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        app_dir=str(ROOT / "src"),
    )
