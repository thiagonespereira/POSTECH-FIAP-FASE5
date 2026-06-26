"""
Modulo 4 - Motor STRIDE deterministico

Recebe os componentes detectados pelo Modulo 3 (consolidados em arquetipos de seguranca)
e produz, de forma 100% deterministica (sem LLM), o modelo de ameacas STRIDE: para cada
arquetipo presente no diagrama, lista as ameacas aplicaveis com vulnerabilidade tipica,
referencias (CWE / OWASP Top 10 / doc oficial) e contramedidas, a partir da base de
conhecimento curada em knowledge_base/stride_kb.json.

Esta saida estruturada e:
    - o "cerebro factual" do relatorio (o Modulo 5 usa o LLM apenas para NARRAR isto,
      sem inventar ameacas -> abordagem hibrida, evita alucinacao);
    - exportavel em JSON e Markdown.

Entrada aceita (flexivel, para baixo acoplamento com o Modulo 3):
    - um DetectionResult (objeto com atributo `archetype_summary`);
    - uma lista de ArchetypeSummary (ou dicts equivalentes);
    - uma lista de nomes de arquetipos (str).

Exemplos (CLI):
    # A partir de uma imagem (roda deteccao + STRIDE) e salva o relatorio:
    python src/modulo4_stride_engine/stride_engine.py --image diagrama.png --out outputs/report.json --md outputs/report.md

    # A partir de uma lista de arquetipos (sem imagem):
    python src/modulo4_stride_engine/stride_engine.py --archetypes compute,object_storage,api_gateway
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

# Raiz do projeto: .../trabalho-final-fase5
BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_KB = BASE_DIR / "knowledge_base" / "stride_kb.json"

# Heuristica de priorizacao para triagem (transparente e documentada):
# peso por categoria STRIDE conforme o impacto tipico no pilar de seguranca violado.
# NAO e um score formal (CVSS); serve apenas para ordenar/priorizar a leitura do relatorio.
STRIDE_WEIGHT = {"E": 5, "I": 5, "T": 4, "S": 4, "D": 3, "R": 2}


def _priority_band(stride: str) -> str:
    w = STRIDE_WEIGHT.get(stride, 3)
    if w >= 5:
        return "Alta"
    if w >= 3:
        return "Media"
    return "Baixa"


@dataclass
class Threat:
    """Uma ameaca STRIDE de um componente, com referencias e contramedidas."""
    stride: str               # S | T | R | I | D | E
    stride_name: str          # Spoofing, Tampering, ...
    id: str
    threat: str
    vulnerability: str
    cwe: list[str]
    owasp: str
    doc: str
    countermeasures: list[str]
    priority: str             # Alta | Media | Baixa (heuristica de triagem)


@dataclass
class ComponentThreatModel:
    """Modelo de ameacas de um arquetipo presente no diagrama."""
    archetype: str
    name: str
    dfd_element: str
    description: str
    instance_count: int
    detection_confidence: float
    providers: list[str]
    display_names: list[str]
    applicable_stride: list[str]
    threats: list[Threat] = field(default_factory=list)


@dataclass
class ThreatModelReport:
    """Relatorio de Threat Modeling STRIDE completo (deterministico)."""
    generated_at: str
    components: list[ComponentThreatModel]
    summary: dict
    unmapped_archetypes: list[str]
    sources: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


class StrideEngine:
    """Motor STRIDE deterministico baseado na base de conhecimento curada."""

    def __init__(self, kb_path: str | Path = DEFAULT_KB):
        self.kb_path = Path(kb_path)
        self._kb = self._load_kb(self.kb_path)
        self._archetypes = self._kb.get("archetypes", {})
        self._legend = self._kb.get("_meta", {}).get("stride_legend", {})
        self._sources = self._kb.get("_meta", {}).get("sources", [])

    @staticmethod
    def _load_kb(kb_path: Path) -> dict:
        if not kb_path.exists():
            raise FileNotFoundError(
                f"Base STRIDE nao encontrada: {kb_path}. Verifique knowledge_base/stride_kb.json."
            )
        return json.loads(kb_path.read_text(encoding="utf-8"))

    def _stride_name(self, letter: str) -> str:
        return self._legend.get(letter, {}).get("name", letter)

    @staticmethod
    def _normalize_input(detection) -> list[dict]:
        """
        Normaliza a entrada para uma lista de dicts:
        {archetype, count, max_confidence, providers, display_names}.

        Aceita DetectionResult, lista de ArchetypeSummary/dicts ou lista de strings.
        """
        # DetectionResult-like (tem archetype_summary)
        summary = getattr(detection, "archetype_summary", None)
        items = summary if summary is not None else detection

        normalized: list[dict] = []
        for it in items:
            if isinstance(it, str):
                normalized.append({
                    "archetype": it, "count": 1, "max_confidence": 1.0,
                    "providers": [], "display_names": [],
                })
                continue
            # ArchetypeSummary (dataclass) ou dict
            get = (lambda k, d=None: getattr(it, k, d)) if not isinstance(it, dict) \
                else (lambda k, d=None: it.get(k, d))
            normalized.append({
                "archetype": get("archetype"),
                "count": int(get("count", 1) or 1),
                "max_confidence": float(get("max_confidence", 1.0) or 1.0),
                "providers": list(get("providers", []) or []),
                "display_names": list(get("display_names", []) or []),
            })
        return normalized

    def analyze(self, detection) -> ThreatModelReport:
        """Gera o modelo de ameacas STRIDE a partir dos componentes detectados."""
        present = self._normalize_input(detection)

        components: list[ComponentThreatModel] = []
        unmapped: list[str] = []
        seen: set[str] = set()

        for item in present:
            arch = item["archetype"]
            if not arch or arch in seen:
                continue
            seen.add(arch)

            kb = self._archetypes.get(arch)
            if kb is None:
                unmapped.append(arch)
                continue

            threats: list[Threat] = []
            for letter in kb.get("applicable_stride", []):
                for t in kb.get("threats", {}).get(letter, []):
                    refs = t.get("refs", {})
                    threats.append(Threat(
                        stride=letter,
                        stride_name=self._stride_name(letter),
                        id=t.get("id", ""),
                        threat=t.get("threat", ""),
                        vulnerability=t.get("vulnerability", ""),
                        cwe=list(refs.get("cwe", []) or []),
                        owasp=refs.get("owasp", ""),
                        doc=refs.get("doc", ""),
                        countermeasures=list(t.get("countermeasures", []) or []),
                        priority=_priority_band(letter),
                    ))

            components.append(ComponentThreatModel(
                archetype=arch,
                name=kb.get("name", arch),
                dfd_element=kb.get("dfd_element", ""),
                description=kb.get("description", ""),
                instance_count=item["count"],
                detection_confidence=round(item["max_confidence"], 4),
                providers=item["providers"],
                display_names=item["display_names"],
                applicable_stride=list(kb.get("applicable_stride", [])),
                threats=threats,
            ))

        # Ordena componentes: mais ameacas e maior elemento de risco primeiro.
        components.sort(key=lambda c: (-len(c.threats), c.archetype))

        return ThreatModelReport(
            generated_at=datetime.now().isoformat(timespec="seconds"),
            components=components,
            summary=self._build_summary(components),
            unmapped_archetypes=unmapped,
            sources=self._sources,
        )

    def _build_summary(self, components: list[ComponentThreatModel]) -> dict:
        by_stride: dict[str, int] = {}
        by_priority: dict[str, int] = {"Alta": 0, "Media": 0, "Baixa": 0}
        cwes: set[str] = set()
        owasp: set[str] = set()
        total_threats = 0

        for c in components:
            for t in c.threats:
                total_threats += 1
                by_stride[t.stride] = by_stride.get(t.stride, 0) + 1
                by_priority[t.priority] = by_priority.get(t.priority, 0) + 1
                cwes.update(t.cwe)
                if t.owasp:
                    owasp.add(t.owasp)

        by_stride_named = {
            f"{k} ({self._stride_name(k)})": v
            for k, v in sorted(by_stride.items(), key=lambda kv: -kv[1])
        }
        return {
            "total_components": len(components),
            "total_threats": total_threats,
            "threats_by_stride": by_stride_named,
            "threats_by_priority": by_priority,
            "unique_cwes": sorted(cwes),
            "owasp_categories": sorted(owasp),
        }

    def to_markdown(self, report: ThreatModelReport) -> str:
        """Renderiza o relatorio em Markdown (base para o LLM e fallback deterministico)."""
        s = report.summary
        lines: list[str] = []
        lines.append("# Relatorio de Threat Modeling (STRIDE)")
        lines.append("")
        lines.append(f"_Gerado em: {report.generated_at}_")
        lines.append("")
        lines.append("## Resumo executivo")
        lines.append("")
        lines.append(f"- Componentes (arquetipos) analisados: **{s['total_components']}**")
        lines.append(f"- Ameacas identificadas: **{s['total_threats']}**")
        if s["threats_by_priority"]:
            p = s["threats_by_priority"]
            lines.append(f"- Por prioridade (triagem): Alta **{p.get('Alta', 0)}** | "
                         f"Media **{p.get('Media', 0)}** | Baixa **{p.get('Baixa', 0)}**")
        if s["threats_by_stride"]:
            dist = ", ".join(f"{k}: {v}" for k, v in s["threats_by_stride"].items())
            lines.append(f"- Distribuicao STRIDE: {dist}")
        if s["owasp_categories"]:
            lines.append(f"- OWASP Top 10 referenciadas: {', '.join(s['owasp_categories'])}")
        if report.unmapped_archetypes:
            lines.append(f"- Arquetipos sem cobertura na KB (ignorados): "
                         f"{', '.join(report.unmapped_archetypes)}")
        lines.append("")

        for c in report.components:
            lines.append(f"## {c.name}")
            providers = f" ({', '.join(c.providers)})" if c.providers else ""
            lines.append(f"- Arquetipo: `{c.archetype}`{providers} | "
                         f"Elemento DFD: `{c.dfd_element}` | Instancias: {c.instance_count} | "
                         f"Confianca deteccao: {c.detection_confidence:.2f}")
            if c.display_names:
                lines.append(f"- Componentes detectados: {', '.join(c.display_names)}")
            if c.description:
                lines.append(f"- {c.description}")
            lines.append("")
            for t in c.threats:
                lines.append(f"### [{t.stride}] {t.stride_name} - {t.threat}  _(prioridade: {t.priority})_")
                lines.append(f"- **Vulnerabilidade tipica:** {t.vulnerability}")
                refs = []
                if t.cwe:
                    refs.append(f"CWE: {', '.join(t.cwe)}")
                if t.owasp:
                    refs.append(f"OWASP: {t.owasp}")
                if refs:
                    lines.append(f"- **Referencias:** {' | '.join(refs)}")
                if t.doc:
                    lines.append(f"- **Documentacao:** {t.doc}")
                if t.countermeasures:
                    lines.append("- **Contramedidas:**")
                    for cm in t.countermeasures:
                        lines.append(f"  - {cm}")
                lines.append("")

        lines.append("---")
        if report.sources:
            lines.append("**Fontes da base de conhecimento:** " + "; ".join(report.sources))
        return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Motor STRIDE deterministico (Modulo 4)")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--image", help="Imagem do diagrama (roda deteccao do Modulo 3 + STRIDE)")
    src.add_argument("--archetypes", help="Lista de arquetipos separados por virgula (sem imagem)")
    parser.add_argument("--kb", default=str(DEFAULT_KB), help="Caminho da stride_kb.json")
    parser.add_argument("--conf", type=float, default=0.25, help="Threshold de confianca (modo --image)")
    parser.add_argument("--out", default=None, help="Salvar relatorio JSON nesse caminho")
    parser.add_argument("--md", default=None, help="Salvar relatorio Markdown nesse caminho")
    args = parser.parse_args()

    engine = StrideEngine(kb_path=args.kb)

    if args.image:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # garante src/ no path
        from modulo3_detection.detector import ComponentDetector  # import tardio (ultralytics)
        detector = ComponentDetector(conf=args.conf)
        detection = detector.detect(args.image)
        report = engine.analyze(detection)
    else:
        archetypes = [a.strip() for a in args.archetypes.split(",") if a.strip()]
        report = engine.analyze(archetypes)

    s = report.summary
    print("=" * 64)
    print("MODELO DE AMEACAS STRIDE")
    print("=" * 64)
    print(f"Componentes analisados : {s['total_components']}")
    print(f"Ameacas identificadas  : {s['total_threats']}")
    print(f"Por prioridade         : {s['threats_by_priority']}")
    print(f"Distribuicao STRIDE    : {s['threats_by_stride']}")
    print(f"OWASP referenciadas    : {', '.join(s['owasp_categories'])}")
    if report.unmapped_archetypes:
        print(f"Sem cobertura na KB    : {', '.join(report.unmapped_archetypes)}")
    print("-" * 64)
    for c in report.components:
        print(f"  {c.name:<48} {len(c.threats):>2} ameacas")
    print("=" * 64)

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[OK] Relatorio JSON: {out}")

    if args.md:
        md = Path(args.md)
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(engine.to_markdown(report), encoding="utf-8")
        print(f"[OK] Relatorio Markdown: {md}")


if __name__ == "__main__":
    main()
