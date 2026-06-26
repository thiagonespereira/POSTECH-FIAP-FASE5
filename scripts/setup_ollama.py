"""
Setup / verificacao do Ollama para o Modulo 5 (geracao de relatorio via LLM local).

Idempotente: cada passo verifica o estado atual e so age se necessario.
    1) Binario do Ollama instalado?      -> se nao, tenta instalar (winget no Windows)
    2) Servidor Ollama respondendo?       -> se nao, tenta iniciar `ollama serve`
    3) Modelo alvo baixado?               -> se nao, faz `ollama pull <model>`

Uso:
    python scripts/setup_ollama.py                      # usa llama3.1:8b
    python scripts/setup_ollama.py --model qwen2.5:7b   # outro modelo
    python scripts/setup_ollama.py --no-install         # nao instala o binario, so verifica/pull
    python scripts/setup_ollama.py --check              # apenas diagnostico, nao altera nada

Observacoes:
    - No Windows o Ollama e instalado via winget (Ollama.Ollama). Se o winget nao existir,
      o script imprime o link oficial (https://ollama.com/download).
    - O pull do modelo baixa alguns GB (ex.: ~4.7 GB para llama3.1:8b). Nao exige GPU para baixar.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request

DEFAULT_MODEL = "llama3.1:8b"
DEFAULT_BASE_URL = "http://localhost:11434"

# Locais de instalacao padrao do Ollama (alem do PATH). No Windows o instalador nem sempre
# atualiza o PATH da sessao atual (ainda mais com o editor/terminal abertos antes da instalacao).
_DEFAULT_DIRS = [
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama"),
    os.path.expandvars(r"%ProgramFiles%\Ollama"),
    "/usr/local/bin",
    "/opt/homebrew/bin",
]


def _ok(msg: str): print(f"[OK]   {msg}")
def _info(msg: str): print(f"[INFO] {msg}")
def _warn(msg: str): print(f"[AVISO] {msg}")
def _err(msg: str): print(f"[ERRO] {msg}")


def resolve_ollama() -> str | None:
    """Localiza o executavel do Ollama: primeiro no PATH, depois nos locais padrao."""
    found = shutil.which("ollama")
    if found:
        return found
    exe = "ollama.exe" if platform.system() == "Windows" else "ollama"
    for d in _DEFAULT_DIRS:
        candidate = os.path.join(d, exe)
        if os.path.isfile(candidate):
            return candidate
    return None


def has_ollama() -> bool:
    return resolve_ollama() is not None


def server_up(base_url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/tags", timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def list_models(base_url: str) -> list[str]:
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/tags", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [m.get("name", "") for m in data.get("models", [])]
    except Exception:
        return []


def model_present(base_url: str, model: str) -> bool:
    base = model.split(":")[0]
    return any(n == model or n.split(":")[0] == base for n in list_models(base_url))


def try_install_ollama() -> bool:
    """Instala o Ollama. Windows: winget. macOS/Linux: instrucoes."""
    system = platform.system()
    if system == "Windows":
        if shutil.which("winget") is None:
            _warn("winget nao encontrado. Instale o Ollama manualmente: https://ollama.com/download")
            return False
        _info("Instalando Ollama via winget (pode pedir confirmacao/UAC)...")
        try:
            subprocess.run(
                ["winget", "install", "--id", "Ollama.Ollama", "-e",
                 "--source", "winget", "--accept-package-agreements",
                 "--accept-source-agreements"],
                check=True,
            )
            return True
        except subprocess.CalledProcessError as e:
            _err(f"Falha no winget: {e}")
            return False
    elif system == "Darwin":
        _warn("macOS: instale via `brew install ollama` ou https://ollama.com/download")
        return False
    else:
        _warn("Linux: instale via `curl -fsSL https://ollama.com/install.sh | sh`")
        return False


def try_start_server() -> None:
    """Inicia `ollama serve` em background (best-effort)."""
    _info("Iniciando o servidor Ollama (`ollama serve`)...")
    ollama = resolve_ollama() or "ollama"
    try:
        creationflags = 0x00000008 if platform.system() == "Windows" else 0  # DETACHED_PROCESS
        subprocess.Popen(
            [ollama, "serve"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except Exception as e:
        _warn(f"Nao consegui iniciar `ollama serve` automaticamente: {e}")


def pull_model(model: str) -> bool:
    _info(f"Baixando o modelo '{model}' (pode levar alguns minutos)...")
    ollama = resolve_ollama() or "ollama"
    try:
        subprocess.run([ollama, "pull", model], check=True)
        return True
    except subprocess.CalledProcessError as e:
        _err(f"Falha no `ollama pull {model}`: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Setup/verificacao do Ollama (Modulo 5)")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Modelo a garantir (default: llama3.1:8b)")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="URL do servidor Ollama")
    parser.add_argument("--no-install", action="store_true", help="Nao instala o binario do Ollama")
    parser.add_argument("--check", action="store_true", help="Apenas diagnostica, nao altera nada")
    args = parser.parse_args()

    print("=" * 64)
    print("SETUP OLLAMA - Modulo 5")
    print("=" * 64)

    # 1) Binario
    if has_ollama():
        _ok("Ollama instalado.")
    else:
        _warn("Ollama nao encontrado no PATH.")
        if args.check or args.no_install:
            _info("Pulei a instalacao (--check/--no-install). Instale: https://ollama.com/download")
            return
        if not try_install_ollama():
            _err("Nao foi possivel instalar o Ollama automaticamente. Abortei.")
            sys.exit(1)
        if not has_ollama():
            _warn("Ollama instalado, mas ainda nao esta no PATH desta sessao.")
            _info("Feche e reabra o terminal e rode este script de novo.")
            return

    # 2) Servidor
    if server_up(args.base_url):
        _ok(f"Servidor Ollama respondendo em {args.base_url}")
    else:
        _warn("Servidor Ollama nao respondeu.")
        if args.check:
            _info("(--check) Nao tentei iniciar o servidor.")
        else:
            try_start_server()
            for _ in range(10):
                time.sleep(1.5)
                if server_up(args.base_url):
                    break
            if server_up(args.base_url):
                _ok("Servidor iniciado.")
            else:
                _warn("Servidor ainda nao respondeu. Abra o app do Ollama ou rode `ollama serve` manualmente.")
                return

    # 3) Modelo
    if model_present(args.base_url, args.model):
        _ok(f"Modelo '{args.model}' disponivel.")
    else:
        _warn(f"Modelo '{args.model}' nao encontrado.")
        if args.check:
            _info(f"(--check) Para baixar: ollama pull {args.model}")
        elif pull_model(args.model):
            _ok(f"Modelo '{args.model}' baixado.")
        else:
            sys.exit(1)

    print("-" * 64)
    print("Modelos disponiveis:", ", ".join(list_models(args.base_url)) or "(nenhum)")
    print("=" * 64)
    print("[DONE] Ambiente do Modulo 5 pronto.")


if __name__ == "__main__":
    main()
