"""
Validacao em diagramas reais (fora da distribuicao do dataset).

Carrega o detector UMA vez e roda em todas as imagens de uma pasta, salvando os
overlays anotados e imprimindo, por imagem, os componentes detectados (classe,
arquetipo, confianca). Serve para medir, na pratica, como o modelo generaliza
para diagramas reais desenhados com os icones oficiais dos provedores.

Uso:
    python scripts/validate_real.py --dir real_diagrams --conf 0.25 --out outputs/real_eval
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = BASE_DIR / "src"
sys.path.insert(0, str(SRC_DIR))

from modulo3_detection.detector import ComponentDetector  # noqa: E402

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def main():
    parser = argparse.ArgumentParser(description="Validacao em diagramas reais")
    parser.add_argument("--dir", default=str(BASE_DIR / "real_diagrams"))
    parser.add_argument("--out", default=str(BASE_DIR / "outputs" / "real_eval"))
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--device", default=None)
    args = parser.parse_args()

    in_dir = Path(args.dir)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    images = sorted(p for p in in_dir.iterdir() if p.suffix.lower() in IMG_EXTS)
    if not images:
        print(f"[ERRO] Nenhuma imagem em {in_dir}")
        return

    detector = ComponentDetector(conf=args.conf, device=args.device)
    print(f"[INFO] {len(images)} imagens | conf>={args.conf} | device={detector._resolve_device()}")

    overview = {}
    for img in images:
        result = detector.detect(str(img))
        overlay = out_dir / f"{img.stem}_anotado.png"
        detector.annotate(result, overlay)

        print("\n" + "=" * 70)
        print(f"{img.name}  ({result.image_width}x{result.image_height})  "
              f"-> {len(result.detections)} deteccoes")
        print("-" * 70)
        for s in result.archetype_summary:
            print(f"  {s.archetype:<20} {s.count:>2}x  conf<={s.max_confidence:.2f}  "
                  f"{', '.join(s.display_names)}")

        overview[img.name] = {
            "detections": len(result.detections),
            "by_class": sorted({d.display_name for d in result.detections}),
            "raw_classes": sorted({d.class_name for d in result.detections}),
            "overlay": str(overlay),
        }

    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(overview, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + "=" * 70)
    print(f"[OK] Overlays + summary.json em: {out_dir}")


if __name__ == "__main__":
    main()
