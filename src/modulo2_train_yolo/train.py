"""
Modulo 2 - Treino do detector de componentes (YOLO)

Treina um modelo YOLO para detectar componentes de arquitetura cloud (111 classes)
a partir do dataset preparado no Modulo 1 (data/yolo/data.yaml).

Pensado para a RTX 5060 Ti (Blackwell, 16 GB) com objetos pequenos:
modelo padrao YOLO11s e imgsz=1280. Tudo e parametrizavel via CLI.

ATENCAO (GPU Blackwell / sm_120): instale o PyTorch CUDA 12.8 antes:
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128

Exemplos:
    # 1) Verificar GPU / ambiente (nao treina):
    python src/modulo2_train_yolo/train.py --check

    # 2) Treino padrao (GPU): YOLO11s, imgsz=1280, batch automatico
    python src/modulo2_train_yolo/train.py

    # 3) Ajustes manuais:
    python src/modulo2_train_yolo/train.py --model yolo11s.pt --epochs 100 --imgsz 1280 --batch 8

    # 4) Retomar treino interrompido (precisa apontar --model pro last.pt):
    python src/modulo2_train_yolo/train.py --resume --model models/yolo_runs/component_detector/weights/last.pt
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

# Raiz do projeto: .../trabalho-final-fase5
BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DATA = BASE_DIR / "data" / "yolo" / "data.yaml"
RUNS_DIR = BASE_DIR / "models" / "yolo_runs"      # saidas do Ultralytics (pesos, curvas, etc.)
MODELS_DIR = BASE_DIR / "models"                  # peso final consolidado
OUTPUTS_DIR = BASE_DIR / "outputs" / "yolo"       # metricas em JSON
RUN_NAME = "component_detector"
FINAL_WEIGHTS = MODELS_DIR / "component_detector.pt"


def check_environment(data_yaml: Path) -> bool:
    """Imprime info de ambiente (torch/CUDA/GPU) e valida o dataset. Nao treina."""
    print("=" * 64)
    print("MODULO 2 - CHECK DE AMBIENTE")
    print("=" * 64)

    ok = True
    try:
        import torch
        print(f"PyTorch: {torch.__version__}")
        cuda = torch.cuda.is_available()
        print(f"CUDA disponivel: {cuda}")
        if cuda:
            print(f"  torch CUDA build: {torch.version.cuda}")
            print(f"  GPUs: {torch.cuda.device_count()}")
            for i in range(torch.cuda.device_count()):
                props = torch.cuda.get_device_properties(i)
                cc = f"{props.major}.{props.minor}"
                vram = props.total_memory / (1024 ** 3)
                print(f"  [{i}] {props.name} | compute capability sm_{props.major}{props.minor} ({cc}) | VRAM {vram:.1f} GB")
                if props.major >= 12:
                    print("      -> Blackwell detectada. Requer torch com CUDA 12.8+ (cu128).")
        else:
            print("  [AVISO] Sem CUDA. Treino em CPU @ imgsz=1280 e inviavel (muito lento).")
            print("  Para GPU Blackwell: pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128")
    except ImportError:
        ok = False
        print("[ERRO] PyTorch nao instalado.")

    try:
        import ultralytics
        print(f"Ultralytics: {ultralytics.__version__}")
    except ImportError:
        ok = False
        print("[ERRO] Ultralytics nao instalado (pip install ultralytics).")

    print("-" * 64)
    if not data_yaml.exists():
        ok = False
        print(f"[ERRO] data.yaml nao encontrado: {data_yaml}")
        print("       Rode o Modulo 1 primeiro (voc_to_yolo.py).")
    else:
        print(f"data.yaml: {data_yaml}")
        for split in ("train", "val", "test"):
            lst = data_yaml.parent / f"{split}.txt"
            n = sum(1 for _ in lst.open(encoding="utf-8")) if lst.exists() else 0
            flag = "" if lst.exists() and n > 0 else "  [FALTANDO]"
            print(f"  {split}.txt: {n} imagens{flag}")
            if not (lst.exists() and n > 0):
                ok = False

    print("-" * 64)
    print("RESULTADO:", "OK, pronto para treinar." if ok else "Pendencias acima precisam ser resolvidas.")
    print("=" * 64)
    return ok


def resolve_device(arg_device: str | None) -> str:
    """Resolve o device a usar: respeita --device, senao auto (cuda/cpu)."""
    if arg_device:
        return arg_device
    try:
        import torch
        return "0" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"


def train(args):
    from ultralytics import YOLO

    data_yaml = Path(args.data).resolve()
    if not data_yaml.exists():
        raise SystemExit(f"[ERRO] data.yaml nao encontrado: {data_yaml}. Rode o Modulo 1 primeiro.")

    device = resolve_device(args.device)
    is_gpu = device != "cpu"

    # Defaults sensiveis por hardware (todos sobreponiveis por CLI)
    imgsz = args.imgsz if args.imgsz else (1280 if is_gpu else 640)
    epochs = args.epochs if args.epochs else (100 if is_gpu else 20)
    if args.batch is not None:
        batch = args.batch
    else:
        # Em eGPU (Thunderbolt), evitar auto-batch: se estourar a VRAM, o Windows faz
        # fallback p/ RAM do sistema e o treino CONGELA (nao da OOM limpo). Valor fixo seguro.
        # ~1 GB base + ~1 GB por imagem @ imgsz 1280 -> batch 8 ~ 9 GB (margem p/ validacao).
        batch = 8 if is_gpu else 2

    print("=" * 64)
    print("MODULO 2 - TREINO YOLO (detector de componentes)")
    print("=" * 64)
    print(f"Modelo      : {args.model}")
    print(f"Dataset     : {data_yaml}")
    print(f"Device      : {device} ({'GPU' if is_gpu else 'CPU'})")
    print(f"imgsz       : {imgsz}")
    print(f"epochs      : {epochs}")
    print(f"batch       : {batch} {'(auto)' if batch == -1 else ''}")
    print(f"patience    : {args.patience}")
    print(f"workers     : {args.workers}")
    print(f"resume      : {args.resume}")
    if not is_gpu:
        print("[AVISO] Treinando em CPU: extremamente lento em imgsz alto. Use a GPU.")
    print("=" * 64)

    model = YOLO(args.model)

    model.train(
        data=str(data_yaml),
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        patience=args.patience,
        device=device,
        workers=args.workers,
        project=str(RUNS_DIR),
        name=RUN_NAME,
        exist_ok=True,
        resume=args.resume,
        cache=False,          # ~32 GB de imagens: nao cabe em RAM
        plots=True,
        verbose=True,
        seed=args.seed,
        # Augmentacao em tempo de execucao (o dataset ja tem augmentacao estatica;
        # mantemos transformacoes geometricas leves e mosaic para objetos pequenos)
        mosaic=1.0,
        close_mosaic=10,      # desliga mosaic nas ultimas 10 epocas (estabiliza)
    )

    # Avaliacao final no conjunto de TESTE (split honesto, sem leakage)
    print("\n" + "=" * 64)
    print("AVALIACAO NO CONJUNTO DE TESTE")
    print("=" * 64)
    metrics = model.val(data=str(data_yaml), split="test", imgsz=imgsz, device=device)
    results = {
        "mAP50": float(metrics.box.map50),
        "mAP50-95": float(metrics.box.map),
        "precision": float(metrics.box.mp),
        "recall": float(metrics.box.mr),
    }
    print(f"  mAP@50    : {results['mAP50']:.4f}")
    print(f"  mAP@50-95 : {results['mAP50-95']:.4f}")
    print(f"  Precision : {results['precision']:.4f}")
    print(f"  Recall    : {results['recall']:.4f}")

    # Consolidar peso final em models/component_detector.pt
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    best = Path(model.trainer.save_dir) / "weights" / "best.pt"
    if best.exists():
        shutil.copy(best, FINAL_WEIGHTS)
        print(f"\n[OK] Peso final: {FINAL_WEIGHTS}")

    if args.export:
        print("[INFO] Exportando ONNX...")
        model.export(format="onnx")

    # Salvar metricas + metadados
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    meta = {
        "modelo_base": args.model,
        "resume": args.resume,
        "device": device,
        "imgsz": imgsz,
        "epochs": epochs,
        "batch": batch,
        "data_yaml": str(data_yaml),
        "data_treinamento": datetime.now().isoformat(timespec="seconds"),
        "metricas_teste": results,
        "save_dir": str(model.trainer.save_dir),
    }
    (OUTPUTS_DIR / "metrics.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[OK] Metricas: {OUTPUTS_DIR / 'metrics.json'}")
    print("\n[DONE] Modulo 2 concluido.")


def main():
    parser = argparse.ArgumentParser(description="Treino do detector YOLO de componentes (Modulo 2)")
    parser.add_argument("--check", action="store_true", help="So verifica ambiente/GPU/dataset e sai (nao treina)")
    parser.add_argument("--data", type=str, default=str(DEFAULT_DATA), help="Caminho do data.yaml")
    parser.add_argument("--model", type=str, default="yolo11s.pt",
                        help="Modelo base (yolo11n/s/m/l/x.pt ou yolov8n/s/m.pt)")
    parser.add_argument("--epochs", type=int, default=None, help="Epocas (default: 100 GPU / 20 CPU)")
    parser.add_argument("--imgsz", type=int, default=None, help="Tamanho da imagem (default: 1280 GPU / 640 CPU)")
    parser.add_argument("--batch", type=int, default=None, help="Batch (default: -1 auto na GPU / 2 CPU)")
    parser.add_argument("--patience", type=int, default=20, help="Early stopping patience")
    parser.add_argument("--workers", type=int, default=8, help="Dataloader workers (reduza se travar no Windows)")
    parser.add_argument("--device", type=str, default=None, help="Device: 0, cpu, cuda... (default: auto)")
    parser.add_argument("--seed", type=int, default=42, help="Semente")
    parser.add_argument("--resume", action="store_true",
                        help="Retomar treino (use com --model apontando para weights/last.pt)")
    parser.add_argument("--export", action="store_true", help="Exportar ONNX ao final")
    args = parser.parse_args()

    if args.check:
        check_environment(Path(args.data).resolve())
        return

    train(args)


if __name__ == "__main__":
    main()
