# -*- coding: utf-8 -*-
"""Interface gráfica do OP Print Automation 0.4.

Fluxo: selecionar nestings + OPs -> Analisar -> para cada nesting (em ordem):
conferir, gravar o # nas OPs e imprimir (nesting primeiro, depois as OPs) -> próximo.
"""
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRect, QSettings, QSize, Qt, QThread, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QIcon, QImage, QPageLayout, QPageSize, QPainter, QPixmap,
)
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QProgressDialog, QPushButton, QScrollArea, QStackedWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

import pdf_engine as engine

APP_TITLE = "OP Print Automation"
VERSION = "0.5"


def resource_path(name):
    """Caminho de um arquivo que acompanha o app (funciona no .py e no .exe do PyInstaller)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return str(base / name)

DARK = """
QWidget { background:#101827; color:#E8EEF7; font-family:'Segoe UI'; font-size:10pt; }
QFrame#Sidebar { background:#172437; border:0; }
QFrame#Card { background:#1B293D; border:1px solid #2A3A52; border-radius:14px; }
QLabel#Muted { color:#9AAAC0; }
QLabel#PageTitle { font-size:22pt; font-weight:700; }
QPushButton { background:#263850; border:1px solid #354B67; border-radius:9px; padding:10px 14px; color:#EAF1FA; }
QPushButton:hover { background:#314966; }
QPushButton:disabled { color:#6D7C92; background:#1B2A3E; }
QPushButton#Primary { background:#3478D4; border:0; color:white; font-weight:600; }
QPushButton#Primary:hover { background:#4389E8; }
QPushButton#Primary:disabled { background:#2A4468; color:#8FA3BD; }
QPushButton#Nav { text-align:left; background:transparent; border:0; padding:12px; color:#C4D0E0; }
QPushButton#Nav:checked { background:#263F5E; color:white; border-radius:8px; }
QLineEdit, QComboBox { background:#111D2D; border:1px solid #34465E; border-radius:8px; padding:9px; color:#EAF1FA; }
QListWidget { background:#172437; border:1px solid #2A3A52; border-radius:10px; padding:4px; }
QListWidget::item { padding:8px; border-radius:6px; }
QListWidget::item:selected { background:#263F5E; color:white; }
QTableWidget { background:#172437; alternate-background-color:#1B2B40; border:1px solid #2A3A52; border-radius:10px; gridline-color:#2A3A52; }
QHeaderView::section { background:#22344B; color:#C9D5E4; border:0; padding:9px; font-weight:600; }
QTableWidget::item { padding:7px; }
"""
LIGHT = """
QWidget { background:#F3F6FA; color:#1D2939; font-family:'Segoe UI'; font-size:10pt; }
QFrame#Sidebar { background:#FFFFFF; border:0; }
QFrame#Card { background:#FFFFFF; border:1px solid #E0E7EF; border-radius:14px; }
QLabel#Muted { color:#667085; }
QLabel#PageTitle { font-size:22pt; font-weight:700; }
QPushButton { background:#FFFFFF; border:1px solid #D5DEE9; border-radius:9px; padding:10px 14px; color:#243247; }
QPushButton:hover { background:#EAF0F7; }
QPushButton:disabled { color:#A0AABB; background:#EEF2F7; }
QPushButton#Primary { background:#3478D4; border:0; color:white; font-weight:600; }
QPushButton#Primary:hover { background:#2869C0; }
QPushButton#Primary:disabled { background:#A9C4E8; color:#F3F6FA; }
QPushButton#Nav { text-align:left; background:transparent; border:0; padding:12px; color:#475467; }
QPushButton#Nav:checked { background:#E8F1FC; color:#1D5FAF; border-radius:8px; }
QLineEdit, QComboBox { background:#FFFFFF; border:1px solid #D5DEE9; border-radius:8px; padding:9px; color:#1D2939; }
QListWidget { background:#FFFFFF; border:1px solid #E0E7EF; border-radius:10px; padding:4px; }
QListWidget::item { padding:8px; border-radius:6px; }
QListWidget::item:selected { background:#E8F1FC; color:#1D5FAF; }
QTableWidget { background:#FFFFFF; alternate-background-color:#F7F9FC; border:1px solid #E0E7EF; border-radius:10px; gridline-color:#E7ECF2; }
QHeaderView::section { background:#EDF2F7; color:#475467; border:0; padding:9px; font-weight:600; }
QTableWidget::item { padding:7px; }
"""

# Cores de texto da conferência (legíveis nos dois temas)
COLOR_SKIP = "#8A97A8"
COLOR_PROBLEM = "#E5484D"
COLOR_WARN = "#E08A00"
COLOR_OK = "#2FA66A"

STATE_ICON = {"": "○", "atual": "▶", "impresso": "✓", "gerado": "✓", "pulado": "⏭", "erro": "⚠"}


# ----------------------------------------------------------------------------
# Impressão
# ----------------------------------------------------------------------------
def available_printers():
    try:
        return list(QPrinterInfo.availablePrinterNames())
    except Exception:
        return []


def default_printer_name():
    try:
        return QPrinterInfo.defaultPrinterName()
    except Exception:
        return ""


class PrintCancelled(Exception):
    """O operador cancelou a impressão."""


class PrintJobControl:
    """Janela de andamento da impressão, com botão Cancelar."""

    def __init__(self, parent, total_pages):
        self.dialog = QProgressDialog("Enviando para a impressora...", "Cancelar", 0, total_pages, parent)
        self.dialog.setWindowTitle(APP_TITLE)
        self.dialog.setWindowModality(Qt.WindowModal)
        self.dialog.setMinimumDuration(0)
        self.dialog.setAutoClose(False)
        self.dialog.setAutoReset(False)
        self.dialog.setValue(0)
        self.done = 0

    def set_label(self, text):
        self.dialog.setLabelText(text)

    def cancelled(self):
        QApplication.processEvents()
        return bool(self.dialog.wasCanceled())

    def page_done(self):
        self.done += 1
        self.dialog.setValue(self.done)

    def close(self):
        self.dialog.close()


def print_pdf(path, printer_name, doc_title, control=None):
    """Envia todas as páginas de um PDF para a impressora (A4, ajustado à área útil).

    A orientação (retrato/paisagem) vem da primeira página: o nesting é paisagem e o
    PDF das OPs é retrato, por isso cada um sai como um trabalho de impressão separado.
    Com `control`, o operador pode cancelar entre as páginas (levanta PrintCancelled).
    """
    total = engine.page_count(path)
    info = None
    for candidate in QPrinterInfo.availablePrinters():
        if candidate.printerName() == printer_name:
            info = candidate
            break
    if info is None:
        info = QPrinterInfo.defaultPrinter()
    if info is None or info.isNull():
        raise RuntimeError("Nenhuma impressora disponível. Escolha uma em Configurações.")

    printer = QPrinter(info, QPrinter.PrinterMode.HighResolution)
    printer.setDocName(doc_title)
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    printer.setFullPage(False)

    painter = QPainter()
    started = False
    try:
        for i in range(total):
            if control and control.cancelled():
                if started:
                    printer.abort()
                raise PrintCancelled()
            pil = engine.render_page_image(path, i, 200)
            data = pil.tobytes()
            image = QImage(data, pil.width, pil.height, pil.width * 3, QImage.Format.Format_RGB888).copy()
            if i == 0:
                landscape = image.width() > image.height()
                printer.setPageOrientation(QPageLayout.Orientation.Landscape if landscape
                                           else QPageLayout.Orientation.Portrait)
                if not painter.begin(printer):
                    raise RuntimeError("Não foi possível iniciar a impressão na impressora selecionada.")
                started = True
            else:
                printer.newPage()
            area = painter.viewport()
            size = image.size().scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
            x = area.x() + (area.width() - size.width()) // 2
            y = area.y() + (area.height() - size.height()) // 2
            painter.drawImage(QRect(x, y, size.width(), size.height()), image)
            if control:
                control.page_done()
    finally:
        if started:
            painter.end()


# ----------------------------------------------------------------------------
# Análise em segundo plano
# ----------------------------------------------------------------------------
class AnalysisCancelled(Exception):
    pass


class AnalysisThread(QThread):
    progress = Signal(str)
    completed = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, nestings, op_sources):
        super().__init__()
        self.nestings, self.op_sources = nestings, op_sources
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def _report(self, message):
        # o motor chama esta função a cada nesting/arquivo/50 páginas: ponto de parada seguro
        if self._cancel:
            raise AnalysisCancelled()
        self.progress.emit(message)

    def run(self):
        try:
            plan = engine.build_plan(self.nestings, self.op_sources, self._report)
            if self._cancel:
                raise AnalysisCancelled()
            self.completed.emit(plan)
        except AnalysisCancelled:
            self.cancelled.emit()
        except Exception as exc:  # mostra a mensagem em vez de fechar o app
            self.failed.emit(str(exc))


# ----------------------------------------------------------------------------
# Prévia do que será impresso
# ----------------------------------------------------------------------------
class PreviewDialog(QDialog):
    """Mostra, página por página, exatamente o que vai para a impressora.

    As OPs são lidas do PDF já carimbado (o # aparece como será impresso).
    Aceitar = imprimir; Cancelar = não imprime nada.
    """

    def __init__(self, parent, step, package, confirm_text, preview_only=False):
        super().__init__(parent)
        self.setWindowTitle(f"Prévia — {step.name}")
        self.resize(1120, 800)
        self.items = []          # (rótulo, pdf, página)
        n_nesting = engine.page_count(package["nesting"])
        for i in range(n_nesting):
            suffix = f" (pág. {i + 1})" if n_nesting > 1 else ""
            self.items.append((f"Nesting  {step.name}{suffix}", package["nesting"], i))
        if package["ops"]:
            for k, item in enumerate(step.to_print()):
                numbers = " ".join("#" + n for n in item["numbers"])
                self.items.append((f"OP {item['op']}   {numbers}", package["ops"], k))
        self._pixmap = None

        layout = QVBoxLayout(self)
        n_ops = len(self.items) - n_nesting
        head = QLabel(f"Será impresso: nesting {step.name} ({step.thickness_label}) + {n_ops} folha(s) de OP.")
        head.setStyleSheet("font-size:12pt;font-weight:650;")
        layout.addWidget(head)
        if not n_ops:
            note = QLabel("Nenhuma OP nova neste nesting: só o nesting será impresso.")
            note.setObjectName("Muted")
            layout.addWidget(note)

        body = QHBoxLayout()
        self.list = QListWidget(); self.list.setFixedWidth(290)
        for label, _, _ in self.items:
            self.list.addItem(label)
        self.list.currentRowChanged.connect(self._show)
        body.addWidget(self.list)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True)
        self.view = QLabel(); self.view.setAlignment(Qt.AlignCenter)
        self.scroll.setWidget(self.view)
        body.addWidget(self.scroll, 1)
        layout.addLayout(body, 1)

        buttons = QHBoxLayout(); buttons.addStretch(1)
        if preview_only:
            close = QPushButton("Fechar"); close.clicked.connect(self.reject); buttons.addWidget(close)
        else:
            cancel = QPushButton("Cancelar"); cancel.clicked.connect(self.reject)
            ok = QPushButton(confirm_text); ok.setObjectName("Primary"); ok.clicked.connect(self.accept)
            buttons.addWidget(cancel); buttons.addWidget(ok)
        layout.addLayout(buttons)
        self.list.setCurrentRow(0)

    def _show(self, row):
        if not 0 <= row < len(self.items):
            return
        _, path, page = self.items[row]
        pil = engine.render_page_image(path, page, 130)
        data = pil.tobytes()
        image = QImage(data, pil.width, pil.height, pil.width * 3, QImage.Format.Format_RGB888).copy()
        self._pixmap = QPixmap.fromImage(image)
        self._fit()

    def _fit(self):
        if self._pixmap is None:
            return
        area = self.scroll.viewport().size()
        self.view.setPixmap(self._pixmap.scaled(max(area.width() - 12, 100), max(area.height() - 12, 100),
                                                Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()


# ----------------------------------------------------------------------------
# Janela principal
# ----------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_TITLE} {VERSION}")
        self.resize(1280, 820)
        self.setMinimumSize(1040, 680)
        self.settings = QSettings("GranFinale", "OPPrintAutomation")
        self.nestings = []
        self.op_sources = []
        self.plan = None
        self.current = 0
        self.state = {}            # índice do passo -> "", "impresso", "gerado", "pulado"
        self.out_base = ""         # pasta 'processados' (registro.jsonl fica aqui)
        self.run_folder = ""       # subpasta desta execução
        self.dark_mode = True
        self._loading_list = False
        self.thread = None
        self._build_ui()
        self.set_theme()

    # -- construção da interface ------------------------------------------------
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        sidebar = QFrame(); sidebar.setObjectName("Sidebar"); sidebar.setFixedWidth(220)
        side = QVBoxLayout(sidebar); side.setContentsMargins(18, 24, 18, 20); side.setSpacing(10)
        brand = QHBoxLayout()
        logo = QLabel(); logo.setFixedSize(46, 46); logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet("background:transparent;")   # sem fundo: os cantos arredondados da logo ficam limpos
        logo_pixmap = QPixmap(resource_path("logo.png"))
        if not logo_pixmap.isNull():
            logo.setPixmap(logo_pixmap.scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))
        else:
            logo.setText("OP")
        brand.addWidget(logo)
        brand_text = QVBoxLayout()
        name = QLabel("OP Print Automation"); name.setStyleSheet("font-weight:700;font-size:10pt;")
        sub = QLabel("CENTRAL DE PRODUÇÃO"); sub.setObjectName("Muted"); sub.setStyleSheet("font-size:7pt;letter-spacing:1px;")
        brand_text.addWidget(name); brand_text.addWidget(sub); brand.addLayout(brand_text)
        side.addLayout(brand); side.addSpacing(28)
        self.nav_buttons = []
        for label, page in [("⌂   Visão geral", 0), ("▤   Processar PDFs", 1), ("▣   Histórico", 2), ("⚙   Configurações", 3)]:
            btn = QPushButton(label); btn.setObjectName("Nav"); btn.setCheckable(True)
            btn.clicked.connect(lambda checked=False, p=page: self.change_page(p))
            side.addWidget(btn); self.nav_buttons.append(btn)
        side.addStretch(1)
        foot = QLabel(f"Versão {VERSION}"); foot.setObjectName("Muted"); foot.setStyleSheet("font-size:8pt;")
        side.addWidget(foot)

        content = QWidget(); content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(30, 24, 30, 24); content_layout.setSpacing(18)
        top = QHBoxLayout(); top.addWidget(QLabel("WORKSPACE")); top.addStretch()
        self.theme_button = QPushButton("☼  Alternar tema"); self.theme_button.clicked.connect(self.toggle_theme)
        top.addWidget(self.theme_button); content_layout.addLayout(top)
        self.stack = QStackedWidget(); content_layout.addWidget(self.stack, 1)
        self.stack.addWidget(self._home_page())
        self.stack.addWidget(self._process_page())
        self.stack.addWidget(self._history_page())
        self.stack.addWidget(self._settings_page())
        outer.addWidget(sidebar); outer.addWidget(content, 1)
        self.change_page(0)

    def _stat_card(self, heading, value, note):
        card = QFrame(); card.setObjectName("Card")
        box = QVBoxLayout(card); box.setContentsMargins(18, 16, 18, 16)
        h = QLabel(heading); h.setObjectName("Muted")
        v = QLabel(value); v.setStyleSheet("font-size:23pt;font-weight:700;")
        n = QLabel(note); n.setObjectName("Muted")
        box.addWidget(h); box.addWidget(v); box.addWidget(n)
        return card, v, n

    def _home_page(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 12, 0, 0); layout.setSpacing(18)
        title = QLabel("Visão geral"); title.setObjectName("PageTitle")
        subtitle = QLabel("Organize e imprima suas ordens de produção com segurança."); subtitle.setObjectName("Muted")
        layout.addWidget(title); layout.addWidget(subtitle)
        cards = QGridLayout(); cards.setSpacing(14)
        self.home_values = []
        for col, (heading, note) in enumerate([
                ("Nestings", "Aguardando seleção"),
                ("OPs a imprimir", "Após analisar os documentos"),
                ("Pendências", "OPs não encontradas ou ambíguas")]):
            card, value, note_label = self._stat_card(heading, "—", note)
            self.home_values.append((value, note_label))
            cards.addWidget(card, 0, col)
        layout.addLayout(cards)
        card = QFrame(); card.setObjectName("Card")
        box = QVBoxLayout(card); box.setContentsMargins(22, 20, 22, 20); box.setSpacing(12)
        h = QLabel("Começar um processamento"); h.setStyleSheet("font-size:15pt;font-weight:650;")
        p = QLabel("Selecione os nestings do Lantek e os PDFs de OP do Protheus. O app conduz nesting por nesting: "
                   "confere, grava o # nas OPs e imprime."); p.setObjectName("Muted"); p.setWordWrap(True)
        go = QPushButton("Abrir processamento  →"); go.setObjectName("Primary")
        go.clicked.connect(lambda: self.change_page(1)); go.setFixedWidth(230)
        box.addWidget(h); box.addWidget(p); box.addSpacing(8); box.addWidget(go, alignment=Qt.AlignLeft)
        layout.addWidget(card); layout.addStretch()
        return page

    def _process_page(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 12, 0, 0); layout.setSpacing(12)
        title = QLabel("Processar documentos"); title.setObjectName("PageTitle")
        subtitle = QLabel("Cada OP é impressa uma única vez dentro de cada espessura, no primeiro nesting em que aparece.")
        subtitle.setObjectName("Muted")
        layout.addWidget(title); layout.addWidget(subtitle)

        card = QFrame(); card.setObjectName("Card")
        box = QVBoxLayout(card); box.setContentsMargins(18, 14, 18, 14); box.setSpacing(10)
        self.nesting_path = QLineEdit(); self.nesting_path.setReadOnly(True)
        self.nesting_path.setPlaceholderText("Nenhum nesting selecionado")
        pick_n = QPushButton("Selecionar nesting(s) PDF"); pick_n.clicked.connect(self.pick_nestings)
        row = QHBoxLayout(); row.addWidget(self.nesting_path, 1); row.addWidget(pick_n); box.addLayout(row)
        self.ops_path = QLineEdit(); self.ops_path.setReadOnly(True)
        self.ops_path.setPlaceholderText("Nenhuma OP selecionada")
        pick_f = QPushButton("Pasta das OPs"); pick_f.clicked.connect(self.pick_ops_folder)
        pick_p = QPushButton("PDF(s) das OPs"); pick_p.clicked.connect(self.pick_ops_files)
        row2 = QHBoxLayout(); row2.addWidget(self.ops_path, 1); row2.addWidget(pick_f); row2.addWidget(pick_p)
        box.addLayout(row2)
        row3 = QHBoxLayout()
        self.analyze_btn = QPushButton("Analisar e montar a sequência"); self.analyze_btn.setObjectName("Primary")
        self.analyze_btn.clicked.connect(self.analyze); self.analyze_btn.setFixedWidth(260)
        self.cancel_analysis_btn = QPushButton("Cancelar análise"); self.cancel_analysis_btn.setEnabled(False)
        self.cancel_analysis_btn.clicked.connect(self.cancel_analysis)
        self.status = QLabel("Aguardando seleção dos arquivos."); self.status.setObjectName("Muted")
        row3.addWidget(self.analyze_btn); row3.addWidget(self.cancel_analysis_btn)
        row3.addWidget(self.status, 1); box.addLayout(row3)
        layout.addWidget(card)

        body = QHBoxLayout(); body.setSpacing(14)
        left = QVBoxLayout()
        lbl = QLabel("Sequência de nestings"); lbl.setStyleSheet("font-size:12pt;font-weight:650;")
        left.addWidget(lbl)
        self.step_list = QListWidget(); self.step_list.setFixedWidth(300)
        self.step_list.currentRowChanged.connect(self.on_list_row)
        left.addWidget(self.step_list, 1)
        body.addLayout(left)

        right = QVBoxLayout(); right.setSpacing(8)
        self.step_title = QLabel("Conferência"); self.step_title.setStyleSheet("font-size:14pt;font-weight:650;")
        self.step_info = QLabel(""); self.step_info.setObjectName("Muted")
        self.step_summary = QLabel(""); self.step_summary.setWordWrap(True)
        right.addWidget(self.step_title); right.addWidget(self.step_info); right.addWidget(self.step_summary)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["#", "Referência", "Ordem de Produção", "Qtd (chapa → acum./total)",
                                              "Situação", "Observação"])
        self.table.setAlternatingRowColors(True); self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        for col in range(5):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.Stretch)
        right.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.prev_btn = QPushButton("◀  Anterior"); self.prev_btn.clicked.connect(lambda: self.go_to(self.current - 1))
        self.skip_btn = QPushButton("Pular  ▶"); self.skip_btn.clicked.connect(self.skip_current)
        self.print_btn = QPushButton("Gravar # e imprimir  ▶"); self.print_btn.setObjectName("Primary")
        self.print_btn.clicked.connect(self.print_current)
        self.open_btn = QPushButton("Abrir pasta de saída"); self.open_btn.clicked.connect(self.open_output)
        self.preview_btn = QPushButton("Pré-visualizar"); self.preview_btn.clicked.connect(self.preview_current)
        actions.addWidget(self.prev_btn); actions.addWidget(self.skip_btn); actions.addStretch(1)
        actions.addWidget(self.open_btn); actions.addWidget(self.preview_btn); actions.addWidget(self.print_btn)
        right.addLayout(actions)
        self.action_note = QLabel(""); self.action_note.setObjectName("Muted"); self.action_note.setStyleSheet("font-size:8pt;")
        right.addWidget(self.action_note)
        body.addLayout(right, 1)
        layout.addLayout(body, 1)
        self._set_controls_enabled(False)
        return page

    def _history_page(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 12, 0, 0); layout.setSpacing(12)
        title = QLabel("Histórico"); title.setObjectName("PageTitle")
        desc = QLabel("Nestings já processados (gravados em registro.jsonl, na pasta de saída)."); desc.setObjectName("Muted")
        layout.addWidget(title); layout.addWidget(desc)
        self.history_table = QTableWidget(0, 6)
        self.history_table.setHorizontalHeaderLabels(["Quando", "Nesting", "Espessura", "OPs", "#", "Ação"])
        self.history_table.setAlternatingRowColors(True); self.history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.history_table.verticalHeader().setVisible(False)
        hh = self.history_table.horizontalHeader()
        for col in (0, 1, 2, 3, 5):
            hh.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        layout.addWidget(self.history_table, 1)
        return page

    def _settings_page(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 12, 0, 0); layout.setSpacing(14)
        title = QLabel("Configurações"); title.setObjectName("PageTitle")
        desc = QLabel("Impressora e comportamento da impressão."); desc.setObjectName("Muted")
        layout.addWidget(title); layout.addWidget(desc)
        card = QFrame(); card.setObjectName("Card")
        box = QVBoxLayout(card); box.setContentsMargins(20, 18, 20, 18); box.setSpacing(12)
        box.addWidget(QLabel("Impressora"))
        row = QHBoxLayout()
        self.printer_combo = QComboBox()
        self.printer_combo.currentTextChanged.connect(lambda t: t and self.settings.setValue("printer", t))
        refresh = QPushButton("Atualizar lista"); refresh.clicked.connect(self.load_printers)
        row.addWidget(self.printer_combo, 1); row.addWidget(refresh); box.addLayout(row)
        self.dry_run = QCheckBox("Somente gerar os PDFs na pasta de saída (não enviar à impressora)")
        self.dry_run.setChecked(self.settings.value("dry_run", "false") == "true")
        self.dry_run.toggled.connect(self.on_dry_run)
        box.addWidget(self.dry_run)
        hint = QLabel("A impressão sai em dois trabalhos por nesting: primeiro o nesting (paisagem), depois as OPs (retrato).")
        hint.setObjectName("Muted"); hint.setWordWrap(True); box.addWidget(hint)
        layout.addWidget(card); layout.addStretch()
        self.load_printers()
        return page

    # -- navegação / tema -------------------------------------------------------
    def change_page(self, page):
        self.stack.setCurrentIndex(page)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == page)
        if page == 2:
            self.refresh_history()

    def toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self.set_theme()

    def set_theme(self):
        QApplication.instance().setStyleSheet(DARK if self.dark_mode else LIGHT)

    # -- configurações ----------------------------------------------------------
    def load_printers(self):
        saved = self.settings.value("printer", "") or ""
        names = available_printers()
        self.printer_combo.blockSignals(True)
        self.printer_combo.clear()
        self.printer_combo.addItems(names)
        pick = saved if saved in names else default_printer_name()
        if pick in names:
            self.printer_combo.setCurrentText(pick)
        self.printer_combo.blockSignals(False)

    def on_dry_run(self, checked):
        self.settings.setValue("dry_run", "true" if checked else "false")
        self.update_print_button()

    def selected_printer(self):
        return self.printer_combo.currentText() or default_printer_name()

    def update_print_button(self):
        self.print_btn.setText("Gravar # e gerar PDFs  ▶" if self.dry_run.isChecked() else "Gravar # e imprimir  ▶")

    # -- seleção de arquivos ----------------------------------------------------
    def pick_nestings(self):
        start = self.settings.value("last_nesting_dir", "") or ""
        files, _ = QFileDialog.getOpenFileNames(self, "Selecione os PDFs de nesting", start, "Arquivos PDF (*.pdf)")
        if files:
            self.settings.setValue("last_nesting_dir", str(Path(files[0]).parent))
            self.nestings = sorted(files, key=engine.natural_key)
            self.nesting_path.setText(f"{len(files)} arquivo(s), em ordem numérica: " +
                                      " | ".join(Path(f).name for f in self.nestings))
            self.status.setText(f"{len(files)} nesting(s) selecionado(s).")

    def pick_ops_folder(self):
        start = self.settings.value("last_ops_dir", "") or ""
        folder = QFileDialog.getExistingDirectory(self, "Selecione a pasta dos PDFs de OP", start)
        if folder:
            self.settings.setValue("last_ops_dir", folder)
            self.op_sources = [folder]
            self.ops_path.setText(folder)

    def pick_ops_files(self):
        start = self.settings.value("last_ops_dir", "") or ""
        files, _ = QFileDialog.getOpenFileNames(self, "Selecione o(s) PDF(s) de OP", start, "Arquivos PDF (*.pdf)")
        if files:
            self.settings.setValue("last_ops_dir", str(Path(files[0]).parent))
            self.op_sources = files
            self.ops_path.setText(f"{len(files)} PDF(s): " + " | ".join(Path(f).name for f in files))

    # -- análise ----------------------------------------------------------------
    def analyze(self):
        if not self.nestings or not self.op_sources:
            QMessageBox.warning(self, APP_TITLE, "Selecione pelo menos um nesting e as OPs (pasta ou PDFs).")
            return
        self.analyze_btn.setEnabled(False)
        self.cancel_analysis_btn.setEnabled(True)
        self._set_controls_enabled(False)
        self.status.setText("Analisando PDFs. Aguarde...")
        self.thread = AnalysisThread(list(self.nestings), list(self.op_sources))
        self.thread.progress.connect(self.status.setText)
        self.thread.completed.connect(self.analysis_done)
        self.thread.failed.connect(self.analysis_failed)
        self.thread.cancelled.connect(self.analysis_cancelled)
        self.thread.start()

    def cancel_analysis(self):
        if self.thread is not None:
            self.thread.cancel()
            self.cancel_analysis_btn.setEnabled(False)
            self.status.setText("Cancelando a análise...")

    def analysis_cancelled(self):
        self.analyze_btn.setEnabled(True)
        self.cancel_analysis_btn.setEnabled(False)
        self.status.setText("Análise cancelada.")
        # se já havia uma sequência anterior, ela continua valendo
        if self.plan:
            self._set_controls_enabled(True)
            self.go_to(self.current)

    def analysis_failed(self, message):
        self.analyze_btn.setEnabled(True)
        self.cancel_analysis_btn.setEnabled(False)
        self.status.setText("Não foi possível concluir a análise.")
        if self.plan:
            self._set_controls_enabled(True)
        QMessageBox.critical(self, APP_TITLE, message)

    def analysis_done(self, plan):
        self.analyze_btn.setEnabled(True)
        self.cancel_analysis_btn.setEnabled(False)
        self.plan = plan
        self.state = {i: "" for i in range(len(plan.steps))}
        self.out_base = engine.default_output_folder(self.op_sources)
        self.run_folder = str(Path(self.out_base) / datetime.now().strftime("%Y-%m-%d_%H%M%S"))
        self.settings.setValue("out_base", self.out_base)
        to_print = sum(len(s.to_print()) for s in plan.steps)
        issues = [i for s in plan.steps for i in s.issues]
        self.status.setText(f"{len(plan.steps)} nesting(s) • {to_print} OP(s) a imprimir • "
                            f"{plan.ops_indexed} OP(s) lidas nos PDFs • {len(issues)} pendência(s).")
        (v0, n0), (v1, n1), (v2, n2) = self.home_values
        v0.setText(str(len(plan.steps))); n0.setText("Na sequência de impressão")
        v1.setText(str(to_print)); n1.setText("Cada OP uma vez por espessura")
        v2.setText(str(len(issues))); n2.setText("Conferir antes de imprimir" if issues else "Nenhuma")
        self._set_controls_enabled(True)
        self.update_print_button()
        self.refresh_list()
        first = next((i for i, s in enumerate(plan.steps) if not s.error), 0)
        self.go_to(first)
        if issues:
            QMessageBox.warning(self, APP_TITLE, "Há pendências na sequência. Elas aparecem em vermelho na conferência:\n\n"
                                + "\n".join(issues[:25]) + ("\n..." if len(issues) > 25 else ""))

    def _set_controls_enabled(self, enabled):
        for w in (self.prev_btn, self.skip_btn, self.print_btn, self.preview_btn, self.open_btn):
            w.setEnabled(enabled)

    # -- lista e conferência ----------------------------------------------------
    def refresh_list(self):
        self._loading_list = True
        self.step_list.clear()
        for i, step in enumerate(self.plan.steps):
            self.step_list.addItem(self._list_text(i, step))
        self._loading_list = False

    def _list_text(self, i, step):
        state = "erro" if step.error else self.state.get(i, "")
        if i == self.current and not state:
            state = "atual"
        suffix = {"impresso": "  — impresso", "gerado": "  — PDFs gerados", "pulado": "  — pulado"}.get(self.state.get(i, ""), "")
        return f"{STATE_ICON[state]}  {step.index:02d}  {step.name}\n      {step.thickness_label}{suffix}"

    def on_list_row(self, row):
        if not self._loading_list and self.plan and 0 <= row < len(self.plan.steps) and row != self.current:
            self.go_to(row)

    def go_to(self, index):
        if not self.plan:
            return
        index = max(0, min(index, len(self.plan.steps) - 1))
        self.current = index
        self.refresh_list()
        self._loading_list = True
        self.step_list.setCurrentRow(index)
        self._loading_list = False
        self.show_step(self.plan.steps[index])
        self.prev_btn.setEnabled(index > 0)
        self.skip_btn.setEnabled(index < len(self.plan.steps) - 1)

    def show_step(self, step):
        total = len(self.plan.steps)
        self.step_title.setText(f"Nesting {step.index} de {total} — {step.name}")
        info = [f"Espessura {step.thickness_label}"]
        if step.material:
            info.append(step.material)
        if step.job:
            info.append(step.job)
        self.step_info.setText("  •  ".join(info))
        self.table.setRowCount(0)
        if step.error:
            self.step_summary.setText(f"⚠ {step.error}")
            self.step_summary.setStyleSheet(f"color:{COLOR_PROBLEM};")
            self.print_btn.setEnabled(False)
            self.preview_btn.setEnabled(False)
            self.action_note.setText("Este nesting não pôde ser lido e será ignorado.")
            return
        n_print = len(step.to_print())
        n_skip = sum(1 for r in step.rows if r.status == engine.ST_SKIP)
        n_problem = sum(1 for r in step.rows if r.status in (engine.ST_MISSING, engine.ST_AMBIGUOUS))
        parts = [f"{n_print} folha(s) de OP a imprimir"]
        if n_skip:
            parts.append(f"{n_skip} já impressa(s) em nesting anterior")
        if n_problem:
            parts.append(f"{n_problem} pendência(s)")
        if step.warning_count:
            parts.append(f"{step.warning_count} aviso(s)")
        self.step_summary.setText("  •  ".join(parts))
        bad = n_problem or step.warning_count
        self.step_summary.setStyleSheet(f"color:{COLOR_WARN if bad else COLOR_OK};font-weight:600;")
        for r in step.rows:
            row = self.table.rowCount(); self.table.insertRow(row)
            qty = "—" if r.chapa is None else f"{r.chapa} → {'—' if r.acum is None else r.acum}/{'—' if r.total is None else r.total}"
            note = " • ".join([x for x in [r.note] + list(r.warnings) if x])
            values = [r.numero, r.referencia, r.op, qty, r.status, note]
            if r.status in (engine.ST_MISSING, engine.ST_AMBIGUOUS):
                color = COLOR_PROBLEM
            elif r.status == engine.ST_SKIP:
                color = COLOR_SKIP
            elif r.warnings:
                color = COLOR_WARN
            else:
                color = None
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if color:
                    item.setForeground(QBrush(QColor(color)))
                self.table.setItem(row, col, item)
        self.print_btn.setEnabled(True)
        self.preview_btn.setEnabled(True)
        self.update_print_button()
        done = self.state.get(self.current, "")
        self.action_note.setText({"impresso": "Este nesting já foi impresso.", "gerado": "PDFs deste nesting já foram gerados.",
                                  "pulado": "Este nesting foi pulado."}.get(done, "Confira a tabela e use o botão azul para gravar o # e imprimir."))

    # -- ações ------------------------------------------------------------------
    def skip_current(self):
        step = self.plan.steps[self.current]
        if step.to_print() and self.state.get(self.current, "") not in ("impresso", "gerado"):
            answer = QMessageBox.question(
                self, APP_TITLE,
                f"As {len(step.to_print())} OP(s) novas do nesting {step.name} não serão impressas, e os próximos "
                "nestings da mesma espessura vão tratá-las como \"já impressas\".\n\nPular mesmo assim?")
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.state[self.current] = "pulado"
        self.go_to(self.current + 1)

    def _prepare(self, step):
        """Grava o # nas OPs do nesting (PDF na pasta de saída). None se falhar."""
        try:
            return engine.prepare_step(step, self.run_folder)
        except Exception as exc:
            QMessageBox.critical(self, APP_TITLE, f"Não foi possível preparar este nesting:\n\n{exc}")
            return None

    def _discard(self, package):
        """Remove o PDF de OPs gerado para uma prévia/cancelamento (se o nesting ainda não foi processado)."""
        if package.get("ops") and self.state.get(self.current, "") not in ("impresso", "gerado"):
            try:
                os.remove(package["ops"])
            except OSError:
                pass

    def preview_current(self):
        step = self.plan.steps[self.current]
        if step.error:
            return
        package = self._prepare(step)
        if package is None:
            return
        PreviewDialog(self, step, package, "", preview_only=True).exec()
        self._discard(package)

    def print_current(self):
        step = self.plan.steps[self.current]
        if step.error:
            return
        dry = self.dry_run.isChecked()
        if self.state.get(self.current, "") in ("impresso", "gerado"):
            answer = QMessageBox.question(self, APP_TITLE, f"O nesting {step.name} já foi processado. Processar de novo?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        problems = step.issues + [f"#{r.numero} {r.op}: {w}" for r in step.rows for w in r.warnings]
        if problems:
            answer = QMessageBox.question(
                self, APP_TITLE,
                "Este nesting tem pendências/avisos:\n\n" + "\n".join(problems[:15]) +
                ("\n..." if len(problems) > 15 else "") +
                "\n\nAs OPs com problema não serão impressas (as não encontradas) ou saem com aviso. Continuar?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        package = self._prepare(step)
        if package is None:
            return
        # prévia do que vai ser impresso: o operador confirma ou cancela
        dialog = PreviewDialog(self, step, package, "Gerar PDFs" if dry else "Imprimir")
        if not dialog.exec():
            self._discard(package)
            self.action_note.setText("Cancelado: nada foi impresso e este nesting continua pendente.")
            return
        printer = ""
        if not dry:
            printer = self.selected_printer()
            total_pages = engine.page_count(package["nesting"]) + \
                (engine.page_count(package["ops"]) if package["ops"] else 0)
            control = PrintJobControl(self, total_pages)
            try:
                control.set_label(f"Imprimindo o nesting {step.name}...")
                print_pdf(package["nesting"], printer, f"Nesting {step.name}", control)
                if package["ops"]:
                    control.set_label(f"Imprimindo as OPs de {step.name}...")
                    print_pdf(package["ops"], printer, f"OPs {step.name}", control)
            except PrintCancelled:
                control.close()
                self.action_note.setText("Impressão cancelada: este nesting continua pendente.")
                QMessageBox.information(
                    self, APP_TITLE,
                    "Impressão cancelada. Este nesting continua pendente e nada foi registrado no histórico.\n\n"
                    "Folhas já enviadas à impressora podem sair; se precisar, limpe a fila de impressão do Windows.")
                return
            except Exception as exc:
                control.close()
                QMessageBox.critical(self, APP_TITLE, f"Não foi possível imprimir este nesting:\n\n{exc}")
                return
            control.close()
        try:
            ops = [it["op"] for it in step.to_print()]
            numbers = sorted({n for it in step.to_print() for n in it["numbers"]}, key=lambda x: (len(x), x))
            engine.log_event(self.out_base, {
                "nesting": step.name, "espessura": step.thickness_label, "ops": ops, "numeros": numbers,
                "acao": "gerado" if dry else "impresso", "impressora": printer, "pasta": self.run_folder})
        except Exception as exc:
            QMessageBox.warning(self, APP_TITLE, f"Impresso, mas não foi possível gravar o histórico:\n\n{exc}")
        self.state[self.current] = "gerado" if dry else "impresso"
        if self.current + 1 < len(self.plan.steps):
            self.go_to(self.current + 1)
        else:
            self.go_to(self.current)
            pending = [s.name for i, s in enumerate(self.plan.steps) if self.state.get(i, "") in ("", "pulado") and not s.error]
            msg = "Todos os nestings foram processados." if not pending else \
                "Chegou ao último nesting. Ainda sem impressão: " + ", ".join(pending)
            QMessageBox.information(self, APP_TITLE, msg)

    def open_output(self):
        folder = self.run_folder if self.run_folder and Path(self.run_folder).exists() else self.out_base
        if not folder or not Path(folder).exists():
            QMessageBox.information(self, APP_TITLE, "A pasta de saída ainda não foi criada: ela aparece depois do primeiro nesting processado.")
            return
        if os.name == "nt":
            os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])

    # -- histórico --------------------------------------------------------------
    def refresh_history(self):
        base = self.out_base or (self.settings.value("out_base", "") or "")
        events = []
        log = Path(base) / "registro.jsonl" if base else None
        if log and log.exists():
            for line in log.read_text(encoding="utf-8").splitlines():
                try:
                    events.append(json.loads(line))
                except ValueError:
                    continue
        self.history_table.setRowCount(0)
        for ev in reversed(events):
            row = self.history_table.rowCount(); self.history_table.insertRow(row)
            when = str(ev.get("quando", "")).replace("T", " ")
            values = [when, ev.get("nesting", ""), ev.get("espessura", ""), len(ev.get("ops", [])),
                      ", ".join("#" + n for n in ev.get("numeros", [])), ev.get("acao", "")]
            for col, value in enumerate(values):
                self.history_table.setItem(row, col, QTableWidgetItem(str(value)))


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setFont(QFont("Segoe UI", 10))
    icon = QIcon(resource_path("logo.png"))
    app.setWindowIcon(icon)
    window = MainWindow(); window.setWindowIcon(icon); window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
