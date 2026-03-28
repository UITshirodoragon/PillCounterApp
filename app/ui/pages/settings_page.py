from __future__ import annotations

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit, QPushButton,
    QSpinBox, QDoubleSpinBox, QCheckBox, QFileDialog
)
from PyQt6.QtCore import pyqtSignal


class SettingsPage(QWidget):
    sig_save = pyqtSignal()
    sig_browse_model = pyqtSignal()

    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(10)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        # Camera
        self.sp_cam_idx = QSpinBox()
        self.sp_cam_idx.setRange(0, 10)
        self.sp_cam_fps = QSpinBox()
        self.sp_cam_fps.setRange(1, 60)

        # Model
        self.ed_model_path = QLineEdit(); self.ed_model_path.setProperty("kb_label", "Model path")
        self.btn_browse = QPushButton("Browse")
        self.ed_model_arch = QLineEdit(); self.ed_model_arch.setProperty("kb_label", "Model arch")
        self.ed_model_arch.setPlaceholderText("Networks.model_dict key, e.g. PANet")

        self.sp_thr = QSpinBox()
        self.sp_thr.setRange(1, 99)  # percent
        self.sp_ksize = QSpinBox()
        self.sp_ksize.setRange(3, 21)
        self.sp_ksize.setSingleStep(2)
        self.sp_max_peaks = QSpinBox()
        self.sp_max_peaks.setRange(10, 5000)
        self.sp_rt_fps = QSpinBox()
        self.sp_rt_fps.setRange(1, 30)
        self.sp_smooth = QDoubleSpinBox()
        self.sp_smooth.setRange(0.0, 0.95)
        self.sp_smooth.setSingleStep(0.05)

        # Serial
        self.ed_port = QLineEdit(); self.ed_port.setProperty("kb_label", "Serial port")
        self.sp_baud = QSpinBox()
        self.sp_baud.setRange(1200, 2000000)
        self.chk_stream = QCheckBox("Stream weight by default")

        # Share
        self.chk_share = QCheckBox("Enable QR share (LAN)")
        self.sp_share_port = QSpinBox()
        self.sp_share_port.setRange(1024, 65535)

        r = 0
        grid.addWidget(QLabel("Camera index"), r, 0)
        grid.addWidget(self.sp_cam_idx, r, 1)
        grid.addWidget(QLabel("Camera FPS"), r, 2)
        grid.addWidget(self.sp_cam_fps, r, 3)
        r += 1

        grid.addWidget(QLabel("Model path"), r, 0)
        grid.addWidget(self.ed_model_path, r, 1, 1, 2)
        grid.addWidget(self.btn_browse, r, 3)
        r += 1

        grid.addWidget(QLabel("Model arch"), r, 0)
        grid.addWidget(self.ed_model_arch, r, 1, 1, 3)
        r += 1

        grid.addWidget(QLabel("Threshold (%)"), r, 0)
        grid.addWidget(self.sp_thr, r, 1)
        grid.addWidget(QLabel("NMS ksize"), r, 2)
        grid.addWidget(self.sp_ksize, r, 3)
        r += 1

        grid.addWidget(QLabel("Realtime FPS"), r, 0)
        grid.addWidget(self.sp_rt_fps, r, 1)
        grid.addWidget(QLabel("Max peaks"), r, 2)
        grid.addWidget(self.sp_max_peaks, r, 3)
        r += 1

        grid.addWidget(QLabel("Smoothing alpha"), r, 0)
        grid.addWidget(self.sp_smooth, r, 1)
        r += 1

        grid.addWidget(QLabel("Serial port"), r, 0)
        grid.addWidget(self.ed_port, r, 1)
        grid.addWidget(QLabel("Baud"), r, 2)
        grid.addWidget(self.sp_baud, r, 3)
        r += 1

        grid.addWidget(self.chk_stream, r, 0, 1, 2)
        r += 1

        grid.addWidget(self.chk_share, r, 0, 1, 2)
        grid.addWidget(QLabel("Share port"), r, 2)
        grid.addWidget(self.sp_share_port, r, 3)
        r += 1

        root.addLayout(grid)
        root.addStretch(1)

        self.btn_save = QPushButton("Save Settings")
        root.addWidget(self.btn_save)

        self.btn_save.clicked.connect(self.sig_save)
        self.btn_browse.clicked.connect(self.sig_browse_model)
