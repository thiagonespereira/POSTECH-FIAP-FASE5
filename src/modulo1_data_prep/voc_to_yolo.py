"""
Modulo 1 - Preparacao de dados
Prepara o dataset para treino YOLO, gerando split train/val/test e o data.yaml.

Suporta dois formatos de entrada:
1) VOC/XML  -> converte para YOLO (.txt)
2) YOLO/TXT -> valida e reaproveita os labels existentes

Estrategia de armazenamento:
    Para evitar duplicar ~32 GB de imagens, os arquivos de label (.txt) sao
    gravados NA MESMA PASTA das imagens (dataset_augmented). O Ultralytics
    resolve o label no mesmo diretorio da imagem quando o caminho nao contem
    uma subpasta "images". O split e feito via listas de caminhos
    (train.txt / val.txt / test.txt) em data/yolo/.

Uso:
    python src/modulo1_data_prep/voc_to_yolo.py
    python src/modulo1_data_prep/voc_to_yolo.py --val 0.1 --test 0.1 --seed 42
    python src/modulo1_data_prep/voc_to_yolo.py --dataset "C:/.../dataset_augmented"
"""

from __future__ import annotations

import argparse
import json
import random
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

try:
    from tqdm import tqdm
except ImportError:  # fallback sem dependencia
    def tqdm(it, **kwargs):
        return it

# Raiz do projeto: .../trabalho-final-fase5
BASE_DIR = Path(__file__).resolve().parents[2]
# O dataset fica na raiz do repositorio (irmao de trabalho-final-fase5)
DEFAULT_DATASET = BASE_DIR.parent / "dataset_augmented"
DEFAULT_OUT = BASE_DIR / "data" / "yolo"

IMG_EXTS = (".png", ".jpg", ".jpeg", ".PNG", ".JPG", ".JPEG")
# Remove sufixo de augmentation (_aug_N) e indice (_0000) para obter a classe "primaria"
_PRIMARY_RE = re.compile(r"_aug_\d+$")
_INDEX_RE = re.compile(r"_\d{4}$")
_AUG_SUFFIX_RE = re.compile(
    r"_(blur1|bw|contrast|degrade80|gamma_hi|gamma_lo|jpeg50|noise6|sharp)$",
    flags=re.IGNORECASE,
)


def parse_voc(xml_path: Path):
    """Le um XML PASCAL VOC e retorna (largura, altura, [(nome, xmin, ymin, xmax, ymax)])."""
    root = ET.parse(xml_path).getroot()
    size = root.find("size")
    width = int(float(size.findtext("width")))
    height = int(float(size.findtext("height")))

    objects = []
    for obj in root.findall("object"):
        name = (obj.findtext("name") or "").strip()
        box = obj.find("bndbox")
        if name == "" or box is None:
            continue
        xmin = float(box.findtext("xmin"))
        ymin = float(box.findtext("ymin"))
        xmax = float(box.findtext("xmax"))
        ymax = float(box.findtext("ymax"))
        objects.append((name, xmin, ymin, xmax, ymax))
    return width, height, objects


def parse_yolo_line(line: str):
    """Le uma linha YOLO e devolve (class_id, cx, cy, w, h) ou None se invalida."""
    parts = line.strip().split()
    if len(parts) < 5:
        return None
    try:
        cls = int(parts[0])
        cx, cy, w, h = map(float, parts[1:5])
    except ValueError:
        return None
    return cls, cx, cy, w, h


def infer_image_from_xml(xml_path: Path) -> Path | None:
    """Retorna a imagem correspondente ao XML (primeira extensao encontrada)."""
    for ext in IMG_EXTS:
        p = xml_path.with_suffix(ext)
        if p.exists():
            return p
    return None


def load_names_from_yaml(yaml_path: Path) -> list[str]:
    """Le os nomes de classe de um data.yaml simples (com bloco names:)."""
    if not yaml_path.exists():
        return []
    names: dict[int, str] = {}
    in_names = False
    for raw in yaml_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("names:"):
            in_names = True
            continue
        if in_names:
            m = re.match(r"^(\d+)\s*:\s*(.+)$", line)
            if not m:
                continue
            idx = int(m.group(1))
            val = m.group(2).strip().strip("'").strip('"')
            names[idx] = val
    if not names:
        return []
    return [names[i] for i in range(max(names) + 1)]


