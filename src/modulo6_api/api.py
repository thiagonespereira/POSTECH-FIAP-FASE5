"""
Modulo 6a - API FastAPI

Upload de diagrama -> deteccao + relatorio STRIDE (JSON / Markdown / HTML).

Exemplos:
    uvicorn src.modulo6_api.api:app --reload --host 0.0.0.0 --port 8000
    python -m src.modulo6_api.api
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parents[2]
SRC_DIR = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from modulo6_api.pipeline import get_pipeline  # noqa: E402

app = FastAPI(
    title="STRIDE Threat Modeling API",
    description="Detecta componentes em diagramas de arquitetura cloud e gera relatorio STRIDE.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class HealthResponse(BaseModel):
    status: str
    project: str
    base_dir: str
    model_loaded: bool
    model_path: str
    stride_kb: str
    class_map: str


class AnalyzeResponse(BaseModel):
    detection: dict
    stride_report: dict
    markdown: str
    html: str
    summary: str
    llm_used: bool
    annotated_image_base64: str | None = None


class AnalyzeOptions(BaseModel):
    conf: float = Field(0.25, ge=0.05, le=0.95)
    use_llm: bool = True
    include_image: bool = True


@app.get("/health", response_model=HealthResponse)
def health():
    """Health check — paths exclusivos de trabalho-final-fase5 (nao usa AULAS/Fase 1)."""
    pipeline = get_pipeline()
    return HealthResponse(
        status="ok",
        project="trabalho-final-fase5",
        base_dir=str(BASE_DIR),
        model_loaded=pipeline.model_ready(),
        model_path=str(pipeline.model_path),
        stride_kb=str(pipeline.stride_kb_path),
        class_map=str(pipeline.class_map_path),
    )


@app.post("/api/v1/analyze", response_model=AnalyzeResponse)
async def analyze_diagram(
    file: Annotated[UploadFile, File(description="Imagem do diagrama (PNG/JPG)")],
    conf: Annotated[float, Form()] = 0.25,
    use_llm: Annotated[bool, Form()] = True,
    include_image: Annotated[bool, Form()] = True,
):
    """Analisa um diagrama: deteccao YOLO + STRIDE + narrativa opcional."""
    pipeline = get_pipeline()
    if not pipeline.model_ready():
        raise HTTPException(
            status_code=503,
            detail=f"Modelo nao encontrado: {pipeline.model_path}. Rode o Modulo 2 primeiro.",
        )

    suffix = Path(file.filename or "upload.png").suffix or ".png"
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Arquivo vazio.")

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)

    try:
        result = pipeline.analyze(tmp_path, conf=conf, use_llm=use_llm)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erro no pipeline: {exc}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    img_b64 = pipeline.annotated_image_base64(result) if include_image else None
    return AnalyzeResponse(
        detection=result.detection,
        stride_report=result.stride_report,
        markdown=result.markdown,
        html=result.html,
        summary=result.summary_text,
        llm_used=result.llm_used,
        annotated_image_base64=img_b64,
    )


@app.post("/api/v1/analyze/markdown", response_class=PlainTextResponse)
async def analyze_markdown(
    file: Annotated[UploadFile, File()],
    conf: Annotated[float, Form()] = 0.25,
    use_llm: Annotated[bool, Form()] = True,
):
    """Retorna apenas o relatorio em Markdown."""
    resp = await analyze_diagram(file=file, conf=conf, use_llm=use_llm, include_image=False)
    return PlainTextResponse(resp.markdown, media_type="text/markdown; charset=utf-8")


@app.post("/api/v1/analyze/html", response_class=HTMLResponse)
async def analyze_html(
    file: Annotated[UploadFile, File()],
    conf: Annotated[float, Form()] = 0.25,
    use_llm: Annotated[bool, Form()] = True,
):
    """Retorna apenas o relatorio em HTML."""
    resp = await analyze_diagram(file=file, conf=conf, use_llm=use_llm, include_image=False)
    return HTMLResponse(content=resp.html)


@app.get("/")
def root():
    return JSONResponse({
        "service": "STRIDE Threat Modeling API",
        "docs": "/docs",
        "health": "/health",
        "analyze": "POST /api/v1/analyze",
    })


def main():
    import uvicorn
    uvicorn.run("modulo6_api.api:app", host="0.0.0.0", port=8000, reload=False, app_dir=str(SRC_DIR))


if __name__ == "__main__":
    main()
