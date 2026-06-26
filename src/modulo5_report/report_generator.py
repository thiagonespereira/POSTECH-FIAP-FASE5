"""
Modulo 5 - Geracao da narrativa do relatorio (LLM local)

Abordagem HIBRIDA (anti-alucinacao):
    - O Modulo 4 (motor STRIDE) ja produziu, de forma DETERMINISTICA, todas as ameacas,
      vulnerabilidades, referencias e contramedidas.
    - Aqui o LLM local (via Ollama) atua APENAS como REDATOR: gera o sumario executivo, a
      visao geral de riscos e a priorizacao, com base EXCLUSIVAMENTE nos dados deterministicos.
      Ele NAO inventa ameacas/componentes.

O relatorio final = narrativa do LLM (topo) + detalhamento tecnico deterministico (Modulo 4).
Assim, mesmo que o LLM varie a redacao, os fatos do relatorio permanecem 100% corretos e
auditaveis. Se o Ollama nao estiver disponivel, o relatorio cai em modo deterministico puro.

Exportacao: Markdown, HTML e (opcional) PDF.

Exemplos (CLI):
    # Pipeline completo a partir de uma imagem (deteccao + STRIDE + narrativa):
    python src/modulo5_report/report_generator.py --image diagrama.png --md outputs/report/final.md --html outputs/report/final.html

    # A partir de uma lista de arquetipos:
    python src/modulo5_report/report_generator.py --archetypes compute,object_storage,api_gateway --md out.md

    # Escolher o modelo do Ollama:
    python src/modulo5_report/report_generator.py --image diagrama.png --model llama3.1:8b
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
SRC_DIR = Path(__file__).resolve().parents[1]

DEFAULT_MODEL = os.environ.get("LLM_MODEL", "llama3.1:8b")


def _normalize_ollama_base_url(url: str) -> str:
    """Garante URL HTTP válida. Aceita host:port (convenção do binário Ollama)."""
    url = (url or "").strip().rstrip("/")
    if not url:
        return "http://localhost:11434"
    if not url.startswith(("http://", "https://")):
        return f"http://{url}"
    return url


def resolve_ollama_base_url() -> str:
    """
    URL da API HTTP do Ollama para o cliente Python.

    - OLLAMA_BASE_URL: preferido (ex.: http://127.0.0.1:11434)
    - OLLAMA_HOST: fallback (ex.: 127.0.0.1:11434 — sem scheme, como o binário usa)
    """
    if os.environ.get("OLLAMA_BASE_URL"):
        return _normalize_ollama_base_url(os.environ["OLLAMA_BASE_URL"])
    if os.environ.get("OLLAMA_HOST"):
        return _normalize_ollama_base_url(os.environ["OLLAMA_HOST"])
    return "http://localhost:11434"


DEFAULT_BASE_URL = resolve_ollama_base_url()

PROMPT_TEMPLATE = """Voce e um especialista senior em seguranca da informacao e threat modeling (metodologia STRIDE).
Escreva, em PORTUGUES do Brasil, a parte NARRATIVA de um relatorio de modelagem de ameacas.

REGRAS OBRIGATORIAS:
- Baseie-se EXCLUSIVAMENTE nos dados fornecidos abaixo. NAO invente ameacas, componentes,
  CVEs/CWEs ou contramedidas que nao estejam nos dados.
- Voce pode resumir, priorizar, agrupar e contextualizar os riscos.
- Nao reproduza a lista completa de ameacas (ela ja consta no detalhamento tecnico); foque em
  visao executiva e priorizacao.
- Tom tecnico, objetivo e profissional. Sem saudacoes ou despedidas.

Escreva EXATAMENTE estas secoes em Markdown:

## Sumario Executivo
(3 a 6 frases: o que e o sistema analisado em termos de componentes/arquetipos, o panorama
geral de risco e os numeros principais.)

## Principais Riscos e Priorizacao
(Liste e explique os riscos de prioridade ALTA primeiro, relacionando-os aos componentes
afetados e ao impacto. Agrupe por tema quando fizer sentido.)

## Recomendacoes Gerais
(5 a 8 recomendacoes transversais e acionaveis, derivadas das contramedidas dos dados.)

DADOS DO MODELO DE AMEACAS (deterministico):
{context}
"""


class ReportNarrator:
    """Redige a narrativa do relatorio STRIDE usando um LLM local (Ollama)."""

    def __init__(self, model: str = DEFAULT_MODEL, base_url: str | None = None,
                 temperature: float = 0.2):
        self.model = model
        self.base_url = _normalize_ollama_base_url(base_url or resolve_ollama_base_url())
        self.temperature = temperature
        self._llm = None

    @property
    def llm(self):
        """Instancia o ChatOllama sob demanda (lazy)."""
        if self._llm is None:
            from langchain_ollama import ChatOllama
            self._llm = ChatOllama(
                model=self.model, base_url=self.base_url, temperature=self.temperature
            )
        return self._llm

    def is_available(self) -> bool:
        """Verifica se o servidor Ollama responde e se o modelo esta disponivel."""
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/tags", timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            names = [m.get("name", "") for m in data.get("models", [])]
            base = self.model.split(":")[0]
            return any(n == self.model or n.split(":")[0] == base for n in names)
        except Exception:
            return False

    @staticmethod
    def _build_context(report) -> str:
        """Monta um contexto textual compacto a partir do ThreatModelReport (dataclass ou dict)."""
        r = report.to_dict() if hasattr(report, "to_dict") else report
        s = r["summary"]
        lines: list[str] = []
        lines.append(
            f"Resumo: {s['total_components']} componentes, {s['total_threats']} ameacas "
            f"(prioridade Alta {s['threats_by_priority'].get('Alta', 0)}, "
            f"Media {s['threats_by_priority'].get('Media', 0)}, "
            f"Baixa {s['threats_by_priority'].get('Baixa', 0)})."
        )
        if s.get("threats_by_stride"):
            lines.append("Distribuicao STRIDE: "
                         + ", ".join(f"{k}={v}" for k, v in s["threats_by_stride"].items()))
        if s.get("owasp_categories"):
            lines.append("OWASP referenciadas: " + ", ".join(s["owasp_categories"]))
        lines.append("")
        lines.append("COMPONENTES E AMEACAS:")
        for c in r["components"]:
            provs = f", {', '.join(c['providers'])}" if c.get("providers") else ""
            lines.append(f"- {c['name']} [{c['archetype']}, {c['dfd_element']}{provs}] "
                         f"({c['instance_count']} instancia(s))")
            for t in c["threats"]:
                lines.append(f"   * [{t['stride']}|{t['priority']}] {t['threat']}")
        return "\n".join(lines)

    def generate_narrative(self, report) -> str:
        """Gera a narrativa (sumario executivo + priorizacao + recomendacoes) via LLM."""
        prompt = PROMPT_TEMPLATE.format(context=self._build_context(report))
        resp = self.llm.invoke(prompt)
        return resp.content if hasattr(resp, "content") else str(resp)


def build_full_markdown(narrative: str | None, detail_markdown: str) -> str:
    """Combina a narrativa do LLM (topo) com o detalhamento deterministico (Modulo 4)."""
    parts: list[str] = []
    if narrative:
        parts.append(narrative.strip())
        parts.append("\n\n---\n")
        parts.append("# Detalhamento Tecnico (gerado de forma deterministica)\n")
    parts.append(detail_markdown)
    return "\n".join(parts)


def markdown_to_html(md_text: str, title: str = "Relatorio de Threat Modeling (STRIDE)") -> str:
    """Converte Markdown -> HTML estilizado (imprimivel como PDF pelo navegador)."""
    import markdown as md
    body = md.markdown(md_text, extensions=["tables", "fenced_code", "toc"])
    css = """
    body { font-family: -apple-system, Segoe UI, Roboto, Arial, sans-serif; max-width: 900px;
           margin: 2rem auto; padding: 0 1rem; color: #1a1a1a; line-height: 1.55; }
    h1 { border-bottom: 3px solid #2c3e50; padding-bottom: .3rem; }
    h2 { color: #2c3e50; border-bottom: 1px solid #ddd; padding-bottom: .2rem; margin-top: 2rem; }
    h3 { color: #34495e; }
    code { background: #f4f4f4; padding: .1rem .3rem; border-radius: 3px; }
    table { border-collapse: collapse; width: 100%; margin: 1rem 0; }
    th, td { border: 1px solid #ccc; padding: .4rem .6rem; text-align: left; }
    th { background: #2c3e50; color: #fff; }
    a { color: #2563eb; word-break: break-all; }
    """
    return (f"<!doctype html><html lang='pt-br'><head><meta charset='utf-8'>"
            f"<title>{title}</title><style>{css}</style></head><body>{body}</body></html>")


def html_to_pdf(html_text: str, output_path: Path) -> bool:
    """Gera PDF a partir do HTML (best-effort, usa xhtml2pdf se instalado)."""
    try:
        from xhtml2pdf import pisa
    except ImportError:
        return False
    with open(output_path, "wb") as f:
        pisa.CreatePDF(html_text, dest=f)
    return True


def _run_engine(args):
    """Roda Modulo 3 (se imagem) + Modulo 4 e devolve (report, engine, detail_markdown)."""
    sys.path.insert(0, str(SRC_DIR))  # garante src/ no path para importar os modulos
    from modulo4_stride_engine.stride_engine import StrideEngine

    engine = StrideEngine(kb_path=args.kb)
    if args.image:
        from modulo3_detection.detector import ComponentDetector
        detector = ComponentDetector(conf=args.conf)
        detection = detector.detect(args.image)
        report = engine.analyze(detection)
    else:
        archetypes = [a.strip() for a in args.archetypes.split(",") if a.strip()]
        report = engine.analyze(archetypes)
    return report, engine, engine.to_markdown(report)


def main():
    parser = argparse.ArgumentParser(description="Geracao de relatorio STRIDE narrado por LLM (Modulo 5)")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--image", help="Imagem do diagrama (pipeline completo)")
    src.add_argument("--archetypes", help="Lista de arquetipos separados por virgula")
    parser.add_argument("--kb", default=str(BASE_DIR / "knowledge_base" / "stride_kb.json"))
    parser.add_argument("--conf", type=float, default=0.25, help="Threshold de confianca (modo --image)")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Modelo do Ollama (ex.: llama3.1:8b)")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="URL do Ollama")
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--no-llm", action="store_true", help="Pular o LLM (relatorio deterministico puro)")
    parser.add_argument("--md", default=None, help="Salvar relatorio Markdown")
    parser.add_argument("--html", default=None, help="Salvar relatorio HTML")
    parser.add_argument("--pdf", default=None, help="Salvar relatorio PDF (requer xhtml2pdf)")
    parser.add_argument("--json", dest="json_out", default=None, help="Salvar o modelo STRIDE estruturado (JSON)")
    args = parser.parse_args()

    report, engine, detail_md = _run_engine(args)

    narrative = None
    if not args.no_llm:
        narrator = ReportNarrator(model=args.model, base_url=args.base_url, temperature=args.temperature)
        if narrator.is_available():
            print(f"[INFO] Gerando narrativa com '{args.model}' via Ollama...")
            try:
                narrative = narrator.generate_narrative(report)
                print("[OK] Narrativa gerada.")
            except Exception as e:
                print(f"[AVISO] Falha ao gerar narrativa ({e}). Usando relatorio deterministico.")
        else:
            print(f"[AVISO] Ollama indisponivel ou modelo '{args.model}' nao baixado.")
            print("        Rode: python scripts/setup_ollama.py  (ou use --no-llm)")
            print("        Gerando relatorio deterministico (sem narrativa).")

    full_md = build_full_markdown(narrative, detail_md)

    if args.md:
        p = Path(args.md); p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(full_md, encoding="utf-8")
        print(f"[OK] Markdown: {p}")
    if args.html or args.pdf:
        html = markdown_to_html(full_md)
        if args.html:
            p = Path(args.html); p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(html, encoding="utf-8")
            print(f"[OK] HTML: {p}")
        if args.pdf:
            p = Path(args.pdf); p.parent.mkdir(parents=True, exist_ok=True)
            if html_to_pdf(html, p):
                print(f"[OK] PDF: {p}")
            else:
                print("[AVISO] PDF requer 'xhtml2pdf' (pip install xhtml2pdf). HTML pode ser impresso como PDF.")
    if args.json_out:
        p = Path(args.json_out); p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[OK] JSON: {p}")

    if not any([args.md, args.html, args.pdf, args.json_out]):
        print("\n" + full_md)


if __name__ == "__main__":
    main()
