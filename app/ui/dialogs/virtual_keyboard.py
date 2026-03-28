from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Dict

from PyQt6.QtCore import Qt, QObject, QEvent, pyqtSignal
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget, QGridLayout
)


@dataclass
class KeyboardTarget:
    widget: QWidget
    label: str


class VirtualKeyboardDialog(QDialog):
    """On-screen keyboard for touch screens.

    Features required by the project:
    - popup keyboard (non-blocking)
    - enlarge/shrink toggle
    - show the field label + live text preview at top
    """

    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Tool |
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setModal(False)

        self._target: Optional[KeyboardTarget] = None
        self._shift = False
        self._expanded = True

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Header: context + preview
        self.lbl_ctx = QLabel("Input")
        self.lbl_ctx.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.lbl_preview = QLabel("")
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setStyleSheet("font-size: 20px; font-weight: 600;")

        h = QHBoxLayout()
        self.btn_toggle = QPushButton("Shrink")
        self.btn_hide = QPushButton("Hide")
        self.btn_shift = QPushButton("Shift")
        self.btn_shift.setCheckable(True)
        h.addWidget(self.btn_shift)
        h.addStretch(1)
        h.addWidget(self.btn_toggle)
        h.addWidget(self.btn_hide)

        root.addWidget(self.lbl_ctx)
        root.addWidget(self.lbl_preview)
        root.addLayout(h)

        # Keys
        self.keys_area = QWidget()
        self.grid = QGridLayout(self.keys_area)
        self.grid.setHorizontalSpacing(6)
        self.grid.setVerticalSpacing(6)
        root.addWidget(self.keys_area)

        self._build_keys()

        self.btn_hide.clicked.connect(self.hide)
        self.btn_toggle.clicked.connect(self.toggle_size)
        self.btn_shift.toggled.connect(self._set_shift)

        self.set_expanded(True)

    def _set_shift(self, on: bool):
        self._shift = bool(on)
        self._refresh_key_caps()

    def _build_keys(self):
        # layout (expanded)
        self._buttons: Dict[str, QPushButton] = {}
        rows = [
            list("1234567890"),
            list("qwertyuiop"),
            list("asdfghjkl"),
            ["shift"] + list("zxcvbnm") + ["bksp"],
            ["space", "enter"],
        ]

        for r, row in enumerate(rows):
            c = 0
            for key in row:
                btn = QPushButton()
                btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                if key == "space":
                    btn.setText("Space")
                    btn.clicked.connect(lambda _=False: self._insert(" "))
                    self.grid.addWidget(btn, r, c, 1, 6)
                    c += 6
                elif key == "enter":
                    btn.setText("Enter")
                    btn.clicked.connect(self._enter)
                    self.grid.addWidget(btn, r, c, 1, 4)
                    c += 4
                elif key == "bksp":
                    btn.setText("Backspace")
                    btn.clicked.connect(self._backspace)
                    self.grid.addWidget(btn, r, c, 1, 3)
                    c += 3
                elif key == "shift":
                    # Mirror shift button in row for convenience
                    btn.setText("Shift")
                    btn.setCheckable(True)
                    btn.toggled.connect(self._set_shift)
                    self.grid.addWidget(btn, r, c, 1, 2)
                    c += 2
                    self._buttons["shift2"] = btn
                else:
                    btn.setText(key)
                    btn.clicked.connect(lambda _=False, ch=key: self._insert_char(ch))
                    self.grid.addWidget(btn, r, c, 1, 1)
                    c += 1
                    self._buttons[key] = btn

    def _refresh_key_caps(self):
        for k, btn in self._buttons.items():
            if len(k) == 1 and k.isalpha():
                btn.setText(k.upper() if self._shift else k.lower())
        # sync both shift buttons
        s1 = self.btn_shift.isChecked()
        if "shift2" in self._buttons:
            self._buttons["shift2"].blockSignals(True)
            self._buttons["shift2"].setChecked(s1)
            self._buttons["shift2"].blockSignals(False)

    def toggle_size(self):
        self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool):
        self._expanded = bool(expanded)
        if self._expanded:
            self.setFixedHeight(420)
            self.btn_toggle.setText("Shrink")
        else:
            self.setFixedHeight(280)
            self.btn_toggle.setText("Expand")

    def set_target(self, target: KeyboardTarget):
        self._target = target
        self.lbl_ctx.setText(f"Input: {target.label}")
        self._update_preview()

    def _target_text(self) -> str:
        if self._target is None:
            return ""
        w = self._target.widget
        if hasattr(w, "text"):
            return str(w.text())
        if hasattr(w, "toPlainText"):
            return str(w.toPlainText())
        return ""

    def _update_preview(self):
        self.lbl_preview.setText(self._target_text())

    def _insert_char(self, ch: str):
        if self._shift and ch.isalpha():
            ch = ch.upper()
        else:
            ch = ch.lower() if ch.isalpha() else ch
        self._insert(ch)

    def _insert(self, s: str):
        if self._target is None:
            return
        w = self._target.widget
        if hasattr(w, "insert"):
            # QLineEdit
            w.insert(s)
        elif hasattr(w, "textCursor"):
            # QTextEdit
            w.insertPlainText(s)
        self._update_preview()

    def _backspace(self):
        if self._target is None:
            return
        w = self._target.widget
        if hasattr(w, "backspace"):
            w.backspace()
        elif hasattr(w, "textCursor"):
            cur: QTextCursor = w.textCursor()
            cur.deletePreviousChar()
            w.setTextCursor(cur)
        self._update_preview()

    def _enter(self):
        # For small screen, default to hide keyboard on Enter
        self.hide()
        self.closed.emit()

    def hideEvent(self, ev):
        self.closed.emit()
        super().hideEvent(ev)


class KeyboardManager(QObject):
    """Installs an event filter on input widgets and shows the virtual keyboard."""

    def __init__(self, keyboard: VirtualKeyboardDialog):
        super().__init__()
        self.kb = keyboard
        self._labels: Dict[int, str] = {}

    def register(self, widget: QWidget, label: str):
        self._labels[id(widget)] = label
        widget.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.FocusIn:
            label = self._labels.get(id(obj), "Input")
            self.kb.set_target(KeyboardTarget(widget=obj, label=label))
            self._show_keyboard(obj)
        return super().eventFilter(obj, ev)

    def _show_keyboard(self, w: QWidget):
        # place at bottom of parent window
        win = w.window()
        if win is None:
            self.kb.show()
            return
        geo = win.geometry()
        # x align center
        self.kb.setFixedWidth(geo.width() - 20)
        self.kb.move(geo.x() + 10, geo.y() + geo.height() - self.kb.height() - 10)
        self.kb.show()
