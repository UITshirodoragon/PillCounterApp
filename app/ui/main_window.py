from __future__ import annotations

import os
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
)

from app.ui.pages.count_page import CountPage
from app.ui.pages.inventory_page import InventoryPage
from app.ui.pages.settings_page import SettingsPage
from app.ui.widgets.virtual_keyboard import VirtualKeyboardWidget




class MainWindow(QMainWindow):
    sig_show_page = pyqtSignal(str)  # "count" | "inventory" | "settings"

    def __init__(self, qss_path: str):
        super().__init__()
        self.setWindowTitle("Pill Counter")
        self.setMinimumSize(1024, 600)

        # Central
        cw = QWidget()
        self.setCentralWidget(cw)
        root = QVBoxLayout(cw)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Status bar
        sb = QHBoxLayout()
        sb.setSpacing(10)

        self.lbl_cam = QLabel("Camera: Disconnected")
        self.lbl_cam.setObjectName("StatusBadge")
        self.lbl_serial = QLabel("Nucleo: Disconnected")
        self.lbl_serial.setObjectName("StatusBadge")
        self.lbl_weight = QLabel("Weight: -- g")
        self.lbl_weight.setObjectName("StatusBadge")
        self.lbl_flask = QLabel("Share: Off")
        self.lbl_flask.setObjectName("StatusBadge")
        self.lbl_time = QLabel("--:--:--")
        self.lbl_time.setObjectName("StatusBadge")

        self.btn_kb_toggle = QPushButton("Keyboard")
        self.btn_kb_toggle.setCheckable(True)
        self.btn_kb_toggle.setChecked(False)

        sb.addWidget(self.lbl_cam)
        sb.addWidget(self.lbl_serial)
        sb.addWidget(self.lbl_weight)
        sb.addWidget(self.lbl_flask)
        sb.addStretch(1)
        sb.addWidget(self.btn_kb_toggle)
        sb.addWidget(self.lbl_time)

        root.addLayout(sb)

        # Menu buttons
        mb = QHBoxLayout()
        mb.setSpacing(8)
        self.btn_count = QPushButton("Count")
        self.btn_inv = QPushButton("Inventory")
        self.btn_set = QPushButton("Settings")
        mb.addWidget(self.btn_count)
        mb.addWidget(self.btn_inv)
        mb.addWidget(self.btn_set)
        root.addLayout(mb)

        # Pages
        self.stack = QStackedWidget()
        self.page_count = CountPage()
        self.page_inventory = InventoryPage()
        self.page_settings = SettingsPage()
        self.stack.addWidget(self.page_count)
        self.stack.addWidget(self.page_inventory)
        self.stack.addWidget(self.page_settings)

        # IMPORTANT: stack is in layout, keyboard is NOT in layout (overlay)
        root.addWidget(self.stack, 1)

        # Overlay keyboard (child of cw, positioned manually)
        self.keyboard = VirtualKeyboardWidget(cw)
        self.kb_widget = self.keyboard  # backward-compat for presenter
        self.keyboard.setVisible(False)
        self.keyboard.raise_()

        # Keyboard toggle
        self.btn_kb_toggle.toggled.connect(self._on_kb_toggle)

        self.btn_count.clicked.connect(lambda: self.stack.setCurrentWidget(self.page_count))
        self.btn_inv.clicked.connect(lambda: self.stack.setCurrentWidget(self.page_inventory))
        self.btn_set.clicked.connect(lambda: self.stack.setCurrentWidget(self.page_settings))

        # Also notify presenter (if it wants to intercept navigation)
        self.btn_count.clicked.connect(lambda: self.sig_show_page.emit("count"))
        self.btn_inv.clicked.connect(lambda: self.sig_show_page.emit("inventory"))
        self.btn_set.clicked.connect(lambda: self.sig_show_page.emit("settings"))

        # Styles
        if qss_path and os.path.exists(qss_path):
            with open(qss_path, "r", encoding="utf-8") as f:
                self.setStyleSheet(f.read())

        # Time update
        self._t = QTimer(self)
        self._t.setInterval(500)
        self._t.timeout.connect(self._tick_time)
        self._t.start()

    def show_page(self, name: str) -> None:
        """Switch the stacked widget page by name (used by MainPresenter)."""
        if not hasattr(self, "stack"):
            return

        page = None
        if name == "count":
            page = getattr(self, "page_count", None)
        elif name == "inventory":
            page = getattr(self, "page_inventory", None)
        elif name == "settings":
            page = getattr(self, "page_settings", None)

        if page is not None:
            self.stack.setCurrentWidget(page)

    def _tick_time(self):
        from datetime import datetime
        self.lbl_time.setText(datetime.now().strftime("%H:%M:%S"))

    def _place_keyboard_overlay(self) -> None:
        """Place keyboard as an overlay at bottom of central widget (no layout squeeze)."""
        if not self.keyboard.isVisible():
            return

        cw = self.centralWidget()
        if cw is None:
            return

        # match root margins (you set 8)
        m = 8

        # use minHeight as the intended overlay height (expanded/collapsed updates this)
        h = 420
        h = 0

        self.keyboard.setGeometry(
            m,
            cw.height() - h - m,
            max(100, cw.width() - 2 * m),
            h,
        )
        self.keyboard.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_keyboard_overlay()

    def _on_kb_toggle(self, on: bool) -> None:
        self.keyboard.setVisible(bool(on))
        if on:
            self._place_keyboard_overlay()
        else:
            self.keyboard.hide()
