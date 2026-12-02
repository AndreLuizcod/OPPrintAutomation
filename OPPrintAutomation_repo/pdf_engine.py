# -*- coding: utf-8 -*-
"""Motor do OP Print Automation 0.4.

Lê os nestings do Lantek, localiza as OPs no(s) PDF(s) do Protheus (por página),
monta o plano de impressão (cada OP uma única vez dentro de cada espessura) e
grava o número # no topo da folha da OP.
"""
from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import pdfplumber
import pypdfium2 as pdfium
from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

OUT_DIRNAME = "processados"
# Número de OP do Protheus: "I" + dígitos, podendo terminar em letras/dígitos
# (ex.: I1564402204 e I15644019NZ). Não restringir a só dígitos: as OPs com letra
# no fim seriam ignoradas sem aviso.
OP_PATTERN = r"I\d{6,}[A-Z0-9]*"
OP_RE = re.compile(r"\b" + OP_PATTERN + r"\b", re.I)
OP_TOKEN = re.compile(OP_PATTERN, re.I)   # usar com fullmatch numa palavra
NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")

# Posição do carimbo na folha da OP (A4 retrato do Protheus): canto direito do campo
# "Observações", à esquerda do "Produto Pai". Alinhado pela DIREITA para que números
# com mais dígitos cresçam para a esquerda sem encostar no código do Produto Pai.
STAMP_RIGHT_X = 0.7355      # fração da largura da página
STAMP_BASELINE_Y = 0.09265  # fração da altura, medida a partir do topo
STAMP_FONT = "Helvetica-Bold"
STAMP_SIZE = 20
STAMP_MAX_WIDTH = 250       # pt; acima disso a fonte é reduzida

ST_PRINT = "IMPRIMIR"
ST_SKIP = "JÁ IMPRESSA"
ST_MISSING = "NÃO ENCONTRADA"
ST_AMBIGUOUS = "AMBÍGUA"


# ----------------------------------------------------------------------------
# Estruturas
# ----------------------------------------------------------------------------
@dataclass
class RowPlan:
    numero: str
    referencia: str
    op: str
    chapa: Optional[int] = None      # quantidade da peça nesta chapa
    total: Optional[int] = None      # quantidade total da peça no trabalho
    status: str = ""
    source: Optional[str] = None     # PDF da OP
    page: Optional[int] = None       # página (0-based) no PDF da OP
    op_qtd: Optional[float] = None
    op_espessura: Optional[float] = None
    acum: Optional[int] = None       # soma das chapas desta OP até este nesting (na espessura)
    note: str = ""                   # explicação curta da situação
    warnings: list = field(default_factory=list)


@dataclass
class Step:
    index: int
    path: str
    name: str
    thickness: Optional[float] = None
    material: str = ""
    job: str = ""
    rows: list = field(default_factory=list)
    error: str = ""
    # "arquivo::página" -> todos os # da espessura que usam essa folha (preenchido pelo plano)
    page_numbers: dict = field(default_factory=dict)

    @property
    def thickness_label(self):
        return "?" if self.thickness is None else f"{self.thickness:g} mm"

    def to_print(self):
        """Folhas de OP que serão impressas neste passo, na ordem do nesting.

        Cada folha aparece uma só vez; se mais de um # usa a mesma folha (na mesma
        espessura), todos são gravados nela.
        """
        items, seen = [], {}
        for r in self.rows:
            if r.status != ST_PRINT:
                continue
            key = (r.source, r.page)
            if key in seen:
                continue
            numbers = list(self.page_numbers.get(f"{r.source}::{r.page}") or [r.numero])
            item = {"path": r.source, "page": r.page, "op": r.op, "numbers": numbers}
            seen[key] = item
            items.append(item)
        return items

    @property
    def issues(self):
        out = [f"{self.name}: {self.error}"] if self.error else []
        for r in self.rows:
            if r.status in (ST_MISSING, ST_AMBIGUOUS):
                out.append(f"{self.name} #{r.numero} {r.op}: {r.status.lower()} — {r.note}")
        return out

    @property
    def warning_count(self):
        return sum(len(r.warnings) for r in self.rows)


