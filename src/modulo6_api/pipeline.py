"""
Modulo 6 - Pipeline compartilhado (Deteccao + STRIDE + Relatorio)

Orquestra os Modulos 3, 4 e 5 em uma unica chamada reutilizada pela API FastAPI
e pela UI Gradio.
"""

from __future__ import annotations

import base64
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parents[2]
SRC_DIR = Path(__file__).resolve().parents[1]

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from modulo3_detection.detector import ComponentDetector  # noqa: E402
from modulo4_stride_engine.stride_engine import StrideEngine  # noqa: E402
from modulo5_report.report_generator import (  # noqa: E402
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    ReportNarrator,
    build_full_markdown,
    markdown_to_html,
    resolve_ollama_base_url,
)


@dataclass
class AnalyzeResult:
    """Resultado completo do pipeline para API/UI."""
    detection: dict
    stride_report: dict
    markdown: str
    html: str
    summary_text: str
    llm_used: bool
    annotated_image_rgb: np.ndarray | None


ProgressCallback = Callable[[float, str], None]


def _report_progress(callback: ProgressCallback | None, value: float, message: str) -> None:
    if callback is not None:
        callback(value, message)


class ThreatModelingPipeline:
    """Servico singleton-friendly: carrega modelos sob demanda (lazy)."""

    def __init__(
        self,
        model_path: str | Path | None = None,
        stride_kb_path: str | Path | None = None,
        class_map_path: str | Path | None = None,
        device: str | None = None,
        llm_model: str = DEFAULT_MODEL,
        ollama_base_url: str = DEFAULT_BASE_URL,
    ):
        self.model_path = Path(model_path or BASE_DIR / "models" / "component_detector.pt")
        self.stride_kb_path = Path(stride_kb_path or BASE_DIR / "knowledge_base" / "stride_kb.json")
        self.class_map_path = Path(class_map_path or BASE_DIR / "knowledge_base" / "class_to_archetype.json")
        self.device = device
        self.llm_model = llm_model
        self.ollama_base_url = ollama_base_url
        self._detector: ComponentDetector | None = None
        self._stride_engine: StrideEngine | None = None

    @property
    def detector(self) -> ComponentDetector:
        if self._detector is None:
            self._detector = ComponentDetector(
                model_path=self.model_path,
                kb_path=self.class_map_path,
                device=self.device,
            )
        return self._detector

    @property
    def stride_engine(self) -> StrideEngine:
        if self._stride_engine is None:
            self._stride_engine = StrideEngine(kb_path=self.stride_kb_path)
        return self._stride_engine

    def model_ready(self) -> bool:
        return self.model_path.exists()

    def analyze(
        self,
        image,
        conf: float = 0.25,
        use_llm: bool = True,
        on_progress: ProgressCallback | None = None,
    ) -> AnalyzeResult:
        """
        Executa deteccao -> STRIDE -> narrativa (opcional) -> imagem anotada.

        Args:
            image: caminho, ndarray (BGR/RGB) ou PIL Image.
            conf: threshold de confianca YOLO.
            use_llm: tenta narrativa via Ollama; fallback deterministico se indisponivel.
            on_progress: callback opcional (0.0–1.0, mensagem) para UI Gradio.
        """
        _report_progress(on_progress, 0.05, "Preparando pipeline...")
        _report_progress(on_progress, 0.10, "Carregando detector YOLO (1ª vez pode demorar)...")
        _ = self.detector

        _report_progress(on_progress, 0.25, "Detectando componentes na imagem...")
        detection_result = self.detector.detect(image, conf=conf)

        _report_progress(on_progress, 0.50, "Gerando modelo de ameacas STRIDE...")
        stride_report = self.stride_engine.analyze(detection_result)
        detail_md = self.stride_engine.to_markdown(stride_report)

        narrative = None
        llm_used = False
        if use_llm:
            _report_progress(on_progress, 0.65, "Verificando Ollama...")
            narrator = ReportNarrator(
                model=self.llm_model,
                base_url=resolve_ollama_base_url(),
            )
            if narrator.is_available():
                _report_progress(on_progress, 0.70, "Gerando narrativa com LLM (pode demorar)...")
                try:
                    narrative = narrator.generate_narrative(stride_report)
                    llm_used = True
                except Exception:
                    _report_progress(on_progress, 0.85, "Falha no LLM — relatorio deterministico.")
            else:
                _report_progress(on_progress, 0.75, "Ollama indisponivel — relatorio deterministico.")
        else:
            _report_progress(on_progress, 0.75, "Montando relatorio deterministico...")

        _report_progress(on_progress, 0.88, "Formatando relatorio...")
        full_md = build_full_markdown(narrative, detail_md)
        html = markdown_to_html(full_md)
        summary_text = _format_summary(detection_result, stride_report, llm_used)

        _report_progress(on_progress, 0.94, "Desenhando overlay das deteccoes...")
        annotated_rgb = _build_annotated_image(self.detector, detection_result, image)

        _report_progress(on_progress, 1.0, "Concluido.")
        return AnalyzeResult(
            detection=detection_result.to_dict(),
            stride_report=stride_report.to_dict(),
            markdown=full_md,
            html=html,
            summary_text=summary_text,
            llm_used=llm_used,
            annotated_image_rgb=annotated_rgb,
        )

    def annotated_image_base64(self, result: AnalyzeResult) -> str | None:
        if result.annotated_image_rgb is None:
            return None
        bgr = cv2.cvtColor(result.annotated_image_rgb, cv2.COLOR_RGB2BGR)
        ok, buf = cv2.imencode(".png", bgr)
        if not ok:
            return None
        return base64.b64encode(buf.tobytes()).decode("ascii")


def _format_summary(detection_result, stride_report, llm_used: bool) -> str:
    s = stride_report.summary
    lines = [
        f"Deteccoes: {len(detection_result.detections)} componente(s)",
        f"Arquetipos STRIDE: {s['total_components']}",
        f"Ameacas: {s['total_threats']}",
        f"Prioridade — Alta: {s['threats_by_priority'].get('Alta', 0)} | "
        f"Media: {s['threats_by_priority'].get('Media', 0)} | "
        f"Baixa: {s['threats_by_priority'].get('Baixa', 0)}",
        f"Narrativa LLM: {'sim' if llm_used else 'nao (modo deterministico)'}",
    ]
    if detection_result.archetype_summary:
        lines.append("")
        lines.append("Componentes detectados:")
        for item in detection_result.archetype_summary:
            names = ", ".join(item.display_names)
            lines.append(
                f"  • {item.archetype} ({item.count}x, conf max {item.max_confidence:.2f}) — {names}"
            )
    return "\n".join(lines)


def _build_annotated_image(detector: ComponentDetector, detection_result, image) -> np.ndarray | None:
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        detector.annotate(detection_result, tmp_path, image=image)
        bgr = cv2.imread(str(tmp_path))
        if bgr is None:
            return None
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    finally:
        tmp_path.unlink(missing_ok=True)


_pipeline: ThreatModelingPipeline | None = None


def get_pipeline(**kwargs) -> ThreatModelingPipeline:
    """Retorna instancia compartilhada do pipeline (lazy singleton)."""
    global _pipeline
    if _pipeline is None:
        _pipeline = ThreatModelingPipeline(**kwargs)
    return _pipeline
