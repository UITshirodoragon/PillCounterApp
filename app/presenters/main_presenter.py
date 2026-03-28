from __future__ import annotations

import logging
import os
import shutil
from datetime import datetime
from typing import Optional

import cv2
import numpy as np
from PyQt6.QtCore import QObject, QThread, pyqtSlot, Qt
from PyQt6.QtGui import QImage, QPixmap, QDesktopServices
from PyQt6.QtWidgets import QApplication, QMessageBox, QFileDialog
from PyQt6.QtCore import QUrl

from app.core.bus import MessageBus
from app.core.config import AppConfig
from app.core.types import AppEvent, AppEventType, OpType, WeightStatus, InferResult, Frame
from app.data import db as dbmod
from app.data.repositories.drug_repo import DrugRepository
from app.data.repositories.inventory_repo import InventoryRepository
from app.data.repositories.txn_repo import TransactionRepository
from app.data.repositories.log_repo import LogRepository
from app.services.camera_service import CameraConfig
from app.services.postprocess_utils import draw_overlay
from app.services.report_service import ReportService, ReportInfo
from app.services.qr_service import make_qr_png

from app.workers.camera_worker import CameraWorker
from app.workers.infer_worker import InferWorker
from app.workers.serial_worker import SerialWorker
from app.workers.flask_worker import FlaskWorker

from app.ui.dialogs.drug_edit_dialog import DrugEditDialog
from app.ui.widgets.virtual_keyboard import KeyboardController


log = logging.getLogger("presenter")


def bgr_to_qimage(bgr: np.ndarray) -> QImage:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w, ch = rgb.shape
    bytes_per_line = ch * w
    return QImage(rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888).copy()


