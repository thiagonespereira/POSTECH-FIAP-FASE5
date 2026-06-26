"""
Modulo 3 - Servico de deteccao de componentes de arquitetura

Carrega o detector treinado no Modulo 2 (models/component_detector.pt), roda a
inferencia em uma imagem de diagrama e devolve as deteccoes ja ENRIQUECIDAS com o
arquetipo de seguranca e o elemento de Data Flow Diagram (DFD) de cada componente
(via knowledge_base/class_to_archetype.json).

Essa saida e o "contrato" consumido pelo Modulo 4 (motor STRIDE) e pelo Modulo 6 (API):
    - lista de deteccoes (classe, display_name, arquetipo, dfd_element, provider, conf, bbox)
    - resumo agregado por arquetipo (o que o STRIDE precisa: cada arquetipo uma vez)
    - imagem anotada (overlay das bboxes com nomes legiveis)

Exemplos (CLI):
    # Detectar em uma imagem e salvar overlay + JSON:
    python src/modulo3_detection/detector.py --image diagrama.png --out outputs/det.png --json

    # Ajustar threshold de confianca:
    python src/modulo3_detection/detector.py --image diagrama.png --conf 0.35
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path

# Raiz do projeto: .../trabalho-final-fase5
BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = BASE_DIR / "models" / "component_detector.pt"
DEFAULT_KB = BASE_DIR / "knowledge_base" / "class_to_archetype.json"

# Fallback quando uma classe detectada nao existe no mapa de arquetipos.
UNKNOWN_ARCHETYPE = "unknown"
UNKNOWN_DFD = "process"


@dataclass
class Detection:
    """Uma deteccao individual, ja mapeada para o dominio de seguranca."""
    class_id: int
    class_name: str          # nome cru da classe do modelo (chave em class_to_archetype.json)
    display_name: str        # nome legivel (ex.: "Amazon S3")
    archetype: str           # arquetipo de seguranca (ex.: "object_storage")
    dfd_element: str         # external_entity | process | data_store | data_flow | trust_boundary
    provider: str            # aws | azure | gcp | generic
    confidence: float
    bbox: list[float]        # [x1, y1, x2, y2] em pixels


@dataclass
class ArchetypeSummary:
    """Agregacao por arquetipo - entrada do motor STRIDE (cada arquetipo uma vez)."""
    archetype: str
    dfd_element: str
    count: int
    max_confidence: float
    providers: list[str]
    display_names: list[str]


@dataclass
class DetectionResult:
    """Resultado completo da deteccao em uma imagem."""
    image_path: str | None
    image_width: int
    image_height: int
    conf_threshold: float
    detections: list[Detection] = field(default_factory=list)
    archetype_summary: list[ArchetypeSummary] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class ComponentDetector:
    """Detector de componentes de arquitetura cloud + mapeamento para arquetipos STRIDE."""

    def __init__(
        self,
        model_path: str | Path = DEFAULT_MODEL,
        kb_path: str | Path = DEFAULT_KB,
        conf: float = 0.25,
        iou: float = 0.5,
        device: str | None = None,
    ):
        self.model_path = Path(model_path)
        self.kb_path = Path(kb_path)
        self.conf = conf
        self.iou = iou
        self.device = device
        self._model = None
        self._class_map = self._load_class_map(self.kb_path)

    @staticmethod
    def _load_class_map(kb_path: Path) -> dict[str, dict]:
        if not kb_path.exists():
            raise FileNotFoundError(
                f"Mapa de arquetipos nao encontrado: {kb_path}. "
                "Verifique knowledge_base/class_to_archetype.json."
            )
        data = json.loads(kb_path.read_text(encoding="utf-8"))
        return data.get("classes", {})

    def _resolve_device(self) -> str:
        if self.device:
            return self.device
        try:
            import torch
            return "0" if torch.cuda.is_available() else "cpu"
        except ImportError:
            return "cpu"

    @property
    def model(self):
        """Carrega o modelo sob demanda (lazy) para nao pagar o custo no import."""
        if self._model is None:
            if not self.model_path.exists():
                raise FileNotFoundError(
                    f"Peso do detector nao encontrado: {self.model_path}. "
                    "Rode o Modulo 2 (train.py) primeiro."
                )
            from ultralytics import YOLO
            self._model = YOLO(str(self.model_path))
        return self._model

    def _enrich(self, class_name: str) -> dict:
        """Mapeia o nome cru da classe -> arquetipo/dfd/provider/display_name."""
        info = self._class_map.get(class_name)
        if info is None:
            return {
                "display_name": class_name,
                "archetype": UNKNOWN_ARCHETYPE,
                "dfd_element": UNKNOWN_DFD,
                "provider": "generic",
            }
        return {
            "display_name": info.get("display_name", class_name),
            "archetype": info.get("archetype", UNKNOWN_ARCHETYPE),
            "dfd_element": info.get("dfd_element", UNKNOWN_DFD),
            "provider": info.get("provider", "generic"),
        }

    def detect(self, image, conf: float | None = None, iou: float | None = None) -> DetectionResult:
        """
        Roda a deteccao em uma imagem.

        Args:
            image: caminho (str/Path), ndarray (BGR) ou imagem PIL.
            conf: override do threshold de confianca.
            iou: override do IoU do NMS.

        Returns:
            DetectionResult com deteccoes enriquecidas + resumo por arquetipo.
        """
        conf = self.conf if conf is None else conf
        iou = self.iou if iou is None else iou
        device = self._resolve_device()

        results = self.model.predict(
            source=image, conf=conf, iou=iou, device=device, verbose=False
        )
        r = results[0]
        h, w = r.orig_img.shape[:2]

        detections: list[Detection] = []
        for box in r.boxes:
            cls_id = int(box.cls[0])
            class_name = r.names[cls_id]
            meta = self._enrich(class_name)
            detections.append(
                Detection(
                    class_id=cls_id,
                    class_name=class_name,
                    display_name=meta["display_name"],
                    archetype=meta["archetype"],
                    dfd_element=meta["dfd_element"],
                    provider=meta["provider"],
                    confidence=round(float(box.conf[0]), 4),
                    bbox=[round(float(v), 1) for v in box.xyxy[0].tolist()],
                )
            )

        image_path = image if isinstance(image, (str, Path)) else None
        result = DetectionResult(
            image_path=str(image_path) if image_path else None,
            image_width=w,
            image_height=h,
            conf_threshold=conf,
            detections=detections,
            archetype_summary=self._summarize(detections),
        )
        # Guarda a imagem original (BGR) para anotacao posterior, sem reler do disco.
        self._last_orig = r.orig_img
        return result

    @staticmethod
    def _summarize(detections: list[Detection]) -> list[ArchetypeSummary]:
        """Agrupa por arquetipo: o motor STRIDE avalia cada arquetipo uma unica vez."""
        groups: dict[str, dict] = {}
        for d in detections:
            g = groups.setdefault(
                d.archetype,
                {"dfd_element": d.dfd_element, "count": 0, "max_conf": 0.0,
                 "providers": set(), "display_names": set()},
            )
            g["count"] += 1
            g["max_conf"] = max(g["max_conf"], d.confidence)
            g["providers"].add(d.provider)
            g["display_names"].add(d.display_name)

        summary = [
            ArchetypeSummary(
                archetype=arch,
                dfd_element=g["dfd_element"],
                count=g["count"],
                max_confidence=round(g["max_conf"], 4),
                providers=sorted(g["providers"]),
                display_names=sorted(g["display_names"]),
            )
            for arch, g in groups.items()
        ]
        # Ordena por contagem desc para facilitar leitura/relatorio.
        summary.sort(key=lambda s: (-s.count, s.archetype))
        return summary

    def annotate(self, result: DetectionResult, output_path: str | Path, image=None) -> Path:
        """
        Desenha as bboxes com nomes legiveis e salva a imagem anotada.

        Usa a imagem original do ultimo detect() por padrao; passe `image` para
        anotar uma imagem especifica (caminho/ndarray).
        """
        import cv2
        import numpy as np

        if image is not None:
            img = cv2.imread(str(image)) if isinstance(image, (str, Path)) else image.copy()
        elif getattr(self, "_last_orig", None) is not None:
            img = self._last_orig.copy()
        elif result.image_path:
            img = cv2.imread(result.image_path)
        else:
            raise ValueError("Sem imagem para anotar: rode detect() antes ou passe `image`.")

        # Escala a espessura da linha e a fonte com a resolucao da imagem, senao
        # bboxes de 2px ficam invisiveis em diagramas grandes (ex.: 4K de largura).
        h, w = img.shape[:2]
        scale = max(h, w) / 1000.0
        thickness = max(2, round(2 * scale))
        font_scale = max(0.5, 0.5 * scale)
        font_thickness = max(1, round(1.2 * scale))

        for d in result.detections:
            x1, y1, x2, y2 = (int(v) for v in d.bbox)
            color = _color_for(d.archetype)
            cv2.rectangle(img, (x1, y1), (x2, y2), color, thickness)
            label = f"{d.display_name} {d.confidence:.2f}"
            (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, font_thickness)
            ytop = max(0, y1 - th - baseline - 2)
            cv2.rectangle(img, (x1, ytop), (x1 + tw + 2, y1), color, -1)
            cv2.putText(
                img, label, (x1 + 1, y1 - baseline - 1),
                cv2.FONT_HERSHEY_SIMPLEX, font_scale, (255, 255, 255), font_thickness, cv2.LINE_AA,
            )

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(output_path), img)
        return output_path


def _color_for(key: str) -> tuple[int, int, int]:
    """Cor BGR deterministica por arquetipo (estavel entre execucoes)."""
    h = abs(hash(key))
    return (50 + h % 180, 50 + (h // 180) % 180, 50 + (h // 32400) % 180)


def main():
    parser = argparse.ArgumentParser(description="Deteccao de componentes de arquitetura (Modulo 3)")
    parser.add_argument("--image", required=True, help="Caminho da imagem do diagrama")
    parser.add_argument("--model", default=str(DEFAULT_MODEL), help="Peso do detector (.pt)")
    parser.add_argument("--conf", type=float, default=0.25, help="Threshold de confianca")
    parser.add_argument("--iou", type=float, default=0.5, help="IoU do NMS")
    parser.add_argument("--device", default=None, help="Device: 0, cpu... (default: auto)")
    parser.add_argument("--out", default=None, help="Salvar imagem anotada nesse caminho")
    parser.add_argument("--json", action="store_true", help="Imprimir resultado em JSON")
    args = parser.parse_args()

    detector = ComponentDetector(
        model_path=args.model, conf=args.conf, iou=args.iou, device=args.device
    )
    result = detector.detect(args.image)

    print("=" * 64)
    print(f"DETECCAO - {Path(args.image).name}")
    print("=" * 64)
    print(f"Imagem      : {result.image_width}x{result.image_height}")
    print(f"conf >= {result.conf_threshold}  | componentes detectados: {len(result.detections)}")
    print("-" * 64)
    print(f"{'arquetipo':<22}{'dfd':<16}{'qtd':>4}  {'conf':>5}  componentes")
    for s in result.archetype_summary:
        print(f"{s.archetype:<22}{s.dfd_element:<16}{s.count:>4}  {s.max_confidence:>5.2f}  "
              f"{', '.join(s.display_names)}")
    print("=" * 64)

    if args.out:
        out = detector.annotate(result, args.out)
        print(f"[OK] Imagem anotada: {out}")

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
