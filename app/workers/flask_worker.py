from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot
from flask import Flask, send_from_directory, abort
from werkzeug.serving import make_server

from app.core.bus import MessageBus
from app.core.types import AppEvent, AppEventType

log = logging.getLogger("flask_worker")


def _create_app(reports_root: str) -> Flask:
    app = Flask(__name__)
    reports_root = os.path.abspath(reports_root)

    @app.get("/")
    def index():
        # Minimal landing page listing last 30 report.pdf
        items = []
        for dirpath, dirnames, filenames in os.walk(reports_root):
            if "report.pdf" in filenames:
                rel = os.path.relpath(dirpath, reports_root)
                items.append(rel.replace("\\", "/"))
        items = sorted(items, reverse=True)[:30]

        html = ["<html><head><meta charset='utf-8'><title>Pill Counter Reports</title></head><body>"]
        html.append("<h2>Pill Counter Reports</h2>")
        if not items:
            html.append("<p>No reports found.</p>")
        else:
            html.append("<ul>")
            for rel in items:
                html.append(f"<li><a href='/reports/{rel}/report.pdf'>{rel}/report.pdf</a></li>")
            html.append("</ul>")
        html.append("</body></html>")
        return "\n".join(html)

    @app.get("/reports/<path:subpath>")
    def reports(subpath: str):
        # Serve any file under reports_root
        subpath = subpath.replace("..", "")
        full_dir = os.path.join(reports_root, os.path.dirname(subpath))
        fname = os.path.basename(subpath)
        if not os.path.exists(os.path.join(full_dir, fname)):
            abort(404)
        return send_from_directory(full_dir, fname, as_attachment=False)

    return app


class FlaskWorker(QObject):
    status = pyqtSignal(str)  # base_url

    def __init__(self, bus: MessageBus, reports_root: str):
        super().__init__()
        self.bus = bus
        self.reports_root = reports_root
        self._srv = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._host = "127.0.0.1"
        self._port = 5000

    @pyqtSlot(str, int)
    def configure(self, host: str, port: int):
        self._host = host
        self._port = int(port)

    @pyqtSlot()
    def start(self):
        if self._running:
            return
        self._running = True
        app = _create_app(self.reports_root)
        try:
            self._srv = make_server(self._host, self._port, app, threaded=True)
        except Exception as e:
            self.bus.publish(AppEvent(AppEventType.ERROR, "flask", f"Cannot start server: {e}"))
            self._running = False
            return

        def _run():
            log.info("Flask serving at http://%s:%d", self._host, self._port)
            self.bus.publish(AppEvent(AppEventType.FLASK_STATUS, "flask", "running"))
            self._srv.serve_forever()

        self._thread = threading.Thread(target=_run, daemon=True)
        self._thread.start()
        self.status.emit(f"http://{self._host}:{self._port}")

    @pyqtSlot()
    def stop(self):
        if not self._running:
            return
        self._running = False
        try:
            if self._srv is not None:
                self._srv.shutdown()
        except Exception:
            pass
        self._srv = None
        self.status.emit("")
        self.bus.publish(AppEvent(AppEventType.FLASK_STATUS, "flask", "stopped"))