def get_lan_ip() -> str:
    import socket

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class MainPresenter(QObject):
    def __init__(self, window, cfg: AppConfig):
        super().__init__()
        self.window = window
        self.cfg = cfg
        self.bus = MessageBus()

        # DB
        dbmod.init_db(self.cfg.storage.root_dir)
        self.conn = dbmod.connect(self.cfg.storage.root_dir)
        self.repo_drug = DrugRepository(self.conn)
        self.repo_inv = InventoryRepository(self.conn)
        self.repo_txn = TransactionRepository(self.conn)
        self.repo_log = LogRepository(self.conn)

        # runtime state
        self._op_type: str = OpType.COUNT_ONLY.value
        self._last_frame: Optional[Frame] = None
        self._frozen_frame: Optional[Frame] = None
        self._last_infer: Optional[InferResult] = None
        self._last_weight: Optional[WeightStatus] = None

        self._lan_ip: str = get_lan_ip()
        self._share_visible_url: str = ""

        # Keyboard (global)
        app = QApplication.instance()
        self.kb_ctrl = KeyboardController(self.window.kb_widget)
        self.kb_ctrl.install(app)
        self.window.btn_kb_toggle.toggled.connect(self._on_toggle_keyboard)
        self.kb_ctrl.visibility_changed.connect(self._sync_kb_button)

        # workers/threads
        self._init_workers()

        # UI bindings
        self._bind_ui()
        self._sync_settings_page_from_cfg()

        # initial data
        self.refresh_drugs()
        self.refresh_inventory()

        # optional flask share on start
        if self.cfg.share.enable_qr_share:
            self.start_share_server()

    # ---------------- lifecycle ----------------
    def shutdown(self):
        # stop workers
        for w in (getattr(self, "camera_worker", None), getattr(self, "infer_worker", None), getattr(self, "serial_worker", None)):
            try:
                if w is not None:
                    w.stop()
            except Exception:
                pass
        try:
            self.flask_worker.stop()
        except Exception:
            pass

        # stop threads
        for th in (
            getattr(self, "camera_thread", None),
            getattr(self, "infer_thread", None),
            getattr(self, "serial_thread", None),
            getattr(self, "flask_thread", None),
        ):
            try:
                if th is not None:
                    th.quit()
                    th.wait(1000)
            except Exception:
                pass

        try:
            self.conn.close()
        except Exception:
            pass

    # ---------------- UI wiring ----------------
    def _bind_ui(self):
        cp = self.window.page_count
        ip = self.window.page_inventory
        sp = self.window.page_settings

        # Main navigation
        self.window.sig_show_page.connect(self._on_show_page)

        # Count page
        cp.sig_start.connect(self.on_start)
        cp.sig_stop.connect(self.on_stop)
        cp.sig_freeze.connect(self.on_freeze)
        cp.sig_retake.connect(self.on_retake)
        cp.sig_confirm_save.connect(self.on_confirm_save)
        cp.sig_op_type.connect(self.on_op_type_changed)
        cp.sig_smoothing.connect(self.on_smoothing_changed)
        cp.sig_tare.connect(self.serial_worker.cmd_tare)
        cp.sig_reset_scale.connect(self.serial_worker.cmd_reset_scale)
        cp.sig_calibrate.connect(self.serial_worker.cmd_calibrate)
        cp.sig_stream_weight.connect(self.serial_worker.set_stream)

        # Inventory page
        ip.sig_add_drug.connect(self.on_add_drug)
        ip.sig_edit_drug.connect(self.on_edit_drug)
        ip.sig_archive_drug.connect(self.on_archive_drug)
        ip.sig_search_drug.connect(self.on_search_drug)

        ip.sig_search_report.connect(self.on_search_report)
        ip.sig_select_report.connect(self.on_select_report)
        ip.sig_open_report.connect(self.on_open_report)
        ip.sig_delete_report.connect(self.on_delete_report)

        ip.sig_refresh_logs.connect(lambda: self.refresh_logs())
        ip.sig_clear_logs.connect(self.on_clear_logs)

        # Settings
        sp.sig_save.connect(self.on_save_settings)
        sp.sig_browse_model.connect(self.on_browse_model)

        # Status updates from workers
        self.camera_worker.status_changed.connect(self._ui_camera_status)
        self.serial_worker.status_changed.connect(self._ui_serial_status)
        self.serial_worker.weight_updated.connect(self._ui_weight)
        self.flask_worker.status.connect(self._ui_share_status)

        # Live data
        self.camera_worker.frame_ready.connect(self.on_frame)
        self.infer_worker.infer_ready.connect(self.on_infer)

        # bus events -> db logs
        self.bus.event_published.connect(self.on_event)

    @pyqtSlot(str)
    def _on_show_page(self, name: str):
        self.window.show_page(name)

    @pyqtSlot(bool)
    def _on_toggle_keyboard(self, checked: bool):
        if checked:
            self.kb_ctrl.show_keyboard(auto=False)
        else:
            self.kb_ctrl.hide_keyboard(manual=True)

    @pyqtSlot(bool)
    def _sync_kb_button(self, vis: bool):
        # Avoid re-entrant toggled->show/hide loops.
        btn = self.window.btn_kb_toggle
        if btn.isChecked() == vis:
            return
        btn.blockSignals(True)
        btn.setChecked(vis)
        btn.blockSignals(False)

    def _sync_settings_page_from_cfg(self):
        sp = self.window.page_settings
        sp.sp_cam_idx.setValue(int(self.cfg.camera.device_index))
        sp.sp_cam_fps.setValue(int(self.cfg.camera.fps))

        sp.ed_port.setText(self.cfg.serial.port)
        sp.sp_baud.setValue(int(self.cfg.serial.baud))
        sp.chk_stream.setChecked(bool(self.cfg.serial.stream_weight))

        sp.chk_share.setChecked(bool(self.cfg.share.enable_qr_share))
        sp.sp_share_port.setValue(int(self.cfg.share.port))

        ms = self.cfg.model
        sp.sp_rt_fps.setValue(int(ms.realtime_fps))
        sp.sp_thr.setValue(int(ms.threshold * 100))
        sp.sp_ksize.setValue(int(ms.nms_ksize))
        sp.sp_max_peaks.setValue(int(ms.max_peaks))
        sp.sp_smooth.setValue(float(ms.smoothing_alpha))
        sp.ed_model_path.setText(ms.model_path)
        sp.ed_model_arch.setText(ms.model_arch)

        self._apply_model_settings_to_infer()
        self.serial_worker.set_stream(self.cfg.serial.stream_weight)

    def _apply_model_settings_to_infer(self):
        ms = self.cfg.model
        self.infer_worker.set_model(ms.model_path, ms.model_arch)
        self.infer_worker.set_params(
            ms.realtime_fps,
            ms.smoothing_alpha,
            ms.nms_ksize,
            ms.max_peaks,
            int(ms.threshold * 100),
        )

    # ---------------- workers ----------------
    def _init_workers(self):
        # Camera
        self.camera_thread = QThread()
        cam_cfg = CameraConfig(
            device_index=self.cfg.camera.device_index,
            width=self.cfg.camera.width,
            height=self.cfg.camera.height,
            fps=self.cfg.camera.fps,
        )
        self.camera_worker = CameraWorker(self.bus, cam_cfg)
        self.camera_worker.moveToThread(self.camera_thread)
        self.camera_thread.started.connect(self.camera_worker.start)

        # Infer
        self.infer_thread = QThread()
        self.infer_worker = InferWorker(self.bus)
        self.infer_worker.moveToThread(self.infer_thread)
        self.infer_thread.started.connect(self.infer_worker.start)

        # Serial
        self.serial_thread = QThread()
        self.serial_worker = SerialWorker(self.bus, self.cfg.serial.port, self.cfg.serial.baud)
        self.serial_worker.moveToThread(self.serial_thread)
        self.serial_thread.started.connect(self.serial_worker.start)

        # Flask
        self.flask_thread = QThread()
        self.flask_worker = FlaskWorker(self.bus, self.cfg.storage.reports_dir)
        self.flask_worker.moveToThread(self.flask_thread)
        self.flask_thread.started.connect(lambda: None)

        # Start threads
        self.camera_thread.start()
        self.infer_thread.start()
        self.serial_thread.start()
        self.flask_thread.start()

    # ---------------- events & logging ----------------
    @pyqtSlot(object)
    def on_event(self, ev: AppEvent):
        try:
            self.repo_log.add(ev.typ.value, ev.source, ev.message)
            self.conn.commit()
        except Exception:
            pass
        self.refresh_logs()

    # ---------------- status UI ----------------
    @pyqtSlot(bool)
    def _ui_camera_status(self, ok: bool):
        self.window.lbl_cam.setText(f"Camera: {'Connected' if ok else 'Disconnected'}")

    @pyqtSlot(bool)
    def _ui_serial_status(self, ok: bool):
        self.window.lbl_serial.setText(f"Nucleo: {'Connected' if ok else 'Disconnected'}")

    @pyqtSlot(object)
    def _ui_weight(self, ws: WeightStatus):
        self._last_weight = ws
        self.window.lbl_weight.setText(f"Weight: {ws.weight_g:.2f} g")
        try:
            self.window.page_count.lbl_weight.setText(f"Weight: {ws.weight_g:.2f} g (stable={ws.stable})")
        except Exception:
            pass

    @pyqtSlot(str)
    def _ui_share_status(self, url: str):
        # Flask emits base url with the bind host (0.0.0.0/127.0.0.1). Convert to LAN.
        if not url:
            self._share_visible_url = ""
            self.window.lbl_flask.setText("Share: Off")
            return

        port = int(self.cfg.share.port)
        self._share_visible_url = f"http://{self._lan_ip}:{port}"
        self.window.lbl_flask.setText(f"Share: {self._share_visible_url}")

    # ---------------- live data ----------------
    @pyqtSlot(object)
    def on_frame(self, fr: Frame):
        if self._frozen_frame is None:
            self._last_frame = fr
            fr_use = fr
        else:
            fr_use = self._frozen_frame

        bgr = fr_use.bgr
        if self._last_infer is not None:
            bgr = draw_overlay(bgr, self._last_infer.centers, self._last_infer.count, self._last_infer.mask_u8)

        qim = bgr_to_qimage(bgr)
        pix = QPixmap.fromImage(qim)
        self.window.page_count.preview.setPixmap(
            pix.scaled(
                self.window.page_count.preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    @pyqtSlot(object)
    def on_infer(self, res: InferResult):
        self._last_infer = res
        self.window.page_count.lbl_count.setText(f"Count: {res.count}")
        # Preview update is driven by camera frames (prevents flicker).

    # ---------------- actions ----------------
    @pyqtSlot()
    def on_start(self):
        self.on_retake()
        self.bus.publish(AppEvent(AppEventType.LOG, "app", "Start"))

    @pyqtSlot()
    def on_stop(self):
        self.bus.publish(AppEvent(AppEventType.LOG, "app", "Stop"))

    @pyqtSlot(bool)
    def on_freeze(self, freeze: bool):
        if freeze:
            if self._last_frame is not None:
                self._frozen_frame = self._last_frame
            self.infer_worker.set_freeze(True)
            self.bus.publish(AppEvent(AppEventType.LOG, "app", "Freeze"))
        else:
            self.on_retake()

    @pyqtSlot()
    def on_retake(self):
        self._frozen_frame = None
        self.window.page_count.btn_freeze.setChecked(False)
        self.infer_worker.set_freeze(False)
        self.bus.publish(AppEvent(AppEventType.LOG, "app", "Retake"))

    @pyqtSlot(bool)
    def on_smoothing_changed(self, enabled: bool):
        self.cfg.model.smoothing_alpha = 0.35 if enabled else 0.0
        self._apply_model_settings_to_infer()

    @pyqtSlot(str)
    def on_op_type_changed(self, op: str):
        self._op_type = op

    @pyqtSlot()
    def on_confirm_save(self):
        fr = self._frozen_frame or self._last_frame
        if fr is None:
            self.bus.publish(AppEvent(AppEventType.ERROR, "app", "No frame to save"))
            return
        if self._last_infer is None:
            self.bus.publish(AppEvent(AppEventType.ERROR, "app", "No inference result yet"))
            return

        cp = self.window.page_count
        user = cp.ed_user.text().strip()
        drug_text = cp.cb_drug.currentText().strip()
        batch = cp.ed_batch.text().strip()
        notes = cp.ed_notes.toPlainText().strip()
        expected = int(cp.sp_expected.value())
        expected_val = expected if expected > 0 else None

        # Resolve drug (name or code). If not found -> auto create (MVP).
        drug_id = None
        drug_name = ""
        drug_code = ""
        if drug_text:
            drugs = self.repo_drug.list_active()
            for d in drugs:
                if drug_text.lower() == str(d["name"]).lower() or (
                    d["code"] and drug_text.lower() == str(d["code"]).lower()
                ):
                    drug_id = int(d["id"])
                    drug_name = str(d["name"])
                    drug_code = str(d["code"] or "")
                    break
            if drug_id is None:
                drug_id = int(self.repo_drug.create(drug_text, code=""))
                drug_name = drug_text
                drug_code = ""
        else:
            drug_name = "(none)"

        pred_count = int(self._last_infer.count)
        delta = int(pred_count - expected_val) if expected_val is not None else None

        inv_delta = 0
        if self._op_type == OpType.RECEIVE.value:
            inv_delta = +pred_count
        elif self._op_type == OpType.DISPENSE.value:
            inv_delta = -pred_count

        ts_dt = datetime.now()
        ts = ts_dt.isoformat(timespec="seconds")

        # Atomic-ish save: DB transaction + filesystem writes.
        folder = ""
        try:
            self.conn.execute("BEGIN")
            txn_id = int(
                self.repo_txn.create(
                    ts=ts,
                    user_name=user,
                    drug_id=drug_id,
                    op_type=self._op_type,
                    predicted_count=pred_count,
                    expected_count=expected_val,
                    delta=delta,
                    weight_value=(self._last_weight.weight_g if self._last_weight else None),
                    weight_stable=(self._last_weight.stable if self._last_weight else None),
                    notes=(notes if not batch else f"batch={batch}; {notes}".strip()),
                    raw_path="",
                    overlay_path="",
                    report_md_path="",
                    report_pdf_path="",
                )
            )

            rep = ReportService(self.cfg.storage.reports_dir)
            folder = rep.txn_folder(ts_dt, txn_id)
            raw_path = os.path.join(folder, "raw.jpg")
            overlay_path = os.path.join(folder, "overlay.jpg")

            # write images
            cv2.imwrite(raw_path, fr.bgr)
            overlay = draw_overlay(fr.bgr, self._last_infer.centers, pred_count, self._last_infer.mask_u8)
            cv2.imwrite(overlay_path, overlay)

            info = ReportInfo(
                txn_id=txn_id,
                ts=ts,
                user_name=user,
                drug_name=drug_name,
                drug_code=drug_code,
                op_type=self._op_type,
                predicted_count=pred_count,
                expected_count=expected_val,
                delta=delta,
                weight_value=(self._last_weight.weight_g if self._last_weight else None),
                weight_stable=(self._last_weight.stable if self._last_weight else None),
                notes=(notes if not batch else f"batch={batch}; {notes}".strip()),
                raw_path=raw_path,
                overlay_path=overlay_path,
            )

            md_path = rep.write_markdown(folder, info)
            pdf_path = rep.write_pdf(folder, info)

            # update paths
            self.conn.execute(
                "UPDATE transactions SET raw_path=?, overlay_path=?, report_md_path=?, report_pdf_path=? WHERE id=?",
                (raw_path, overlay_path, md_path, pdf_path, int(txn_id)),
            )

            # update inventory snapshot
            if drug_id is not None and inv_delta != 0:
                self.repo_inv.apply_delta(int(drug_id), int(inv_delta))

            self.conn.commit()

            self.bus.publish(AppEvent(AppEventType.LOG, "app", f"Saved txn {txn_id}"))
            self.refresh_drugs()
            self.refresh_inventory()

            # Update QR on operation tab
            folder_rel = os.path.relpath(folder, self.cfg.storage.reports_dir).replace("\\", "/")
            self._update_qr_for_report(folder_rel)

        except Exception as e:
            log.exception("Save failed")
            try:
                self.conn.rollback()
            except Exception:
                pass
            # best-effort cleanup
            if folder and os.path.isdir(folder):
                try:
                    shutil.rmtree(folder, ignore_errors=True)
                except Exception:
                    pass
            self.bus.publish(AppEvent(AppEventType.ERROR, "app", f"Save failed: {e}"))

    def _qr_link_for_folder(self, folder_rel: str) -> str:
        if not self.cfg.share.enable_qr_share:
            return ""
        port = int(self.cfg.share.port)
        base = f"http://{self._lan_ip}:{port}"
        return f"{base}/reports/{folder_rel}/report.pdf"

    def _update_qr_for_report(self, folder_rel: str):
        cp = self.window.page_count
        link = self._qr_link_for_folder(folder_rel)
        if not link:
            cp.lbl_share_url.setText("URL: (share off)")
            cp.qr_label.clear()
            return

        cp.lbl_share_url.setText(f"URL: {link}")
        qr_path = os.path.join(self.cfg.storage.reports_dir, folder_rel, "qr.png")
        try:
            make_qr_png(link, qr_path)
        except Exception as e:
            self.bus.publish(AppEvent(AppEventType.ERROR, "app", f"QR gen failed: {e}"))
            return

        pix = QPixmap(qr_path)
        cp.qr_label.setPixmap(
            pix.scaled(
                cp.qr_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    # ---------------- inventory ----------------
    def refresh_drugs(self):
        drugs = self.repo_drug.list_active()
        cb = self.window.page_count.cb_drug
        cur = cb.currentText()
        cb.blockSignals(True)
        cb.clear()
        for d in drugs:
            cb.addItem(str(d["name"]), int(d["id"]))
        cb.blockSignals(False)
        if cur:
            cb.setCurrentText(cur)

    def refresh_inventory(self):
        self._inventory_rows = self.repo_inv.list_with_drugs()
        self._reports_rows = self.repo_txn.list_recent(200)
        self.refresh_inventory_table()
        self.refresh_reports_table()
        self.refresh_logs()

    def refresh_inventory_table(self, q: str | None = None):
        ip = self.window.page_inventory
        rows = list(self._inventory_rows)
        qv = (q if q is not None else ip.ed_search_drug.text()).strip().lower()
        if qv:
            rows = [r for r in rows if qv in str(r["name"]).lower() or qv in str(r["code"] or "").lower()]
        ip.set_drugs(rows)

    def refresh_reports_table(self, q: str | None = None):
        ip = self.window.page_inventory
        qv = (q if q is not None else ip.ed_search_report.text()).strip()
        rows = self.repo_txn.search(qv, limit=200)
        ip.set_reports(rows)
        # update right pane for the first row (if any)
        if rows:
            ip.tbl_reports.selectRow(0)

    def refresh_logs(self):
        ip = self.window.page_inventory
        logs = self.repo_log.list_recent(200)
        lines = [f"{r['ts']} [{r['level']}] {r['source']}: {r['message']}" for r in logs]
        ip.set_logs("\n".join(lines))

    @pyqtSlot(str)
    def on_search_drug(self, q: str):
        self.refresh_inventory_table(q)

    @pyqtSlot(str)
    def on_search_report(self, q: str):
        self.refresh_reports_table(q)

    @pyqtSlot(int)
    def on_select_report(self, txn_id: int):
        ip = self.window.page_inventory
        row = self.repo_txn.get_by_id(int(txn_id))
        if row is None:
            ip.set_report_details("(not found)")
            ip.qr_preview.clear()
            return

        details = [
            f"Txn ID: {row['id']}",
            f"Time: {row['ts']}",
            f"User: {row['user_name']}",
            f"Drug: {row['drug_name'] or ''} ({row['drug_code'] or ''})",
            f"Op: {row['op_type']}",
            f"Pred: {row['predicted_count']}  Expected: {row['expected_count']}  Delta: {row['delta']}",
            f"Weight: {row['weight_value']} (stable={row['weight_stable']})",
        ]
        if row['notes']:
            details.append(f"Notes: {row['notes']}")
        ip.set_report_details("\n".join(details))

        # QR (if share enabled)
        pdf_path = str(row["report_pdf_path"] or "")
        if pdf_path and os.path.exists(pdf_path) and self.cfg.share.enable_qr_share:
            folder = os.path.dirname(pdf_path)
            folder_rel = os.path.relpath(folder, self.cfg.storage.reports_dir).replace("\\", "/")
            link = self._qr_link_for_folder(folder_rel)
            qr_path = os.path.join(folder, "qr.png")
            try:
                make_qr_png(link, qr_path)
                pix = QPixmap(qr_path)
                ip.qr_preview.setPixmap(
                    pix.scaled(
                        ip.qr_preview.size(),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            except Exception:
                ip.qr_preview.clear()
        else:
            ip.qr_preview.clear()

    @pyqtSlot(int)
    def on_open_report(self, txn_id: int):
        row = self.repo_txn.get_by_id(int(txn_id))
        if row is None:
            return
        pdf_path = str(row["report_pdf_path"] or "")
        if not pdf_path or not os.path.exists(pdf_path):
            self.bus.publish(AppEvent(AppEventType.ERROR, "app", "PDF not found"))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(pdf_path))

    @pyqtSlot(int)
    def on_delete_report(self, txn_id: int):
        row = self.repo_txn.get_by_id(int(txn_id))
        if row is None:
            return

        # Confirm
        resp = QMessageBox.question(
            self.window,
            "Delete report",
            f"Delete transaction {txn_id}? This will also adjust inventory snapshot.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if resp != QMessageBox.StandardButton.Yes:
            return

        try:
            self.conn.execute("BEGIN")

            # revert inventory snapshot if needed
            drug_id = row["drug_id"]
            pred = int(row["predicted_count"] or 0)
            op = str(row["op_type"] or "")
            if drug_id is not None and pred:
                if op == OpType.RECEIVE.value:
                    self.repo_inv.apply_delta(int(drug_id), -pred)
                elif op == OpType.DISPENSE.value:
                    self.repo_inv.apply_delta(int(drug_id), +pred)

            self.repo_txn.delete(int(txn_id))
            self.conn.commit()

            # delete folder
            pdf_path = str(row["report_pdf_path"] or "")
            folder = os.path.dirname(pdf_path) if pdf_path else ""
            if folder and os.path.isdir(folder):
                shutil.rmtree(folder, ignore_errors=True)

            self.bus.publish(AppEvent(AppEventType.LOG, "app", f"Deleted txn {txn_id}"))
            self.refresh_inventory()

        except Exception as e:
            log.exception("Delete report failed")
            try:
                self.conn.rollback()
            except Exception:
                pass
            self.bus.publish(AppEvent(AppEventType.ERROR, "app", f"Delete failed: {e}"))

    @pyqtSlot()
    def on_clear_logs(self):
        resp = QMessageBox.question(
            self.window,
            "Clear logs",
            "Delete all system logs?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if resp != QMessageBox.StandardButton.Yes:
            return
        try:
            self.conn.execute("BEGIN")
            self.repo_log.clear_all()
            self.conn.commit()
            self.refresh_logs()
        except Exception as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            self.bus.publish(AppEvent(AppEventType.ERROR, "app", f"Clear logs failed: {e}"))

    # ---------------- drugs CRUD ----------------
    def on_add_drug(self):
        dlg = DrugEditDialog("Add drug", parent=self.window)
        if dlg.exec():
            name, code, reorder = dlg.get_values()
            if name:
                self.repo_drug.create(name, code, reorder)
                self.conn.commit()
                self.refresh_drugs()
                self.refresh_inventory()

    def on_edit_drug(self):
        ip = self.window.page_inventory
        drug_id = ip.selected_drug_id()
        if drug_id is None:
            return
        d = self.repo_drug.get(int(drug_id))
        if d is None:
            return
        dlg = DrugEditDialog(
            "Edit drug",
            name=str(d["name"]),
            code=str(d["code"] or ""),
            reorder_level=int(d["reorder_level"] or 0),
            parent=self.window,
        )
        if dlg.exec():
            name, code, reorder = dlg.get_values()
            if name:
                self.repo_drug.update(int(drug_id), name, code, reorder, is_archived=False)
                self.conn.commit()
                self.refresh_drugs()
                self.refresh_inventory()

    def on_archive_drug(self):
        ip = self.window.page_inventory
        drug_id = ip.selected_drug_id()
        if drug_id is None:
            return
        d = self.repo_drug.get(int(drug_id))
        if d is None:
            return
        self.repo_drug.update(int(drug_id), str(d["name"]), str(d["code"] or ""), int(d["reorder_level"] or 0), is_archived=True)
        self.conn.commit()
        self.refresh_drugs()
        self.refresh_inventory()

    # ---------------- settings & share ----------------
    def on_browse_model(self):
        path, _ = QFileDialog.getOpenFileName(self.window, "Select model (.pth)", "", "PyTorch model (*.pth)")
        if path:
            self.window.page_settings.ed_model_path.setText(path)

    def on_save_settings(self):
        sp = self.window.page_settings
        self.cfg.camera.device_index = int(sp.sp_cam_idx.value())
        self.cfg.camera.fps = int(sp.sp_cam_fps.value())

        self.cfg.model.model_path = sp.ed_model_path.text().strip()
        self.cfg.model.model_arch = sp.ed_model_arch.text().strip()
        self.cfg.model.threshold = float(sp.sp_thr.value()) / 100.0
        self.cfg.model.nms_ksize = int(sp.sp_ksize.value())
        self.cfg.model.max_peaks = int(sp.sp_max_peaks.value())
        self.cfg.model.realtime_fps = int(sp.sp_rt_fps.value())
        self.cfg.model.smoothing_alpha = float(sp.sp_smooth.value())

        self.cfg.serial.port = sp.ed_port.text().strip()
        self.cfg.serial.baud = int(sp.sp_baud.value())
        self.cfg.serial.stream_weight = bool(sp.chk_stream.isChecked())

        self.cfg.share.enable_qr_share = bool(sp.chk_share.isChecked())
        self.cfg.share.port = int(sp.sp_share_port.value())
        self.cfg.share.bind_all = True

        self.cfg.save("config.json")

        # apply to workers
        self.serial_worker.set_port(self.cfg.serial.port, self.cfg.serial.baud)
        self.serial_worker.set_stream(self.cfg.serial.stream_weight)
        self._apply_model_settings_to_infer()

        if self.cfg.share.enable_qr_share:
            self.start_share_server()
        else:
            self.stop_share_server()

        self.bus.publish(AppEvent(AppEventType.LOG, "app", "Settings saved"))

        # Camera settings are not hot-reloaded in MVP (restart app to apply camera change).

    def start_share_server(self):
        host = "0.0.0.0" if self.cfg.share.bind_all else "127.0.0.1"
        self.flask_worker.configure(host, int(self.cfg.share.port))
        self.flask_worker.start()

    def stop_share_server(self):
        self.flask_worker.stop()