def scan_classes(xml_files: list[Path]) -> list[str]:
    """Varre todos os XML e retorna a lista ordenada (estavel) de classes."""
    names: set[str] = set()
    for xml in tqdm(xml_files, desc="Escaneando classes"):
        try:
            _, _, objs = parse_voc(xml)
        except ET.ParseError:
            continue
        for name, *_ in objs:
            names.add(name)
    return sorted(names)


def voc_objects_to_yolo(objects, width: int, height: int, class_to_idx: dict[str, int]):
    """Converte objetos VOC (abs) para linhas YOLO normalizadas. Retorna (linhas, n_invalidos)."""
    lines, invalid = [], 0
    for name, xmin, ymin, xmax, ymax in objects:
        if name not in class_to_idx:
            invalid += 1
            continue
        # Corrige inversoes e faz clamp aos limites da imagem
        x1, x2 = sorted((xmin, xmax))
        y1, y2 = sorted((ymin, ymax))
        x1 = max(0.0, min(x1, width))
        x2 = max(0.0, min(x2, width))
        y1 = max(0.0, min(y1, height))
        y2 = max(0.0, min(y2, height))
        bw, bh = x2 - x1, y2 - y1
        if bw <= 1 or bh <= 1 or width <= 0 or height <= 0:
            invalid += 1
            continue
        cx = (x1 + x2) / 2.0 / width
        cy = (y1 + y2) / 2.0 / height
        nw = bw / width
        nh = bh / height
        lines.append(f"{class_to_idx[name]} {cx:.6f} {cy:.6f} {nw:.6f} {nh:.6f}")
    return lines, invalid


def base_key(stem: str) -> str:
    """Deriva a 'base' (layout unico) removendo o sufixo de augmentation (_aug_N)."""
    s = _PRIMARY_RE.sub("", stem)
    s = _AUG_SUFFIX_RE.sub("", s)
    return s


def primary_key(stem: str) -> str:
    """Deriva a classe 'primaria' do nome do arquivo (para estratificar o split)."""
    provider_match = re.search(r"(aws|azure|gcp)_", stem, flags=re.IGNORECASE)
    if provider_match:
        return provider_match.group(1).lower()
    s = _PRIMARY_RE.sub("", stem)   # remove _aug_N
    s = _INDEX_RE.sub("", s)         # remove _NNNN
    return s


def group_aware_split(images: list[Path], val: float, test: float, seed: int,
                      train_augs_per_base: int, eval_augs_per_base: int):
    """
    Split GROUP-AWARE: todas as augmentacoes de uma mesma base ficam no mesmo
    conjunto (evita data leakage). A divisao e feita sobre as BASES, estratificada
    pela classe primaria do nome do arquivo.

    - train_augs_per_base: nº de augs por base no train (0 = todas)
    - eval_augs_per_base:  nº de augs por base no val/test (0 = todas)
    Retorna (train, val, test, n_bases_por_split).
    """
    base_to_imgs: dict[str, list[Path]] = defaultdict(list)
    for img in images:
        base_to_imgs[base_key(img.stem)].append(img)

    prim_to_bases: dict[str, list[str]] = defaultdict(list)
    for base in base_to_imgs:
        prim_to_bases[primary_key(base)].append(base)

    rng = random.Random(seed)
    train_bases, val_bases, test_bases = [], [], []
    for _, bases in sorted(prim_to_bases.items()):
        bases = sorted(bases)
        rng.shuffle(bases)
        n = len(bases)
        n_test = int(round(n * test))
        n_val = int(round(n * val))
        test_bases += bases[:n_test]
        val_bases += bases[n_test:n_test + n_val]
        train_bases += bases[n_test + n_val:]

    def collect(bases: list[str], k: int) -> list[Path]:
        out: list[Path] = []
        for b in bases:
            imgs = sorted(base_to_imgs[b])
            out += imgs if k <= 0 else imgs[:k]
        return out

    train = collect(train_bases, train_augs_per_base)
    val_set = collect(val_bases, eval_augs_per_base)
    test_set = collect(test_bases, eval_augs_per_base)
    n_bases = {"train": len(train_bases), "val": len(val_bases), "test": len(test_bases)}
    return train, val_set, test_set, n_bases


def write_list(path: Path, images: list[Path]):
    path.write_text("\n".join(str(p.resolve()) for p in images) + "\n", encoding="utf-8")


