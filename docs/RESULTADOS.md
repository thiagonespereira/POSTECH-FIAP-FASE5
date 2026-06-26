# Resultados por Etapa — Threat Modeling automático de diagramas de arquitetura

Documento de resultados do projeto (Fase 5). Para cada etapa do pipeline registra-se
**o que foi feito** e **o resultado relevante para a entrega**. Os números aqui são
extraídos diretamente dos artefatos gerados pelo código (sem ajuste manual).

## Visão geral do pipeline

O sistema recebe a **imagem de um diagrama de arquitetura**, detecta os componentes,
mapeia cada componente para um **arquétipo de segurança / elemento de Data Flow Diagram (DFD)**
e produz um **relatório de Threat Modeling baseado em STRIDE** com vulnerabilidades e
contramedidas.

```mermaid
flowchart LR
    A[Imagem do diagrama] --> B[Mod. 3: Detecção YOLO]
    B --> C[Componentes + arquétipos/DFD]
    C --> D[Mod. 4: Motor STRIDE deterministico]
    D --> E[Mod. 5: Narrativa via LLM local]
    E --> F[Relatório STRIDE - JSON/MD/PDF]
    B -.-> G[Imagem anotada]
```

| Módulo | Etapa | Status |
|---|---|---|
| 1 | Preparação de dados (YOLO, split sem leakage) | Concluído |
| 2 | Treino do detector de componentes (YOLO11s) | Concluído |
| 3 | Serviço de detecção + mapeamento para arquétipos | Concluído |
| 4 | Motor STRIDE determinístico | Concluído |
| 5 | Geração de narrativa do relatório (LLM local) | Concluído |
| 6 | API (FastAPI) + UI (Gradio) | Concluído e testado |

---

## Etapa 1 — Preparação de dados (Módulo 1)

**Objetivo:** preparar um dataset de diagramas de arquitetura cloud com anotações reais de
componentes, em formato YOLO, com divisão treino/validação/teste metodologicamente correta.

**Dataset de referência:**