@dataclass
class Plan:
    steps: list
    op_folder: str
    ops_indexed: int = 0

    def to_dict(self):
        return asdict(self)


# ----------------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------------
def natural_key(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", Path(name).stem)]


def _num(text):
    try:
        return float(text.replace(",", "."))
    except (ValueError, AttributeError):
        return None


def _squash(text):
    """O Lantek espaça as letras de alguns campos ("G a l v a n i z a d o")."""
    parts = text.split()
    return "".join(parts) if len(parts) > 2 and all(len(p) == 1 for p in parts) else text


def _center(w):
    return (w["x0"] + w["x1"]) / 2


def _vcenter(w):
    return (w["top"] + w["bottom"]) / 2


# ----------------------------------------------------------------------------
# Nesting (Lantek)
# ----------------------------------------------------------------------------
def _parse_thickness(page, words):
    """Espessura e material do cabeçalho do Lantek."""
    thickness, material = None, ""
    desc = next((w for w in words if w["text"].startswith("Descri") and w["top"] < 130 and w["x0"] < 300), None)
    if desc:
        y = _vcenter(desc)
        tempo = next((w for w in words if w["text"] == "Tempo" and abs(_vcenter(w) - y) < 6), None)
        limit = tempo["x0"] if tempo else page.width * 0.52
        row = sorted((w for w in words if abs(_vcenter(w) - y) < 6 and desc["x1"] < w["x0"] < limit),
                     key=lambda w: w["x0"])
        nums = [_num(w["text"]) for w in row if re.fullmatch(r"\d+(?:[.,]\d+)?", w["text"])]
        if len(nums) >= 3:
            thickness = nums[2]
        material = _squash(" ".join(w["text"] for w in row if w["text"].isalpha() and w["text"].lower() != "x"))
    if thickness is None:  # plano B: "#GALVANIZADA 2,70 x 3000 x 1210 mm."
        m = re.search(r"([\d.,]+)\s*x\s*[\d.,]+\s*x\s*[\d.,]+\s*mm", page.extract_text() or "", re.I)
        if m:
            thickness = _num(m.group(1))
    return (round(thickness, 3) if thickness is not None else None), material


def _parse_job(words):
    w = next((w for w in words if w["text"] == "Trabalho" and w["top"] < 130), None)
    if not w:
        return ""
    y = _vcenter(w)
    row = sorted((x for x in words if abs(_vcenter(x) - y) < 6 and x["x0"] > w["x1"] and x["x0"] < 480),
                 key=lambda x: x["x0"])
    return " ".join(x["text"] for x in row)


def read_nesting(path, index=0):
    """Lê um nesting do Lantek (PDF). Nunca levanta: erros ficam em Step.error."""
    path = Path(path)
    step = Step(index=index, path=str(path.resolve()), name=path.name)
    try:
        with pdfplumber.open(path) as pdf:
            for page_no, page in enumerate(pdf.pages):
                words = page.extract_words()
                if page_no == 0:
                    step.thickness, step.material = _parse_thickness(page, words)
                    step.job = _parse_job(words)
                hdr_ref = next((w for w in words if w["text"].startswith("Refer") and w["top"] > 300), None)
                hdr_y = _vcenter(hdr_ref) if hdr_ref else None
                col = {}
                if hdr_y is not None:
                    for key in ("Chapa", "Total"):
                        w = next((w for w in words if w["text"] == key and abs(_vcenter(w) - hdr_y) < 6), None)
                        if w:
                            col[key] = w["x0"]
                for op_w in (w for w in words if OP_TOKEN.fullmatch(w["text"])):
                    y = _vcenter(op_w)
                    same = [w for w in words if abs(_vcenter(w) - y) < 3.5]
                    refs = [w for w in same if w["x0"] < op_w["x0"] and
                            re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{4,}", w["text"], re.I)]
                    nums = [w for w in same if w["x0"] < 30 and re.fullmatch(r"\d{1,4}", w["text"])]
                    if not (refs and nums):
                        continue
                    right = sorted((w for w in same if w["x0"] > op_w["x1"] and re.fullmatch(r"\d+", w["text"])),
                                   key=lambda w: w["x0"])

                    def pick(key, fallback_i):
                        if key in col and right:
                            w = min(right, key=lambda w: abs(w["x0"] - col[key]))
                            if abs(w["x0"] - col[key]) < 25:
                                return int(w["text"])
                        return int(right[fallback_i]["text"]) if len(right) > fallback_i else None

                    step.rows.append(RowPlan(
                        numero=min(nums, key=lambda w: w["x0"])["text"],
                        referencia=max(refs, key=lambda w: w["x0"])["text"],
                        op=op_w["text"].upper(),
                        chapa=pick("Chapa", 0), total=pick("Total", 1)))
    except Exception as exc:  # PDF corrompido, protegido etc.
        step.error = f"não foi possível ler o PDF ({exc})"
        return step
    # linhas repetidas (mesma folha lida duas vezes) não contam
    seen, unique = set(), []
    for r in step.rows:
        key = (r.numero, r.op)
        if key not in seen:
            seen.add(key)
            unique.append(r)
    step.rows = unique
    if not step.rows:
        step.error = "não encontrei linhas na tabela (# / Referência / Ordem de Produção)"
    return step


# ----------------------------------------------------------------------------
# OPs (Protheus)
# ----------------------------------------------------------------------------
def collect_pdfs(sources):
    """Aceita uma pasta, um PDF, ou uma lista de pastas/PDFs. Devolve os PDFs, sem repetir."""
    if isinstance(sources, (str, Path)):
        sources = [sources]
    files, seen = [], set()
    for src in sources:
        p = Path(src)
        found = sorted(p.glob("*.pdf"), key=lambda x: natural_key(x.name)) if p.is_dir() else [p]
        for f in found:
            key = str(f.resolve())
            if key not in seen and f.suffix.lower() == ".pdf":
                seen.add(key)
                files.append(f)
    return files


def index_op_pdfs(folder, progress: Callable[[str], None] = None):
    """Indexa, por página, as OPs de todos os PDFs de OP (pasta, arquivo ou lista).

    Retorna {OP: [(arquivo, página0), ...]}. Uma mesma OP em mais de uma página é
    tratada como ambígua pelo plano.
    """
    index = {}
    files = collect_pdfs(folder)
    for f in files:
        try:
            doc = pdfium.PdfDocument(str(f))
        except Exception:
            continue
        try:
            total = len(doc)
            for i in range(total):
                page = doc[i]
                tp = page.get_textpage()
                try:
                    text = tp.get_text_range()
                finally:
                    tp.close()
                    page.close()
                if "Numero da OP" not in text and "Número da OP" not in text:
                    continue
                for op in set(m.upper() for m in OP_RE.findall(text)):
                    index.setdefault(op, []).append((str(f.resolve()), i))
                if progress and i % 50 == 0:
                    progress(f"Lendo {f.name}: página {i + 1} de {total}")
        finally:
            doc.close()
    return index


class _DetailReader:
    """Mantém abertos os PDFs de OP para ler quantidade/espessura sem reabrir a cada linha."""

    def __init__(self):
        self._pdfs = {}

    def words(self, path, page_idx):
        pdf = self._pdfs.get(path)
        if pdf is None:
            pdf = self._pdfs[path] = pdfplumber.open(path)
        return pdf.pages[page_idx].extract_words()

    def close(self):
        for pdf in self._pdfs.values():
            pdf.close()
        self._pdfs.clear()


def op_details(words, op):
    """Espessura e quantidade da OP, lidas pela posição (não depende da ordem do texto)."""
    op_w = next((w for w in words if w["text"].upper() == op), None)
    if not op_w:
        return None, None
    heads = [w for w in words if w["text"].startswith("Espess") and w["top"] > op_w["top"]]
    if not heads:
        return None, None
    h_esp = min(heads, key=lambda w: w["top"])
    h_qtd = next((w for w in words if w["text"].startswith("Quant") and abs(_vcenter(w) - _vcenter(h_esp)) < 4
                  and w["x0"] > h_esp["x0"]), None)
    value_row = [w for w in words if h_esp["bottom"] - 1 < w["top"] < h_esp["bottom"] + 14
                 and re.fullmatch(r"\d+(?:[.,]\d+)?", w["text"])]
    if not value_row:
        return None, None

    def nearest(h):
        if h is None:
            return None
        w = min(value_row, key=lambda w: abs(w["x0"] - h["x0"]))
        return _num(w["text"]) if abs(w["x0"] - h["x0"]) < 25 else None

    return nearest(h_esp), nearest(h_qtd)


# ----------------------------------------------------------------------------
# Plano
# ----------------------------------------------------------------------------
def build_plan(nesting_paths, op_folder, progress: Callable[[str], None] = None):
    """Monta o plano: um passo por nesting, na ordem dada.

    Regra: dentro de cada espessura, cada folha de OP é impressa uma única vez — no
    primeiro nesting (da ordem dada) em que aparece. Nos seguintes ela fica como
    "JÁ IMPRESSA".
    """
    say = progress or (lambda m: None)
    steps = []
    for i, p in enumerate(nesting_paths, start=1):
        say(f"Lendo nesting {Path(p).name}")
        steps.append(read_nesting(p, i))
    index = index_op_pdfs(op_folder, progress)
    detail = _DetailReader()
    printed = {}  # espessura -> {(arquivo, página): nome do nesting}
    try:
        for step in steps:
            say(f"Conferindo {step.name}")
            done = printed.setdefault(step.thickness, {})
            for row in step.rows:
                pages = sorted(set(index.get(row.op, [])))
                if not pages:
                    row.status, row.note = ST_MISSING, "OP não encontrada nos PDFs da pasta"
                    continue
                if len(pages) > 1:
                    row.status = ST_AMBIGUOUS
                    row.note = f"OP em {len(pages)} páginas ({', '.join(Path(p).name + ' p.' + str(n + 1) for p, n in pages[:3])})"
                    continue
                row.source, row.page = pages[0]
                try:
                    esp, qtd = op_details(detail.words(row.source, row.page), row.op)
                except Exception:
                    esp = qtd = None
                row.op_espessura, row.op_qtd = esp, qtd
                if qtd is not None and row.total is not None and abs(qtd - row.total) > 1e-6:
                    row.warnings.append(f"Total do nesting ({row.total}) ≠ Qtd da OP ({qtd:g})")
                if (esp and step.thickness is not None and abs(esp - step.thickness) > 0.01):
                    row.warnings.append(f"Espessura da OP ({esp:g}) ≠ nesting ({step.thickness:g})")
                key = (row.source, row.page)
                if key in done and done[key] != step.name:
                    row.status, row.note = ST_SKIP, f"impressa no nesting {done[key]}"
                else:
                    done.setdefault(key, step.name)
                    row.status, row.note = ST_PRINT, ""
    finally:
        detail.close()

    # Conferências que dependem de olhar a espessura inteira:
    #  - acumulado: soma das chapas de cada OP até o nesting atual (no fim deve dar o Total);
    #  - # de cada folha: todos os # da espessura que usam a mesma folha vão carimbados nela.
    acum_by_group, numbers_by_group = {}, {}
    for step in steps:
        acum = acum_by_group.setdefault(step.thickness, {})
        nums = numbers_by_group.setdefault(step.thickness, {})
        for row in step.rows:
            if row.chapa is not None:
                acum[row.op] = acum.get(row.op, 0) + row.chapa
                row.acum = acum[row.op]
                if row.total is not None and row.acum > row.total:
                    row.warnings.append(f"Soma das chapas ({row.acum}) passa do Total ({row.total})")
            if row.source is not None:
                lst = nums.setdefault(f"{row.source}::{row.page}", [])
                if row.numero not in lst:
                    lst.append(row.numero)
    for step in steps:
        step.page_numbers = numbers_by_group.get(step.thickness, {})
    # # diferente para a mesma OP entre nestings -> aviso
    first_number = {}
    for step in steps:
        for row in step.rows:
            if row.source is None:
                continue
            k = (step.thickness, row.op)
            if k in first_number and first_number[k][0] != row.numero:
                row.warnings.append(f"# diferente do nesting {first_number[k][1]} (#{first_number[k][0]})")
            first_number.setdefault(k, (row.numero, step.name))
    first_src = collect_pdfs(op_folder)
    return Plan(steps=steps, op_folder=str(first_src[0].parent.resolve()) if first_src else "",
                ops_indexed=len(index))


# ----------------------------------------------------------------------------
# Carimbo e saída
# ----------------------------------------------------------------------------
def stamp_text(numbers):
    return " ".join(f"#{n}" for n in numbers)


def _overlay(width, height, left, bottom, text):
    size = STAMP_SIZE
    w = stringWidth(text, STAMP_FONT, size)
    if w > STAMP_MAX_WIDTH:
        size = STAMP_SIZE * STAMP_MAX_WIDTH / w
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(left + width, bottom + height))
    c.setFont(STAMP_FONT, size)
    c.setFillColorRGB(0, 0, 0)
    c.drawRightString(left + width * STAMP_RIGHT_X,
                      bottom + height - height * STAMP_BASELINE_Y, text)
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def write_stamped_pdf(items, destination):
    """Gera um PDF com as folhas de OP (na ordem de `items`) já com o # gravado."""
    readers, used, writer = {}, set(), PdfWriter()
    for it in items:
        key = (it["path"], it["page"])
        if key in used:
            # o pypdf reaproveita o mesmo objeto para a mesma página de origem; para não
            # misturar carimbos (não ocorre no fluxo normal), relê o arquivo.
            reader = PdfReader(it["path"])
        else:
            reader = readers.get(it["path"])
            if reader is None:
                reader = readers[it["path"]] = PdfReader(it["path"])
        used.add(key)
        # carimba a CÓPIA da página dentro do writer, nunca a página do PDF original
        page = writer.add_page(reader.pages[it["page"]])
        box = page.mediabox
        page.merge_page(_overlay(float(box.width), float(box.height),
                                 float(box.left), float(box.bottom), stamp_text(it["numbers"])))
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "wb") as fh:
        writer.write(fh)
    return str(Path(destination).resolve())


