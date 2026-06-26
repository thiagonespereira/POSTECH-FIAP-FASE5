# Threat Modeling automático de diagramas de arquitetura cloud

Projeto da **Pós-Tech FIAP — Fase 5**: sistema que recebe a imagem de um diagrama de
arquitetura, detecta componentes com YOLO, mapeia para arquétipos de segurança e gera um
relatório **STRIDE** (determinístico + narrativa via LLM local).

## Pipeline

```
Imagem → [M3] Detecção YOLO → [M4] Motor STRIDE → [M5] Narrativa Ollama → Relatório MD/HTML/JSON
```

| Módulo | Descrição | Status |
|--------|-----------|--------|
| 1 | Preparação de dados YOLO (split group-aware) | Concluído |
| 2 | Treino YOLO11s @ 1280px | Concluído |
| 3 | Detecção + mapeamento para arquétipos | Concluído |
| 4 | Motor STRIDE determinístico | Concluído |
| 5 | Relatório com LLM local (Ollama) | Concluído |
| 6 | API FastAPI + UI Gradio | Concluído e testado |

## Dataset

- **Treino:** [guillherms/stride-architecture-components-v1](https://huggingface.co/datasets/guillherms/stride-architecture-components-v1)
- 32 classes semânticas (AWS + Azure), 2.140 imagens, split sem data leakage
- Cópia local: `../dataset_augmented/`

## Resultados principais

| Métrica (teste) | Valor |
|-----------------|-------|
| mAP@50 | 0,883 |
| mAP@50-95 | 0,690 |
| Recall | 0,918 |

Validação em diagramas reais (`real_diagrams/`): AWS/Azure com detecções parciais; GCP sem
generalização (fora do dataset de treino).

**Documentação completa:** [`docs/RESULTADOS.md`](docs/RESULTADOS.md)

## Setup rápido

```bash
# GPU Blackwell (RTX 5060 Ti): PyTorch CUDA 12.8
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt

# Pipeline completo em um diagrama
python src/modulo5_report/report_generator.py \
  --image real_diagrams/aws1.png \
  --md outputs/report/final.md --html outputs/report/final.html

# Módulos 3–5 em separado (aws1) — ver docs/RESULTADOS.md
python src/modulo3_detection/detector.py --image real_diagrams/aws1.png \
  --out outputs/real_eval/aws1_anotado.png --json
python src/modulo4_stride_engine/stride_engine.py \
  --archetypes "load_balancer,relational_db,user_actor" \
  --out outputs/real_eval/reports/aws1_stride.json --md outputs/real_eval/reports/aws1_stride.md
python src/modulo5_report/report_generator.py \
  --archetypes "load_balancer,relational_db,user_actor" \
  --md outputs/real_eval/reports/aws1_llm.md --html outputs/real_eval/reports/aws1_llm.html

# Validação em todos os diagramas reais
python scripts/validate_real.py --dir real_diagrams --out outputs/real_eval
```

## Módulo 6 — API + UI

```powershell
# Terminal admin (antes de treinar/inferir pesado na eGPU)
nvidia-smi -pl 120

# Ollama: se já estiver rodando como serviço, NÃO rode "ollama serve" de novo
ollama list   # confirmar llama3.1:8b

cd trabalho-final-fase5

# API → http://localhost:8000/docs  |  health → http://localhost:8000/health
python scripts/run_api.py

# Gradio → http://127.0.0.1:7860  (outro terminal)
python scripts/run_gradio.py
```

**Teste rápido via API (PowerShell — use `curl.exe`, não `curl`):**

```powershell
curl.exe -X POST "http://localhost:8000/api/v1/analyze" `
  -F "file=@real_diagrams/aws1.png" `
  -F "conf=0.25" `
  -F "use_llm=false" `
  -o outputs/real_eval/api_test.json
```

**Dica:** primeira requisição demora ~20s (carrega YOLO na GPU). Com LLM ligado, pode levar
vários minutos se o Ollama estiver em CPU.

**Guia operacional completo:** [`docs/RESULTADOS.md`](docs/RESULTADOS.md) (seção *Teste integrado*).

## Demo no Google Colab (link público temporário)

Notebook pronto para avaliação na nuvem — clone do repo, setup Ollama e Gradio com `share=True`
(link `*.gradio.live`):

1. Abra [`notebooks/colab_stride_demo.ipynb`](notebooks/colab_stride_demo.ipynb) no Colab
   (ou faça upload do arquivo).
2. **Runtime → GPU** (T4).
3. Execute as células em ordem; na última, copie o link **`gradio.live`** que aparece na saída.

Repositório clonado: [github.com/thiagonespereira/POSTECH-FIAP-FASE5](https://github.com/thiagonespereira/POSTECH-FIAP-FASE5)
(modelo YOLO já incluso — sem download extra).

## Estrutura

```
src/modulo1_data_prep/   # voc_to_yolo.py
src/modulo2_train_yolo/  # train.py
src/modulo3_detection/   # detector.py
src/modulo4_stride_engine/  # stride_engine.py
src/modulo5_report/      # report_generator.py
src/modulo6_api/         # pipeline.py, api.py, gradio_app.py
scripts/run_api.py
scripts/run_gradio.py
notebooks/colab_stride_demo.ipynb  # demo Colab + gradio.live
knowledge_base/          # stride_kb.json, class_to_archetype.json
models/component_detector.pt
real_diagrams/           # diagramas de teste (aws/azure/gcp)
outputs/                 # métricas, relatórios, overlays
```

## Hardware usado no treino

- Surface Pro 8 + eGPU RTX 5060 Ti (16 GB) via Thunderbolt 4
- Recomendado antes do treino (terminal admin): `nvidia-smi -pl 120`
