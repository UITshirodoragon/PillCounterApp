from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QSplitter,
    QTabWidget, QLineEdit, QTextEdit, QComboBox, QSpinBox, QGroupBox,
    QGridLayout, QCheckBox, QDoubleSpinBox
)


class CountPage(QWidget):
    # Live
    sig_start = pyqtSignal()
    sig_stop = pyqtSignal()
    sig_freeze = pyqtSignal(bool)  # True freeze, False unfreeze
    sig_retake = pyqtSignal()
    sig_smoothing = pyqtSignal(bool)

    # Transaction (info)
    sig_txn_changed = pyqtSignal()  # generic "something changed"

    # Operation
    sig_confirm_save = pyqtSignal()
    sig_op_type = pyqtSignal(str)  # add/remove/count_only

    # Scale
    sig_tare = pyqtSignal()
    sig_calibrate = pyqtSignal(float)
    sig_reset_scale = pyqtSignal()
    sig_stream_weight = pyqtSignal(bool)

    def __init__(self):
        super().__init__()

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        spl = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(spl, 1)

        # Left preview
        left = QWidget()
        lyt = QVBoxLayout(left)
        lyt.setContentsMargins(6, 6, 6, 6)
        lyt.setSpacing(6)

        self.preview = QLabel("No camera")
        self.preview.setObjectName("PreviewLabel")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(640, 480)

        self.lbl_count = QLabel("Count: --")
        self.lbl_count.setAlignment(Qt.AlignmentFlag.AlignLeft)

        lyt.addWidget(self.preview, 1)
        lyt.addWidget(self.lbl_count)

        # Right controls
        right = QWidget()
        ryt = QVBoxLayout(right)
        ryt.setContentsMargins(6, 6, 6, 6)
        ryt.setSpacing(8)

        self.tabs = QTabWidget()
        ryt.addWidget(self.tabs, 1)

        # ---- Live tab
        tab_live = QWidget()
        tl = QVBoxLayout(tab_live)
        tl.setSpacing(10)

        self.btn_start = QPushButton("Start")
        self.btn_stop = QPushButton("Stop")
        self.btn_freeze = QPushButton("Freeze")
        self.btn_freeze.setCheckable(True)
        self.btn_retake = QPushButton("Retake")

        self.chk_smoothing = QCheckBox("Smoothing")
        self.chk_smoothing.setChecked(False)

        tl.addWidget(self.btn_start)
        tl.addWidget(self.btn_stop)
        tl.addWidget(self.btn_freeze)
        tl.addWidget(self.btn_retake)
        tl.addWidget(self.chk_smoothing)
        tl.addStretch(1)

        self.tabs.addTab(tab_live, "Live")

        # ---- Transaction tab (inputs only)
        tab_txn = QWidget()
        tt = QVBoxLayout(tab_txn)
        tt.setSpacing(8)

        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(8)

        self.ed_user = QLineEdit(); self.ed_user.setProperty("kb_label", "User name")
        self.ed_user.setPlaceholderText("User name")
        self.cb_drug = QComboBox(); self.cb_drug.setProperty("kb_label", "Drug name/code")
        self.cb_drug.setEditable(True)
        self.cb_drug.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)

        self.ed_batch = QLineEdit(); self.ed_batch.setProperty("kb_label", "Lot/Batch")
        self.ed_batch.setPlaceholderText("Lot/Batch (optional)")

        self.sp_expected = QSpinBox()
        self.sp_expected.setRange(0, 100000)
        self.sp_expected.setValue(0)

        self.ed_notes = QTextEdit(); self.ed_notes.setProperty("kb_label", "Notes")
        self.ed_notes.setPlaceholderText("Notes (optional)")
        self.ed_notes.setFixedHeight(90)

        form.addWidget(QLabel("User"), 0, 0)
        form.addWidget(self.ed_user, 0, 1)
        form.addWidget(QLabel("Drug"), 1, 0)
        form.addWidget(self.cb_drug, 1, 1)
        form.addWidget(QLabel("Batch"), 2, 0)
        form.addWidget(self.ed_batch, 2, 1)
        form.addWidget(QLabel("Expected"), 3, 0)
        form.addWidget(self.sp_expected, 3, 1)

        tt.addLayout(form)
        tt.addWidget(QLabel("Notes"))
        tt.addWidget(self.ed_notes)

        tt.addStretch(1)

        self.tabs.addTab(tab_txn, "Transaction")

        # ---- Operation tab (actions + confirm + QR)
        tab_op = QWidget()
        to = QVBoxLayout(tab_op)
        to.setSpacing(10)

        grp = QGroupBox("Operation")
        gl = QHBoxLayout(grp)
        self.btn_op_add = QPushButton("Receive")
        self.btn_op_remove = QPushButton("Dispense")
        self.btn_op_count = QPushButton("Count-only")
        for b in (self.btn_op_add, self.btn_op_remove, self.btn_op_count):
            b.setCheckable(True)
            gl.addWidget(b)
        self.btn_op_count.setChecked(True)
        to.addWidget(grp)

        self.btn_confirm = QPushButton("Confirm & Save")
        to.addWidget(self.btn_confirm)

        self.lbl_share_url = QLabel("URL: (share off)")
        self.lbl_share_url.setWordWrap(True)
        self.qr_label = QLabel()
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setMinimumHeight(180)
        to.addWidget(self.lbl_share_url)
        to.addWidget(self.qr_label)
        to.addStretch(1)

        self.tabs.addTab(tab_op, "Operation")

        # ---- Scale tab
        tab_scale = QWidget()
        ts = QVBoxLayout(tab_scale)
        ts.setSpacing(8)

        self.lbl_weight = QLabel("Weight: -- g (stable=--)")
        ts.addWidget(self.lbl_weight)

        self.btn_tare = QPushButton("Tare")
        self.btn_reset_scale = QPushButton("Reset scale")

        self.sp_ref = QDoubleSpinBox()
        self.sp_ref.setRange(0.0, 5000.0)
        self.sp_ref.setValue(100.0)
        self.sp_ref.setSuffix(" g")

        self.btn_cal = QPushButton("Calibrate")

        self.chk_stream = QCheckBox("Auto stream weight")
        self.chk_stream.setChecked(True)

        ts.addWidget(self.btn_tare)
        ts.addWidget(self.sp_ref)
        ts.addWidget(self.btn_cal)
        ts.addWidget(self.btn_reset_scale)
        ts.addWidget(self.chk_stream)
        ts.addStretch(1)

        self.tabs.addTab(tab_scale, "Scale")

        spl.addWidget(left)
        spl.addWidget(right)
        spl.setStretchFactor(0, 7)
        spl.setStretchFactor(1, 3)

        # Wiring signals
        self.btn_start.clicked.connect(self.sig_start)
        self.btn_stop.clicked.connect(self.sig_stop)
        self.btn_freeze.toggled.connect(self.sig_freeze)
        self.btn_retake.clicked.connect(self.sig_retake)
        self.chk_smoothing.toggled.connect(self.sig_smoothing)

        self.btn_confirm.clicked.connect(self.sig_confirm_save)

        self.btn_tare.clicked.connect(self.sig_tare)
        self.btn_reset_scale.clicked.connect(self.sig_reset_scale)
        self.btn_cal.clicked.connect(lambda: self.sig_calibrate.emit(float(self.sp_ref.value())))
        self.chk_stream.toggled.connect(self.sig_stream_weight)

        self.btn_op_add.clicked.connect(lambda: self._set_op("add"))
        self.btn_op_remove.clicked.connect(lambda: self._set_op("remove"))
        self.btn_op_count.clicked.connect(lambda: self._set_op("count_only"))

    def _set_op(self, op: str):
        # make exclusive
        self.btn_op_add.setChecked(op == "add")
        self.btn_op_remove.setChecked(op == "remove")
        self.btn_op_count.setChecked(op == "count_only")
        self.sig_op_type.emit(op)