- **Hugging Face:** [guillherms/stride-architecture-components-v1](https://huggingface.co/datasets/guillherms/stride-architecture-components-v1)
- Diagramas AWS e Azure com **32 classes semânticas** (arquétipos: `compute_service`,
  `data_database`, `boundary_vpc_or_vnet`, etc.) — não ícones de produto isolados.
- Cópia local usada no projeto: `dataset_augmented/` (214 layouts-base × 10 augmentações
  fotométricas = 2.140 imagens).

> **Nota:** o dataset inicial do Kaggle (`dataset_augmented` original, 111 classes) foi
> descartado após validação — as anotações marcavam ícones *decoy* colados sobre o diagrama,
> não os componentes reais. O mAP alto (~0,97) nesse dataset era enganoso. O dataset STRIDE
> acima substitui completamente a fonte de treino.

**O que foi feito:**
- Ingestão de labels nativos **YOLO (TXT)** (com suporte legado a PASCAL VOC/XML).
- **Split *group-aware*:** 214 layouts-base, cada um com 10 variações (augmentação estática).
  A divisão é feita **por layout-base** (todas as variações de um mesmo base ficam no mesmo
  conjunto), garantindo **ausência de *data leakage***. Validação/teste: 1 variação por base;
  treino: todas as demais.
- Estratificação por provedor (`aws` / `azure`) no split.
- Geração do `data.yaml` e dos manifestos `train.txt` / `val.txt` / `test.txt`.

**Resultado:**

| Item | Valor |
|---|---|
| Classes (arquétipos detectáveis) | **32** |
| Imagens anotadas | **2.140** |
| Objetos (caixas) anotados | **12.840** |
| Layouts-base | **214** |
| Caixas inválidas descartadas | 0 |
| Classes sem exemplos no split | `actor_admin`, `integration_messaging` |
| Classes raras (< 50 objetos) | `compute_worker` (30) |
| Estratégia de split | *group-aware* por layout-base (sem leakage) |

| Conjunto | Layouts-base | Imagens |
|---|---|---|
| Treino | 172 | 1.720 |
| Validação | 21 | 21 |
| Teste | 21 | 21 |

**Artefatos:** `data/yolo/data.yaml`, `data/yolo/{train,val,test}.txt`,
`data/yolo/classes.txt`, `data/yolo/dataset_stats.json`.

---

## Etapa 2 — Treino do detector de componentes (Módulo 2)

**Objetivo:** treinar um detector de objetos capaz de localizar e classificar os 32 arquétipos
de componentes em diagramas de arquitetura cloud (AWS/Azure).

**O que foi feito:**
- Treino de um **YOLO11s** (arquitetura *small*, adequada a objetos pequenos como ícones)
  com **resolução de entrada 1280px**.
- `batch=8` (fixo — evita estouro de VRAM em eGPU via Thunderbolt), **até 100 épocas**,
  `patience=20` (*early stopping*), `workers=4`, `seed=42`, `close_mosaic=10`.
- Augmentação em tempo de treino (mosaic, flip horizontal, HSV, *random erasing*,
  RandAugment) complementando a augmentação estática do dataset.
- Treino interrompido por reboot de hardware (eGPU) em execuções anteriores; run final
  concluído com estabilidade após `nvidia-smi -pl 120` (limite de potência da GPU).
- **Avaliação final no conjunto de teste** (split honesto, sem leakage) — esta é a métrica
  reportada para a entrega.

**Ambiente de treino:**

| Item | Valor |
|---|---|
| GPU | NVIDIA GeForce RTX 5060 Ti (16 GB, eGPU Thunderbolt 4) |
| PyTorch | 2.11.0+cu128 (Blackwell sm_120) |
| Ultralytics | 8.4.75 |
| VRAM em uso | ~8,5 GB (batch 8 @ imgsz 1280) |
| Tempo por época | ~1m15–1m30 |
| Tempo total (62 épocas, early stop) | **~1h28** |
| Melhor época (early stopping) | **42** |

**Resultado (conjunto de teste — 21 imagens, 171 instâncias):**

| Métrica | Valor |
|---|---|
| **mAP@50** | **0,883** |
| **mAP@50-95** | **0,690** |
| **Precision** | **0,839** |
| **Recall** | **0,918** |
| Velocidade de inferência | ~23 ms/imagem (GPU, val final) |

> Métricas honestas em split *group-aware*. O recall alto (0,918) favorece o pipeline STRIDE
> (melhor detectar componentes a mais do que perder silenciosamente). Classes de *boundary*
> (`boundary_cloud`, `boundary_vpc_or_vnet`) e classes com poucos exemplos (`edge_portal`,
> `compute_worker`) permanecem como pontos fracos — esperado dado o tamanho do dataset e
> anotações esparsas por diagrama.

**Evolução do treino** (validação durante treino; melhor checkpoint na época 42):

| Época | mAP@50 (val) | mAP@50-95 (val) |
|---|---|---|
| 1 | 0,769 | 0,587 |
| 4 | 0,883 | 0,685 |
| 10 | 0,879 | 0,704 |
| 26 | 0,875 | 0,710 |
| **42 (best)** | **0,868** | **0,719** |
| 62 (early stop) | 0,857 | 0,705 |
| **Teste (final)** | **0,883** | **0,690** |

**Classes com melhor desempenho no teste:** `actor_user`, `compute_service`, `data_database`,
`obs_monitoring`, `compute_load_balancer`, `boundary_autoscaling_group`.

**Classes com pior desempenho no teste:** `edge_portal` (0,497), `external_entry_point`
(0,497), `boundary_cloud` (0,333).

**Curvas de treino e validação:**

![Curvas de treino](../models/yolo_runs/component_detector/results.png)

**Curva Precision-Recall (teste):**

![Curva PR](../models/yolo_runs/component_detector/BoxPR_curve.png)

**Matriz de confusão normalizada:**

![Matriz de confusão](../models/yolo_runs/component_detector/confusion_matrix_normalized.png)

**Exemplo de predições do modelo (lote de validação):**

![Predições](../models/yolo_runs/component_detector/val_batch0_pred.jpg)

**Comando de treino (referência):**

```bash
nvidia-smi -pl 120   # recomendado em eGPU antes do treino
python src/modulo2_train_yolo/train.py \
  --data data/yolo/data.yaml \
  --model yolo11s.pt \
  --imgsz 1280 --batch 8 --epochs 100 --patience 20 --workers 4 --device 0
```

**Retomar após interrupção:**

```bash
python src/modulo2_train_yolo/train.py --resume \
  --model models/yolo_runs/component_detector/weights/last.pt \
  --workers 4 --device 0
```

**Artefatos:** peso final em `models/component_detector.pt`; checkpoints em
`models/yolo_runs/component_detector/weights/{best,last}.pt`; métricas em
`outputs/yolo/metrics.json`; curvas e matrizes em `models/yolo_runs/component_detector/`.

---

## Etapa 3 — Serviço de detecção (Módulo 3)

**Objetivo:** disponibilizar o detector como um serviço reutilizável que recebe uma imagem e
devolve os componentes detectados **já mapeados para o domínio de segurança**, pronto para
alimentar o motor STRIDE e a API.

**O que foi feito:**
- Classe `ComponentDetector` que carrega `models/component_detector.pt` (YOLO11s, 32 classes).
- **Enriquecimento de cada detecção** com `archetype`, `dfd_element`, `provider` e
  `display_name`, via `knowledge_base/class_to_archetype.json` (atualizado para as 32 classes
  do dataset STRIDE → 28 arquétipos da `stride_kb.json`).
- **Resumo agregado por arquétipo** (`archetype_summary`): consolida detecções em arquétipos
  únicos — cada arquétipo é avaliado uma vez pelo motor STRIDE.
- Geração de **imagem anotada** com espessura de linha e fonte proporcionais à resolução
  (corrigido para diagramas grandes/4K).
- CLI: `python src/modulo3_detection/detector.py --image ... --out ... --json`

**Mapeamento classe → arquétipo STRIDE** (`class_to_archetype.json`):

| Classes do modelo (exemplos) | Arquétipo STRIDE |
|---|---|
| `actor_user`, `actor_admin` | `user_actor` |
| `compute_service`, `compute_worker` | `compute` |
| `data_database` | `relational_db` |
| `data_storage` | `object_storage` |
| `edge_gateway` | `api_gateway` |
| `edge_waf`, `edge_ddos_protection` | `waf` |
| `boundary_vpc_or_vnet` | `network` |
| `boundary_*` (demais) | `boundary` / `governance` |

Dataset de referência no `_meta` do JSON:
[guillherms/stride-architecture-components-v1](https://huggingface.co/datasets/guillherms/stride-architecture-components-v1)

**Saída estruturada (contrato para Módulos 4–6):**
- `detections[]`: `class_name`, `display_name`, `archetype`, `dfd_element`, `provider`,
  `confidence`, `bbox`.
- `archetype_summary[]`: `archetype`, `dfd_element`, `count`, `max_confidence`, `providers`,
  `display_names`.

**Resultado (exemplo — diagrama real `aws1.png`, conf ≥ 0,25, reexecução 2026-06-26):**

| Detecção | Classe YOLO | Arquétipo | Conf. | Posição no diagrama |
|---|---|---|---|---|
| Usuario / Ator | `actor_user` | `user_actor` | **0,92** | Kelvin users (canto direito) |
| Load Balancer | `compute_load_balancer` | `load_balancer` | **0,88** | ALB na VPC Kelvin |
| Banco de dados | `data_database` | `relational_db` | **0,69** | RDS na VPC Kelvin |

| Item | Valor |
|---|---|
| Resolução | 1338×802 |
| Detecções brutas | **3** |
| Arquétipos únicos | 3 (`user_actor`, `load_balancer`, `relational_db`) |
| Provider mapeado | `generic` (classes semânticas, não ícones AWS nomeados) |

> O diagrama real contém dezenas de componentes (EKS, SNS, S3, EC2, integrações, etc.), mas o
> modelo detectou apenas 3 ícones genéricos com confiança ≥ 0,25 — coerente com a limitação de
> cobertura em diagramas densos (ver seção *Validação em diagramas reais*).

**Artefatos (aws1):** `outputs/real_eval/aws1_anotado.png`, `outputs/real_eval/aws1_detection.json`.

**Artefatos (código):** `src/modulo3_detection/detector.py`, `knowledge_base/class_to_archetype.json`.

---

## Etapa 4 — Motor STRIDE determinístico (Módulo 4)

**Objetivo:** transformar a lista de componentes/arquétipos detectados em um **modelo de
ameaças STRIDE** completo, de forma **determinística e auditável** (sem LLM), a partir da
base de conhecimento curada.

**O que foi feito:**
- Motor `StrideEngine` que lê `knowledge_base/stride_kb.json` (**28 arquétipos** de
  segurança, com ameaças por categoria STRIDE, CWE, OWASP Top 10 e contramedidas).
- Heurística de priorização (Alta/Média/Baixa) por peso da categoria STRIDE — transparente,
  não substitui CVSS.
- Cobertura de ameaças **LLM/IA** (OWASP Top 10 for LLM) para o arquétipo `ml_ai`.
- Exportação em **JSON** e **Markdown**.
- CLI com `--image` (detecção + STRIDE) ou `--archetypes` (lista manual).

**Resultado (exemplo — `aws1.png`, arquétipos do M3, reexecução 2026-06-26):**

| Item | Valor |
|---|---|
| Componentes (arquétipos) | 3 (`user_actor`, `load_balancer`, `relational_db`) |
| Ameaças identificadas | **10** |
| Por componente | `relational_db` **5** · `load_balancer` **3** · `user_actor` **2** |
| Prioridade (triagem) | Alta **3** · Média **6** · Baixa **1** |
| Distribuição STRIDE | S:2 · T:2 · I:2 · D:2 · E:1 · R:1 |
| OWASP referenciadas | A01, A02, A03, A05, A07, A08, A09 |

**Artefatos (aws1):** `outputs/real_eval/reports/aws1_stride.json`, `aws1_stride.md`.

**Artefatos (código):** `src/modulo4_stride_engine/stride_engine.py`, `knowledge_base/stride_kb.json`,
`knowledge_base/STRIDE_REFERENCE.md`.

---

## Etapa 5 — Relatório narrado por LLM local (Módulo 5)

**Objetivo:** produzir relatório legível combinando narrativa executiva (LLM) com
detalhamento técnico determinístico (Módulo 4), sem alucinação de ameaças.

**Abordagem híbrida:**
- O LLM (**Ollama**, modelo padrão `llama3.1:8b`) **só redige** sumário executivo,
  priorização e recomendações gerais — com base exclusiva no JSON do motor STRIDE.
- Se o Ollama não estiver disponível, o relatório cai em modo determinístico (`--no-llm`).

**O que foi feito:**
- Classe `ReportNarrator` (LangChain + ChatOllama).
- Exportação **Markdown**, **HTML** e JSON do modelo de ameaças.
- Script de setup: `scripts/setup_ollama.py`.
- Pipeline end-to-end validado na GPU.

**Resultado (exemplo — `aws1.png` com LLM, reexecução 2026-06-26):**
- 3 arquétipos → **10 ameaças STRIDE** (mesmos números do M4).
- Narrativa Ollama (`llama3.1:8b`) gerada em **~3 min** (CPU).
- Sumário executivo, riscos priorizados e 7 recomendações gerais — baseados no JSON determinístico.
- Artefatos: `outputs/real_eval/reports/aws1_llm.md`, `aws1_llm.html`, `aws1_llm_stride.json`.

**Resultado (exemplo anterior — `azure1.png` com LLM):**
- 2 arquétipos detectados (`user_actor`, `devops_iac`) → 6 ameaças STRIDE.
- Artefatos: `outputs/real_eval/reports/azure1_llm.md`, `azure1_llm.html`.

**Artefatos (código):** `src/modulo5_report/report_generator.py`.

---

## Validação em diagramas reais (fora do dataset)

**Objetivo:** medir generalização em diagramas desenhados com ícones oficiais dos
provedores — cenário real de uso, distinto do dataset de treino.

**Conjunto de teste:** `real_diagrams/` (6 imagens: `aws1`, `aws2`, `azure1`, `azure2`,
`gcp1`, `gcp2`).

**Script:** `python scripts/validate_real.py --dir real_diagrams --out outputs/real_eval`

**Resultado (conf ≥ 0,25, modelo `component_detector.pt`, KB atualizada):**

| Diagrama | Resolução | Detecções | Arquétipos detectados | Ameaças STRIDE |
|---|---|---|---|---|
| aws1.png | 1338×802 | 3 | user_actor, load_balancer, relational_db | 10 |
| aws2.png | 1888×1098 | 2 | user_actor, cdn | 5 |
| azure1.png | 2000×976 | 2 | user_actor, devops_iac | 6 |
| azure2.png | 2308×1388 | 2 | user_actor, identity | 5 |
| gcp1.png | 1266×798 | **0** | — | 0 |
| gcp2.png | 1046×582 | **0** | — | 0 |

**Interpretação:**
- **AWS/Azure:** detecção parcial mas funcional — o pipeline STRIDE completo roda e gera
  relatórios com ameaças reais (sem `unknown` após atualização da KB).
- **GCP:** falha total de generalização — **esperado**, pois o dataset de treino cobre apenas
  AWS e Azure. Diagramas GCP usam ícones/estilo fora da distribuição de treino.
- Cobertura baixa em diagramas reais vs. métricas de teste (0,88 mAP@50): anotações do
  dataset são esparsas e os diagramas reais têm mais componentes do que o modelo detecta hoje.

**Artefatos gerados:**
- `outputs/real_eval/summary.json` — resumo por imagem (lote `validate_real.py`).
- `outputs/real_eval/*_anotado.png` — overlays com bboxes.
- `outputs/real_eval/aws1_detection.json` — saída JSON do M3 (aws1, reexecução 2026-06-26).
- `outputs/real_eval/reports/aws1_stride.{json,md}` — STRIDE determinístico (M4).
- `outputs/real_eval/reports/aws1_llm.{md,html}` + `aws1_llm_stride.json` — relatório com LLM (M5).
- `outputs/real_eval/reports/azure1_llm.md` / `.html` — outro exemplo com narrativa Ollama.

![Detecção aws1](../outputs/real_eval/aws1_anotado.png)

![Detecção azure1](../outputs/real_eval/azure1_anotado.png)

---

## Reexecução M3 → M4 → M5 em separado (`aws1.png`, 2026-06-26)

**Objetivo:** regenerar artefatos do pipeline módulo a módulo (sem API/Gradio), encadeando a
saída do M3 nos módulos seguintes via `--archetypes`.

**Comandos (PowerShell):**

```powershell
cd trabalho-final-fase5

# M3 — detecção + overlay + JSON
python src/modulo3_detection/detector.py `
  --image real_diagrams/aws1.png --conf 0.25 `
  --out outputs/real_eval/aws1_anotado.png --json

# M4 — STRIDE (arquétipos vindos do M3; aspas obrigatórias no PowerShell)
python src/modulo4_stride_engine/stride_engine.py `
  --archetypes "load_balancer,relational_db,user_actor" `
  --out outputs/real_eval/reports/aws1_stride.json `
  --md outputs/real_eval/reports/aws1_stride.md

# M5 — relatório + narrativa LLM
python src/modulo5_report/report_generator.py `
  --archetypes "load_balancer,relational_db,user_actor" `
  --md outputs/real_eval/reports/aws1_llm.md `
  --html outputs/real_eval/reports/aws1_llm.html `
  --json outputs/real_eval/reports/aws1_llm_stride.json
```

**Tempos observados:** M3 ~18s (1ª carga YOLO na GPU) · M4 < 2s · M5 ~3 min (Ollama CPU).

### Revisão de coerência (aws1)

| Verificação | Status | Observação |
|---|---|---|
| M3 → M4 → M5: contagem de ameaças | ✅ | 3 arquétipos → **10 ameaças** em todos os artefatos |
| Prioridades (Alta/Média/Baixa) | ✅ | 3 / 6 / 1 — idêntico em `aws1_stride.json`, `aws1_llm.md` e teste API |
| Ameaças por componente | ✅ | RDS 5 + LB 3 + ator 2 = 10 |
| Posição das bboxes no overlay | ✅ | Ator à direita (Kelvin users), ALB e RDS na VPC central |
| API/Gradio vs CLI | ✅ | Mesmos 3 arquétipos e 10 ameaças que `api_test_aws1.json` |
| Cobertura vs diagrama real | ⚠️ | EKS, SNS, S3, EC2, integrações **não detectados** — limitação conhecida |
| Confiança no relatório M4/M5 | ⚠️ | Modo `--archetypes` grava confiança **1,00** (default); valores reais do YOLO (0,92 / 0,88 / 0,69) estão em `aws1_detection.json`. Com `--image` ou API/Gradio a confiança é preservada |
| Narrativa LLM vs JSON | ⚠️ | Sumário pode agrupar ameaça *Média* na seção “Alta” — parte determinística (MD abaixo do `---`) é a fonte auditável |
| Provider `generic` | ✅ | Esperado: classes semânticas (`actor_user`, `data_database`) não carregam tag `aws` |

**Conclusão:** pipeline numericamente coerente de ponta a ponta; relatório STRIDE reflete corretamente
os 3 componentes detectados, com lacuna de cobertura do detector (não do motor STRIDE).

---

## Limitações conhecidas

| Limitação | Impacto |
|---|---|
| Dataset AWS + Azure apenas | GCP e outros provedores não detectados |
| 32 classes semânticas (não 111 serviços) | Não distingue S3 vs Blob; mapeia para `object_storage` |
| Anotações esparsas no dataset | Recall alto no teste, mas poucas detecções em diagramas reais densos |
| Boundaries (`boundary_cloud`, etc.) | mAP baixo; caixas grandes e ambíguas |
| eGPU Thunderbolt | Requer `nvidia-smi -pl 120` e `batch=8` para estabilidade |
| LLM local opcional | Relatório funciona sem Ollama (`--no-llm`) |

---

## Comandos de reprodução (referência rápida)

```bash
# Ambiente (GPU Blackwell)
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt

# Módulo 1 — preparação de dados
python src/modulo1_data_prep/voc_to_yolo.py --dataset ../dataset_augmented

# Módulo 2 — treino (eGPU: limitar potência antes)
nvidia-smi -pl 120
python src/modulo2_train_yolo/train.py --data data/yolo/data.yaml --model yolo11s.pt \
  --imgsz 1280 --batch 8 --epochs 100 --patience 20 --workers 4 --device 0

# Módulo 2 — retomar treino interrompido
python src/modulo2_train_yolo/train.py --resume \
  --model models/yolo_runs/component_detector/weights/last.pt --workers 4 --device 0

# Módulo 3 — detecção
python src/modulo3_detection/detector.py --image diagrama.png --out outputs/det.png --json

# Módulo 4 — STRIDE (com imagem, ou arquétipos do M3)
python src/modulo4_stride_engine/stride_engine.py --image diagrama.png \
  --out outputs/stride/report.json --md outputs/stride/report.md
# Encadeado: --archetypes "load_balancer,relational_db,user_actor"

# Módulo 5 — relatório completo (com LLM)
python src/modulo5_report/report_generator.py --image diagrama.png \
  --md outputs/report/final.md --html outputs/report/final.html --json outputs/report/final.json
# Encadeado: --archetypes "..." (mesma lista do M4)

# Validação em diagramas reais
python scripts/validate_real.py --dir real_diagrams --out outputs/real_eval

# Ollama (LLM local)
python scripts/setup_ollama.py
```

---

## Estrutura de artefatos principais

```
trabalho-final-fase5/
├── data/yolo/                    # splits + data.yaml (Módulo 1)
├── models/
│   ├── component_detector.pt     # peso final consolidado (Módulo 2)
│   └── yolo_runs/component_detector/  # curvas, best.pt, last.pt
├── knowledge_base/
│   ├── class_to_archetype.json   # 32 classes → 28 arquétipos STRIDE
│   ├── stride_kb.json            # ameaças/contramedidas por arquétipo
│   └── STRIDE_REFERENCE.md
├── real_diagrams/                # 6 diagramas reais (validação)
├── src/modulo1_data_prep/        # voc_to_yolo.py
├── src/modulo2_train_yolo/       # train.py
├── src/modulo3_detection/        # detector.py
├── src/modulo4_stride_engine/    # stride_engine.py
├── src/modulo5_report/           # report_generator.py
├── src/modulo6_api/           # pipeline.py, api.py, gradio_app.py
├── scripts/run_api.py
├── scripts/run_gradio.py
└── outputs/
    ├── yolo/metrics.json         # métricas de teste do treino
    └── real_eval/                # validação em diagramas reais
        ├── aws1_anotado.png
        ├── aws1_detection.json
        └── reports/
            ├── aws1_stride.{json,md}
            └── aws1_llm.{md,html}
```

---

## Decisões técnicas relevantes

1. **Troca de dataset:** dataset Kaggle original (111 classes, mAP ~0,97) descartado — anotava
   ícones *decoy*, não componentes reais. Adotado
   [stride-architecture-components-v1](https://huggingface.co/datasets/guillherms/stride-architecture-components-v1)
   (32 arquétipos semânticos, AWS+Azure).
2. **STRIDE híbrido:** motor determinístico (fatos) + LLM local (narrativa) — evita alucinação.
3. **Split group-aware:** sem leakage entre augmentações do mesmo layout-base.
4. **YOLO11s @ 1280px, batch 8:** equilíbrio VRAM/estabilidade em eGPU Thunderbolt.
5. **Early stopping:** treino parou na época 62 (melhor checkpoint: época 42).
6. **KB atualizada:** `class_to_archetype.json` reescrito para as 32 classes do novo modelo.

---

## Pendências

- Roteiro de vídeo para entrega FIAP

---

## Demo Google Colab (`notebooks/colab_stride_demo.ipynb`)

**Objetivo:** permitir que um avaliador acesse a UI via link público temporário, sem instalar
nada localmente — alinhado à discussão de usar `gradio.live` na sessão Colab.

**Fluxo do notebook (5 células):**

| # | Etapa |
|---|--------|
| 1 | `git clone` de [POSTECH-FIAP-FASE5](https://github.com/thiagonespereira/POSTECH-FIAP-FASE5) |
| 2 | `pip install -r requirements.txt` (Colab já traz PyTorch+CUDA) |
| 3 | Verifica `models/component_detector.pt` no repo |
| 4 | Instala Ollama (Linux), `ollama serve` + `ollama pull llama3.1:8b` |
| 5 | `build_app().launch(share=True)` → link `https://....gradio.live` |

**Observações:**
- Link público dura até **72 h** e cai se a sessão Colab encerrar.
- Última célula deve permanecer **rodando** (bloqueia o kernel — esperado).
- Se VRAM apertar (YOLO + LLM), desligar toggle LLM na UI (modo determinístico).
- Mesmo `gradio_app.py` do Módulo 6 — zero duplicação de lógica.

---

## Etapa 6 — API FastAPI + UI Gradio (Módulo 6)

**Objetivo:** expor o pipeline completo (Módulos 3–5) via API REST e interface web.

**O que foi feito:**
- `src/modulo6_api/pipeline.py` — orquestra detecção, STRIDE e narrativa LLM (singleton lazy).
- `src/modulo6_api/api.py` — FastAPI **100% dentro de `trabalho-final-fase5/`** (sem vínculo
  com `AULAS/FASE1` — aquilo é só material de referência das aulas).
- `src/modulo6_api/gradio_app.py` — UI com upload, confiança, toggle LLM, overlay, MD/HTML,
  **barra de progresso** e campo de status por etapa.
- `scripts/run_api.py`, `scripts/run_gradio.py` — fazem `chdir` para a raiz do projeto.

**Endpoints FastAPI:**

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/health` | Status + paths do projeto Fase 5 |
| GET | `/docs` | Swagger UI |
| POST | `/api/v1/analyze` | JSON completo (+ imagem base64 opcional) |
| POST | `/api/v1/analyze/markdown` | Só Markdown |
| POST | `/api/v1/analyze/html` | Só HTML |

**Exemplo `GET /health`:**

```json
{
  "status": "ok",
  "project": "trabalho-final-fase5",
  "base_dir": ".../trabalho-final-fase5",
  "model_loaded": true,
  "model_path": ".../models/component_detector.pt",
  "stride_kb": ".../knowledge_base/stride_kb.json",
  "class_map": ".../knowledge_base/class_to_archetype.json"
}
```

**Artefatos:** `src/modulo6_api/{pipeline,api,gradio_app}.py`.

---

## Teste integrado validado (2026-06-26)

Teste end-to-end com GPU plugada (RTX 5060 Ti), API, Gradio e Ollama.

### Ambiente de execução

| Item | Configuração |
|------|----------------|
| GPU | RTX 5060 Ti 16 GB (eGPU Thunderbolt) |
| Limite de potência | `nvidia-smi -pl 120` (terminal admin) |
| PyTorch | 2.11.0+cu128 |
| Ollama | `llama3.1:8b` (serviço Windows em `127.0.0.1:11434`) |
| API | `python scripts/run_api.py` → porta 8000 |
| Gradio | `python scripts/run_gradio.py` → porta 7860 |

### Resultados do teste integrado

| Componente | Status | Observação |
|------------|--------|------------|
| `GET /health` | ✅ | Retorna paths só de `trabalho-final-fase5` |
| `POST /analyze` sem LLM | ✅ | ~20s na 1ª req (`aws1.png` → 3 detecções, 10 ameaças) |
| `POST /analyze` com LLM | ✅ | Funciona; demora maior se Ollama em CPU |
| Gradio (sem LLM) | ✅ | Retorna overlay + resumo + MD/HTML após ~20s |
| Gradio (com LLM) | ✅ | Barra de progresso + status por etapa; LLM em CPU ~minutos |
| Pipeline CLI (M5) | ✅ | Validado anteriormente com Ollama |
| Ollama | ✅ | Modelo `llama3.1:8b` instalado |

**Exemplo API — `aws1.png`, `use_llm=false`, `conf=0.25`:**

```
Detecções: 3 (user_actor, load_balancer, relational_db)
Arquétipos STRIDE: 3
Ameaças: 10 (Alta 3 · Média 6 · Baixa 1)
Tempo: ~20s (1ª requisição, inclui carga do modelo YOLO)
```

**Artefato do teste:** `outputs/real_eval/api_test_aws1.json`

### Cronologia do projeto (resumo)

1. **Dataset Kaggle descartado** — anotava ícones decoy; mAP ~0,97 enganoso.
2. **Adotado dataset STRIDE** ([HF](https://huggingface.co/datasets/guillherms/stride-architecture-components-v1)) — 32 classes, AWS+Azure.
3. **Módulo 1** — split group-aware (1720/21/21).
4. **Módulo 2** — treino YOLO11s; reboots eGPU; early stop época 62 (best: 42); mAP@50 teste **0,883**.
5. **KB `class_to_archetype.json`** — reescrita (32 classes → 28 arquétipos STRIDE); pipeline deixou de retornar `unknown`.
6. **Validação `real_diagrams/`** — AWS/Azure parcial; GCP zero detecções.
7. **Módulo 6** — FastAPI + Gradio implementados.
8. **Teste integrado** — API + Gradio + GPU confirmados em 2026-06-26.
9. **Reexecução M3–M5** — `aws1.png` regenerado em separado; artefatos em `outputs/real_eval/`.
10. **Gradio** — barra de progresso e status por etapa do pipeline.

---

## Guia operacional e troubleshooting

### Subir tudo (ordem recomendada)

```powershell
# 1) Admin — limite eGPU (opcional mas recomendado)
nvidia-smi -pl 120

# 2) Ollama — só se NÃO estiver rodando
ollama list
# Se "bind: address already in use" → já está ativo, ignore "ollama serve"

# 3) API (terminal A)
cd trabalho-final-fase5
python scripts/run_api.py

# 4) Gradio (terminal B)
cd trabalho-final-fase5
python scripts/run_gradio.py
```

### URLs

| Serviço | URL |
|---------|-----|
| Health | http://localhost:8000/health |
| Swagger | http://localhost:8000/docs |
| Gradio | http://127.0.0.1:7860 |

### Testar API no PowerShell

> **Atenção:** `curl` no PowerShell é alias de `Invoke-WebRequest` e **não aceita** `-X` / `-F`.
> Use **`curl.exe`** ou `Invoke-RestMethod`.

```powershell
# Health
curl.exe http://localhost:8000/health

# Análise rápida (sem LLM)
curl.exe -X POST "http://localhost:8000/api/v1/analyze" `
  -F "file=@real_diagrams/aws1.png" `
  -F "conf=0.25" `
  -F "use_llm=false" `
  -F "include_image=false" `
  -o outputs/real_eval/api_test.json

# Com LLM (mais lento)
curl.exe -X POST "http://localhost:8000/api/v1/analyze" `
  -F "file=@real_diagrams/aws1.png" `
  -F "conf=0.25" `
  -F "use_llm=true" `
  -o outputs/real_eval/api_test_llm.json
```

**Alternativa PowerShell nativa:**

```powershell
$form = @{
  file    = Get-Item "real_diagrams/aws1.png"
  conf    = "0.25"
  use_llm = "false"
}
Invoke-RestMethod -Uri "http://localhost:8000/api/v1/analyze" -Method Post -Form $form
```

### Gradio parece “travado”

| Causa | O que fazer |
|-------|-------------|
| 1ª requisição carrega YOLO (~15–20s) | Aguardar; barra de progresso mostra “Carregando detector YOLO…” |
| LLM ligado + Ollama em CPU | Pode levar **minutos**; barra avança na etapa “Gerando narrativa com LLM…” |
| Ollama parado | Relatório cai em modo determinístico (sem narrativa) |
| GPU não usada pelo Ollama | Normal — só o YOLO usa GPU; Ollama roda em CPU |

### Treino YOLO — retomar após crash

```powershell
python src/modulo2_train_yolo/train.py --resume `
  --model models/yolo_runs/component_detector/weights/last.pt `
  --workers 4 --device 0
```

> `--resume` sozinho **não** basta: é obrigatório apontar `--model` para `last.pt`.

### Ollama

| Sintoma | Solução |
|---------|---------|
| `bind: Only one usage of each socket` | Serviço já rodando — use `ollama list` |
| Modelo não encontrado | `ollama pull llama3.1:8b` |
| LLM muito lento | Esperado em CPU; YOLO ainda usa GPU |

### eGPU / estabilidade

- `batch=8` @ imgsz 1280 (~8,5 GB VRAM) — não subir batch (risco de freeze Thunderbolt).
- `nvidia-smi -pl 120` antes de treinos/inferência longa.
- Reboot durante treino: retomar com `--resume --model last.pt`.

---

## Referência: projeto vs material das aulas

| Caminho | Papel |
|---------|-------|
| `trabalho-final-fase5/` | **Projeto entregável Fase 5** (código, modelos, docs) |
| `AULAS/FASE1/TRABALHO-FINAL/` | Material de **referência** da disciplina — **não é usado** pelo pipeline |

O health, modelos, KB e scripts rodam exclusivamente dentro de `trabalho-final-fase5/`.

---

*Documento atualizado em 2026-06-26. Inclui reexecução M3–M5 (`aws1.png`), teste integrado API/Gradio/GPU/Ollama.*
*Métricas de treino: `outputs/yolo/metrics.json`, `results.csv`.*
*Validação real: `outputs/real_eval/summary.json`, `aws1_detection.json`, `reports/aws1_*`, `api_test_aws1.json`.*
