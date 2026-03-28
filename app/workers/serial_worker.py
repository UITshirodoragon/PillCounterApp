from __future__ import annotations

import logging
import queue
import time
import threading
from typing import Optional, Tuple

import serial  # type: ignore
from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot

from app.core.bus import MessageBus
from app.core.types import AppEvent, AppEventType, WeightStatus
from app.services.serial_service import (
    SerialProtocol,
    SerialFrame,
    CMD_PING, CMD_GET_WEIGHT, CMD_TARE, CMD_CALIBRATE, CMD_RESET_SCALE, CMD_SET_STREAM,
    EVT_WEIGHT, unpack_weight_event,
    pack_float32_le,
)

log = logging.getLogger("serial_worker")


class SerialWorker(QObject):
    status_changed = pyqtSignal(bool)     # connected
    weight_updated = pyqtSignal(object)   # WeightStatus

    def __init__(self, bus: MessageBus, port: str, baud: int):
        super().__init__()
        self.bus = bus

        self._lock = threading.Lock()
        self._port = port
        self._baud = int(baud)
        self._pending_reopen = False

        self._running = False
        self._ser: Optional[serial.Serial] = None
        self._txq: "queue.Queue[bytes]" = queue.Queue(maxsize=100)
        self._rxbuf = bytearray()

        self._stream = True
        self._connected = False

    @pyqtSlot(str, int)
    def set_port(self, port: str, baud: int):
        with self._lock:
            self._port = port
            self._baud = int(baud)
            self._pending_reopen = True

    @pyqtSlot(bool)
    def set_stream(self, enable: bool):
        self._stream = bool(enable)
        self.send_cmd(CMD_SET_STREAM, bytes([1 if self._stream else 0]))

    @pyqtSlot()
    def start(self):
        self._running = True
        self._loop()

    @pyqtSlot()
    def stop(self):
        self._running = False
        self._close()

    @pyqtSlot(int, bytes)
    def send_cmd(self, cmd: int, payload: bytes = b""):
        try:
            self._txq.put_nowait(SerialProtocol.encode(int(cmd), payload))
        except queue.Full:
            self.bus.publish(AppEvent(AppEventType.LOG, "serial", "TX queue full - dropping command"))

    # UI-facing convenience slots
    @pyqtSlot()
    def cmd_ping(self):
        self.send_cmd(CMD_PING)

    @pyqtSlot()
    def cmd_get_weight(self):
        self.send_cmd(CMD_GET_WEIGHT)

    @pyqtSlot()
    def cmd_tare(self):
        self.send_cmd(CMD_TARE)

    @pyqtSlot(float)
    def cmd_calibrate(self, ref_weight: float):
        self.send_cmd(CMD_CALIBRATE, pack_float32_le(float(ref_weight)))

    @pyqtSlot()
    def cmd_reset_scale(self):
        self.send_cmd(CMD_RESET_SCALE)

    def _set_connected(self, ok: bool):
        if ok != self._connected:
            self._connected = ok
            self.status_changed.emit(ok)
            self.bus.publish(AppEvent(AppEventType.SERIAL_STATUS, "serial", "connected" if ok else "disconnected"))

    def _open(self) -> bool:
        with self._lock:
            port = self._port
            baud = self._baud
            self._pending_reopen = False
        try:
            self._ser = serial.Serial(port, baud, timeout=0.05)
            self._rxbuf.clear()
            self._set_connected(True)
            # enable stream
            self.send_cmd(CMD_SET_STREAM, bytes([1 if self._stream else 0]))
            log.info("Serial connected: %s @ %d", port, baud)
            return True
        except Exception as e:
            self._ser = None
            self._set_connected(False)
            self.bus.publish(AppEvent(AppEventType.SERIAL_STATUS, "serial", f"disconnected: {e}"))
            return False

    def _close(self):
        try:
            if self._ser is not None:
                self._ser.close()
        except Exception:
            pass
        self._ser = None
        self._set_connected(False)

    def _loop(self):
        last_try = 0.0

        while self._running:
            with self._lock:
                need_reopen = self._pending_reopen

            if self._ser is None or need_reopen:
                self._close()
                now = time.time()
                if now - last_try > 1.0:
                    last_try = now
                    self._open()
                time.sleep(0.05)
                continue

            # TX
            try:
                pkt = self._txq.get_nowait()
                self._ser.write(pkt)
            except queue.Empty:
                pass
            except Exception as e:
                self.bus.publish(AppEvent(AppEventType.ERROR, "serial", f"TX error: {e}"))
                with self._lock:
                    self._pending_reopen = True
                continue

            # RX
            try:
                data = self._ser.read(256)
                if data:
                    self._rxbuf.extend(data)
                    while True:
                        fr = SerialProtocol.try_decode(self._rxbuf)
                        if fr is None:
                            break
                        self._handle_frame(fr)
            except Exception as e:
                self.bus.publish(AppEvent(AppEventType.ERROR, "serial", f"RX error: {e}"))
                with self._lock:
                    self._pending_reopen = True

            time.sleep(0.002)

    def _handle_frame(self, fr: SerialFrame):
        if fr.cmd == EVT_WEIGHT:
            try:
                w, stable = unpack_weight_event(fr.payload)
                ws = WeightStatus(ts_ms=int(time.time() * 1000), weight_g=float(w), stable=bool(stable))
                self.weight_updated.emit(ws)
                self.bus.weight_updated.emit(ws)
            except Exception as e:
                self.bus.publish(AppEvent(AppEventType.ERROR, "serial", f"Bad weight frame: {e}"))
        else:
            self.bus.publish(AppEvent(AppEventType.LOG, "serial", f"RX cmd=0x{fr.cmd:02X} len={len(fr.payload)}"))
