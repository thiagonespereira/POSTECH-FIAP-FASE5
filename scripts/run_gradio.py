"""Inicia a UI Gradio (Modulo 6b) — projeto trabalho-final-fase5 ONLY."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
app = ROOT / "src" / "modulo6_api" / "gradio_app.py"

if __name__ == "__main__":
    subprocess.run([sys.executable, str(app), *sys.argv[1:]], check=True, cwd=ROOT)