def write_data_yaml(out_dir: Path, classes: list[str]):
    """Gera data.yaml apontando para as listas de caminhos e com os nomes das classes."""
    lines = [
        "# Gerado por voc_to_yolo.py (Modulo 1)",
        f"train: {(out_dir / 'train.txt').resolve().as_posix()}",
        f"val: {(out_dir / 'val.txt').resolve().as_posix()}",
        f"test: {(out_dir / 'test.txt').resolve().as_posix()}",
        f"nc: {len(classes)}",
        "names:",
    ]
    for i, name in enumerate(classes):
        lines.append(f"  {i}: {json.dumps(name, ensure_ascii=False)}")
    (out_dir / "data.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Prepara dataset YOLO (VOC->YOLO ou YOLO nativo)")
    parser.add_argument("--dataset", type=str, default=str(DEFAULT_DATASET),
                        help="Pasta do dataset (com .xml ou labels .txt)")
    parser.add_argument("--out", type=str, default=str(DEFAULT_OUT), help="Pasta de saida (listas + data.yaml)")
    parser.add_argument("--val", type=float, default=0.1, help="Fracao de BASES para validacao")
    parser.add_argument("--test", type=float, default=0.1, help="Fracao de BASES para teste")
    parser.add_argument("--seed", type=int, default=42, help="Semente do shuffle")
    parser.add_argument("--train-augs-per-base", type=int, default=0,
                        help="Nº de augmentacoes por base no TRAIN (0 = todas)")
    parser.add_argument("--eval-augs-per-base", type=int, default=1,
                        help="Nº de augmentacoes por base no VAL/TEST (0 = todas)")
    parser.add_argument("--limit", type=int, default=0, help="Limita N imagens (debug; 0 = todas)")
    args = parser.parse_args()

    dataset = Path(args.dataset).resolve()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("MODULO 1 - PREPARACAO DE DADOS")
    print("=" * 60)
    print(f"Dataset: {dataset}")
    print(f"Saida:   {out_dir}")

    xml_files = sorted(dataset.glob("*.xml"))
    yolo_mode = len(xml_files) == 0

    class_counts: Counter[str] = Counter()
    total_objs = 0
    total_invalid = 0
    valid_images: list[Path] = []
    missing_images = 0
    classes: list[str] = []

    if not yolo_mode:
        if args.limit:
            xml_files = xml_files[: args.limit]
        print(f"Modo: VOC/XML ({len(xml_files)} anotacoes)")
        # 1) Lista de classes (estavel, ordenada)
        classes = scan_classes(xml_files)
        class_to_idx = {name: i for i, name in enumerate(classes)}

        # 2) Conversao + escrita dos labels (na mesma pasta da imagem)
        for xml in tqdm(xml_files, desc="Convertendo"):
            img_path = infer_image_from_xml(xml)
            if img_path is None:
                missing_images += 1
                continue
            try:
                width, height, objects = parse_voc(xml)
            except ET.ParseError:
                continue
            yolo_lines, invalid = voc_objects_to_yolo(objects, width, height, class_to_idx)
            total_invalid += invalid
            for name, *_ in objects:
                class_counts[name] += 1
            total_objs += len(objects)
            # Grava o label .txt ao lado da imagem (mesmo basename)
            img_path.with_suffix(".txt").write_text(
                "\n".join(yolo_lines) + ("\n" if yolo_lines else ""), encoding="utf-8"
            )
            valid_images.append(img_path)

        print(f"Imagens convertidas: {len(valid_images)}")
        print(f"Objetos totais: {total_objs} | boxes invalidos descartados: {total_invalid}")
        if missing_images:
            print(f"[AVISO] {missing_images} XML sem imagem correspondente (ignorados)")
    else:
        # Dataset ja esta em YOLO: validamos labels e montamos listas/split.
        print("Modo: YOLO/TXT (sem conversao)")
        imgs = []
        for ext in IMG_EXTS:
            imgs.extend(dataset.glob(f"*{ext}"))
        imgs = sorted(set(imgs))
        if args.limit:
            imgs = imgs[: args.limit]
        if not imgs:
            raise SystemExit(f"[ERRO] Nenhuma imagem encontrada em {dataset}")

        # tenta carregar nomes de classe do data_source.yaml/data.yaml
        source_yaml = dataset / "data_source.yaml"
        if not source_yaml.exists():
            source_yaml = dataset / "data.yaml"
        classes = load_names_from_yaml(source_yaml)

        max_cls = -1
        for img in tqdm(imgs, desc="Validando labels YOLO"):
            label = img.with_suffix(".txt")
            if not label.exists():
                missing_images += 1
                continue
            lines = [ln for ln in label.read_text(encoding="utf-8").splitlines() if ln.strip()]
            valid = True
            for ln in lines:
                parsed = parse_yolo_line(ln)
                if parsed is None:
                    total_invalid += 1
                    valid = False
                    continue
                cls, cx, cy, w, h = parsed
                max_cls = max(max_cls, cls)
                if cls < 0 or w <= 0 or h <= 0:
                    total_invalid += 1
                    valid = False
                    continue
                # coordinates are expected normalized in [0,1]
                if not (0 <= cx <= 1 and 0 <= cy <= 1 and 0 < w <= 1 and 0 < h <= 1):
                    total_invalid += 1
                    valid = False
                    continue
            if valid:
                valid_images.append(img)
                for ln in lines:
                    parsed = parse_yolo_line(ln)
                    if parsed is None:
                        continue
                    cls = parsed[0]
                    cname = classes[cls] if 0 <= cls < len(classes) else f"class_{cls}"
                    class_counts[cname] += 1
                    total_objs += 1

        if max_cls >= 0 and not classes:
            classes = [f"class_{i}" for i in range(max_cls + 1)]
        elif max_cls >= 0 and len(classes) <= max_cls:
            classes += [f"class_{i}" for i in range(len(classes), max_cls + 1)]
        print(f"Imagens validadas: {len(valid_images)}")
        print(f"Objetos totais: {total_objs} | linhas invalidas: {total_invalid}")
        if missing_images:
            print(f"[AVISO] {missing_images} imagem(ns) sem label .txt")

    if not classes:
        raise SystemExit("[ERRO] Nao foi possivel determinar a lista de classes.")
    (out_dir / "classes.txt").write_text("\n".join(classes) + "\n", encoding="utf-8")
    print(f"Classes: {len(classes)}")

    # 3) Split GROUP-AWARE (por base, sem leakage entre augmentacoes)
    train, val_set, test_set, n_bases = group_aware_split(
        valid_images, args.val, args.test, args.seed,
        args.train_augs_per_base, args.eval_augs_per_base,
    )
    write_list(out_dir / "train.txt", train)
    write_list(out_dir / "val.txt", val_set)
    write_list(out_dir / "test.txt", test_set)
    print(f"Bases por split -> train: {n_bases['train']} | val: {n_bases['val']} | test: {n_bases['test']}")
    print(f"Imagens por split -> train: {len(train)} | val: {len(val_set)} | test: {len(test_set)}")
    print(f"(train usa {'todas' if args.train_augs_per_base <= 0 else args.train_augs_per_base} augs/base; "
          f"val/test usam {'todas' if args.eval_augs_per_base <= 0 else args.eval_augs_per_base} aug/base)")

    # 4) data.yaml
    write_data_yaml(out_dir, classes)
    print(f"data.yaml gerado em: {out_dir / 'data.yaml'}")

    # 5) Estatisticas
    rare = {c: class_counts.get(c, 0) for c in classes if class_counts.get(c, 0) < 50}
    stats = {
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "dataset": str(dataset),
        "num_classes": len(classes),
        "num_imagens": len(valid_images),
        "num_objetos": total_objs,
        "boxes_invalidos_descartados": total_invalid,
        "xml_sem_imagem_ou_imagem_sem_label": missing_images,
        "split_strategy": "group_aware_por_base (sem leakage entre augmentacoes)",
        "input_mode": "yolo_txt" if yolo_mode else "voc_xml",
        "train_augs_per_base": args.train_augs_per_base or "todas",
        "eval_augs_per_base": args.eval_augs_per_base or "todas",
        "bases_por_split": n_bases,
        "split": {"train": len(train), "val": len(val_set), "test": len(test_set)},
        "objetos_por_classe": dict(sorted(class_counts.items(), key=lambda kv: -kv[1])),
        "classes_raras_(<50_objetos)": rare,
    }
    (out_dir / "dataset_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Estatisticas em: {out_dir / 'dataset_stats.json'}")
    if rare:
        print(f"[AVISO] {len(rare)} classe(s) com <50 objetos (podem treinar mal): "
              f"{', '.join(list(rare)[:8])}{'...' if len(rare) > 8 else ''}")
    print("\n[DONE] Modulo 1 concluido.")


if __name__ == "__main__":
    main()