def prepare_step(step, output_folder):
    """Grava o # nas OPs do passo. Retorna {'nesting': pdf, 'ops': pdf|None, 'count': n}."""
    out = Path(output_folder)
    out.mkdir(parents=True, exist_ok=True)
    items = step.to_print()
    ops_pdf = None
    if items:
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(step.name).stem).strip("_")
        ops_pdf = write_stamped_pdf(items, out / f"{step.index:02d}_{stem}_OPs.pdf")
    return {"nesting": step.path, "ops": ops_pdf, "count": len(items)}


def log_event(output_folder, event: dict):
    out = Path(output_folder)
    out.mkdir(parents=True, exist_ok=True)
    event = {"quando": datetime.now().isoformat(timespec="seconds"), **event}
    with open(out / "registro.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")


def default_output_folder(op_folder):
    """Pasta de saída padrão: 'processados' ao lado das OPs (aceita pasta, arquivo ou lista)."""
    first = op_folder[0] if isinstance(op_folder, (list, tuple)) else op_folder
    base = Path(first)
    return str((base if base.is_dir() else base.parent) / OUT_DIRNAME)


def render_page_image(path, page_index, dpi=200):
    """Renderiza uma página do PDF como imagem RGB (PIL) para a impressão."""
    doc = pdfium.PdfDocument(str(path))
    try:
        page = doc[page_index]
        try:
            return page.render(scale=dpi / 72).to_pil().convert("RGB")
        finally:
            page.close()
    finally:
        doc.close()


def page_count(path):
    doc = pdfium.PdfDocument(str(path))
    try:
        return len(doc)
    finally:
        doc.close()
