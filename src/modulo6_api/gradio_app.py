"""
Modulo 6b - UI Gradio

Interface web para upload de diagrama, visualizacao de bboxes e relatorio STRIDE.

Exemplos:
    python src/modulo6_api/gradio_app.py
    python src/modulo6_api/gradio_app.py --share
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import gradio as gr  # noqa: E402

from modulo6_api.pipeline import get_pipeline  # noqa: E402


def analyze_ui(image, conf: float, use_llm: bool, progress=gr.Progress()):
    if image is None:
        return None, "Envie uma imagem de diagrama.", "", "", ""

    pipeline = get_pipeline()
    if not pipeline.model_ready():
        return None, f"Modelo nao encontrado: {pipeline.model_path}", "", "", ""

    status = "Iniciando..."

    def on_progress(value: float, message: str) -> None:
        nonlocal status
        status = message
        progress(value, desc=message)

    try:
        result = pipeline.analyze(image, conf=conf, use_llm=use_llm, on_progress=on_progress)
    except Exception as exc:
        progress(1.0, desc="Erro.")
        return None, f"Erro: {exc}", "", "", ""

    return (
        result.annotated_image_rgb,
        result.summary_text,
        result.markdown,
        result.html,
        status,
    )


def build_app() -> gr.Blocks:
    with gr.Blocks(title="STRIDE Threat Modeling") as demo:
        gr.Markdown(
            "# Threat Modeling STRIDE — Diagramas de Arquitetura Cloud\n"
            "Upload de diagrama → deteccao YOLO → ameacas STRIDE → relatorio (LLM local opcional)."
        )

        with gr.Row():
            with gr.Column(scale=1):
                image_in = gr.Image(type="numpy", label="Diagrama de arquitetura")
                conf = gr.Slider(0.05, 0.95, value=0.25, step=0.05, label="Confianca minima (YOLO)")
                use_llm = gr.Checkbox(value=True, label="Usar narrativa LLM (Ollama)")
                btn = gr.Button("Analisar", variant="primary")
                status = gr.Textbox(
                    label="Status",
                    value="Aguardando imagem...",
                    interactive=False,
                    lines=1,
                )
            with gr.Column(scale=1):
                image_out = gr.Image(label="Deteccoes (overlay)")
                summary = gr.Textbox(label="Resumo", lines=8, interactive=False)

        with gr.Tabs():
            with gr.Tab("Relatorio (Markdown)"):
                report_md = gr.Markdown()
            with gr.Tab("Relatorio (HTML)"):
                report_html = gr.HTML()

        btn.click(
            fn=analyze_ui,
            inputs=[image_in, conf, use_llm],
            outputs=[image_out, summary, report_md, report_html, status],
            show_progress="full",
        )

        gr.Markdown(
            "*Barra de progresso no topo + status por etapa. "
            "1ª analise demora ~20s (carga do YOLO); com LLM pode levar minutos.*"
        )

    return demo


def main():
    parser = argparse.ArgumentParser(description="UI Gradio — Threat Modeling STRIDE")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--share", action="store_true", help="Link publico Gradio (temporario)")
    args = parser.parse_args()

    demo = build_app()
    demo.launch(
        server_name=args.host,
        server_port=args.port,
        share=args.share,
        theme=gr.themes.Soft(primary_hue="slate"),
    )


if __name__ == "__main__":
    main()
