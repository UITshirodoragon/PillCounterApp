from __future__ import annotations

from PyQt6.QtWidgets import QDialog, QVBoxLayout, QGridLayout, QLabel, QLineEdit, QSpinBox, QPushButton, QHBoxLayout


class DrugEditDialog(QDialog):
    def __init__(self, title: str = "Drug", name: str = "", code: str = "", reorder_level: int = 0, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)

        root = QVBoxLayout(self)
        grid = QGridLayout()

        self.ed_name = QLineEdit(); self.ed_name.setProperty("kb_label", "Drug name")
        self.ed_name.setText(name)
        self.ed_code = QLineEdit(); self.ed_code.setProperty("kb_label", "Drug code")
        self.ed_code.setText(code)
        self.sp_reorder = QSpinBox()
        self.sp_reorder.setRange(0, 100000)
        self.sp_reorder.setValue(int(reorder_level))

        grid.addWidget(QLabel("Name"), 0, 0)
        grid.addWidget(self.ed_name, 0, 1)
        grid.addWidget(QLabel("Code"), 1, 0)
        grid.addWidget(self.ed_code, 1, 1)
        grid.addWidget(QLabel("Reorder level"), 2, 0)
        grid.addWidget(self.sp_reorder, 2, 1)

        root.addLayout(grid)

        btns = QHBoxLayout()
        self.btn_ok = QPushButton("OK")
        self.btn_cancel = QPushButton("Cancel")
        btns.addStretch(1)
        btns.addWidget(self.btn_ok)
        btns.addWidget(self.btn_cancel)
        root.addLayout(btns)

        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)

    def get_values(self):
        return (
            self.ed_name.text().strip(),
            self.ed_code.text().strip(),
            int(self.sp_reorder.value()),
        )
