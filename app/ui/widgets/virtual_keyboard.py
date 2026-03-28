from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import Qt, QObject, QEvent, pyqtSignal, QProcess  # <-- add QProcess
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QGridLayout,
    QScrollArea, QSizePolicy,
)


@dataclass
class KeyboardTarget:
    widget: QWidget
    label: str


class VirtualKeyboardWidget(QWidget):
    """On-screen keyboard as an embedded widget (stable on Raspberry Pi)."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("VirtualKeyboard")

        self._target: Optional[KeyboardTarget] = None
        self._shift = False
        self._expanded = True

        # Heights (px)
        self._height_expanded = 420
        self._height_collapsed = 0

        # Let layouts grow it horizontally, control height via min/max
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Header: field label + preview
        self.lbl_ctx = QLabel("Input")
        self.lbl_ctx.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.lbl_preview = QLabel("")
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setObjectName("KeyboardPreview")

        # Header buttons
        hb = QHBoxLayout()
        self.btn_shift = QPushButton("Shift")
        self.btn_shift.setCheckable(True)
        self.btn_expand = QPushButton("Shrink")
        self.btn_hide = QPushButton("Hide")
        hb.addWidget(self.btn_shift)
        hb.addStretch(1)
        hb.addWidget(self.btn_expand)
        hb.addWidget(self.btn_hide)

        root.addWidget(self.lbl_ctx)
        root.addWidget(self.lbl_preview)
        root.addLayout(hb)

        # Keys (put grid into a scroll area so keys never "disappear")
        self.keys_widget = QWidget()
        self.grid = QGridLayout(self.keys_widget)
        self.grid.setHorizontalSpacing(6)
        self.grid.setVerticalSpacing(6)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(self.scroll.Shape.NoFrame)
        self.scroll.setWidget(self.keys_widget)

        root.addWidget(self.scroll, 1)

        self._buttons: dict[str, QPushButton] = {}
        self._build_keys()

        self.btn_shift.toggled.connect(self._set_shift)
        self.btn_expand.clicked.connect(self.toggle_size)
        self.btn_hide.clicked.connect(lambda: self.setVisible(False))

        self.set_expanded(True)

    def toggle_size(self) -> None:
        """Toggle between expanded/collapsed keyboard height."""
        self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool):
        self._expanded = bool(expanded)
        if self._expanded:
            self.setMinimumHeight(self._height_expanded)
            self.setMaximumHeight(16777215)  # allow splitter to resize
            self.btn_expand.setText("Shrink")
        else:
            self.setMinimumHeight(self._height_collapsed)
            self.setMaximumHeight(16777215)  # do NOT lock; still resizable
            self.btn_expand.setText("Expand")

    def _set_shift(self, on: bool):
        self._shift = bool(on)
        self._refresh_key_caps()

    def _build_keys(self):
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
                btn.setMinimumHeight(48)  # giúp dễ bấm + tránh bị ép quá nhỏ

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
                    # NOTE: keep span small to avoid too many columns on small screens
                    self.grid.addWidget(btn, r, c, 1, 1)
                    c += 1
                elif key == "shift":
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
        if "shift2" in self._buttons:
            self._buttons["shift2"].blockSignals(True)
            self._buttons["shift2"].setChecked(self.btn_shift.isChecked())
            self._buttons["shift2"].blockSignals(False)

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
        # QLineEdit
        if hasattr(w, "insert"):
            w.insert(s)
        # QTextEdit/QPlainTextEdit
        elif hasattr(w, "textCursor"):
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
        # default action: hide keyboard
        self.setVisible(False)


class KeyboardController(QObject):
    """Application-wide focus watcher that routes input to VirtualKeyboardWidget.

    Optionally can spawn an external on-screen keyboard (Linux) via QProcess.
    """

    visibility_changed = pyqtSignal(bool)

    def __init__(self, keyboard: VirtualKeyboardWidget, external_kb_cmd: Optional[list[str]] = None):
        super().__init__()
        self.kb = keyboard
        self._manual_hidden = True  # start hidden; user can toggle

        # If provided, use external keyboard process (e.g. ["onboard"])
        self._external_kb_cmd = external_kb_cmd
        self._external_proc: Optional[QProcess] = None
        if self._external_kb_cmd:
            self._external_proc = QProcess(self)
            # Avoid Qt popping its own console
            self._external_proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)

    def install(self, app) -> None:
        app.installEventFilter(self)

    def _start_external_keyboard(self) -> None:
        if not self._external_proc or not self._external_kb_cmd:
            return
        # Don't spawn multiple times
        if self._external_proc.state() != QProcess.ProcessState.NotRunning:
            return

        program = self._external_kb_cmd[0]
        args = self._external_kb_cmd[1:]
        self._external_proc.start(program, args)

    def _stop_external_keyboard(self) -> None:
        if not self._external_proc:
            return
        if self._external_proc.state() == QProcess.ProcessState.NotRunning:
            return
        self._external_proc.terminate()
        if not self._external_proc.waitForFinished(500):
            self._external_proc.kill()
            self._external_proc.waitForFinished(500)

    def toggle(self):
        v = not self.kb.isVisible()
        if self._external_kb_cmd:
            # For external keyboard, treat "visible" as "running"
            if v:
                self._start_external_keyboard()
            else:
                self._stop_external_keyboard()
            self._manual_hidden = not v
            self.visibility_changed.emit(v)
            return

        self.kb.setVisible(v)
        self._manual_hidden = not v
        self.visibility_changed.emit(v)

    def show(self):
        if self._external_kb_cmd:
            self._start_external_keyboard()
            self._manual_hidden = False
            self.visibility_changed.emit(True)
            return

        self.kb.setVisible(True)
        self._manual_hidden = False
        self.visibility_changed.emit(True)

    def hide(self):
        if self._external_kb_cmd:
            self._stop_external_keyboard()
            self._manual_hidden = True
            self.visibility_changed.emit(False)
            return

        self.kb.setVisible(False)
        self._manual_hidden = True
        self.visibility_changed.emit(False)

    # Backwards-compatible names used by presenter
    def show_keyboard(self, auto: bool = False):
        if auto:
            if not self._manual_hidden:
                self.show()
            return
        self.show()

    def hide_keyboard(self, manual: bool = True):
        self.hide()

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.FocusIn:
            if self._is_text_input(obj):
                label = self._label_for(obj)
                self.kb.set_target(KeyboardTarget(widget=obj, label=label))

                # If using external keyboard: start it when user didn't manually hide
                if self._external_kb_cmd:
                    if not self._manual_hidden:
                        self._start_external_keyboard()
                    return super().eventFilter(obj, ev)

                # Internal widget keyboard
                if not self._manual_hidden:
                    self.kb.setVisible(True)

        return super().eventFilter(obj, ev)

    @staticmethod
    def _is_text_input(w: object) -> bool:
        # QLineEdit has insert/backspace; QTextEdit has textCursor
        return hasattr(w, "insert") or hasattr(w, "textCursor")

    @staticmethod
    def _label_for(w: object) -> str:
        try:
            if hasattr(w, "property"):
                v = w.property("kb_label")
                if isinstance(v, str) and v.strip():
                    return v.strip()
            if hasattr(w, "accessibleName"):
                v = str(w.accessibleName() or "").strip()
                if v:
                    return v
            if hasattr(w, "placeholderText"):
                v = str(w.placeholderText() or "").strip()
                if v:
                    return v
            if hasattr(w, "objectName"):
                v = str(w.objectName() or "").strip()
                if v:
                    return v
        except Exception:
            pass
        return "Input"
