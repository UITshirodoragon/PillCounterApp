from __future__ import annotations

import sys
import os

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QLibraryInfo

from app.core.config import AppConfig
from app.core.logger import setup_logging
from app.ui.start_screen import StartScreen
from app.ui.main_window import MainWindow
from app.presenters.main_presenter import MainPresenter


# --- FIX PATH START ---
# 1. Lấy đường dẫn cài đặt của PyQt6
path = QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)
print(f"Plugin Path gốc: {path}")

# 2. Đôi khi pip cài đặt vào site-packages/PyQt6/Qt6/plugins
# Chúng ta cần đảm bảo biến môi trường trỏ đúng vào đó
# Hãy tìm thư mục 'site-packages' trong máy bạn để check đường dẫn chính xác
# Dưới đây là code tự động thêm đường dẫn plugin hiện tại vào biến môi trường
os.environ["QT_PLUGIN_PATH"] = path 
# --- FIX PATH END ---

# MUST be set BEFORE QApplication()
os.environ["QT_IM_MODULE"] = "qtvirtualkeyboard"
os.environ["QT_VIRTUALKEYBOARD_DESKTOP_DISABLE"] = "1"  # <--- enable on desktop

def main():
    cfg = AppConfig.load("config.json")
    setup_logging(cfg.storage.logs_dir)

    app = QApplication(sys.argv)

    start = StartScreen("Pill Counter")
    start.showFullScreen()

    state = {"win": None, "presenter": None}

    def _enter():
        start.hide()
        win = MainWindow(qss_path="resources/styles/app.qss")
        presenter = MainPresenter(win, cfg)
        state["win"] = win
        state["presenter"] = presenter
        win.showFullScreen()

        def _shutdown():
            try:
                presenter.shutdown()
            except Exception:
                pass
        app.aboutToQuit.connect(_shutdown)

    start.start_requested.connect(_enter)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
