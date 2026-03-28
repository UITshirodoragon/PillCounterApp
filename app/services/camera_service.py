from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Optional, Tuple

import cv2
import numpy as np

from app.core.constants import INFER_H, INFER_W

log = logging.getLogger("camera")


@dataclass
class CameraConfig:
    device_index: int = 0
    width: int = INFER_W
    height: int = INFER_H
    fps: int = 30


class CameraService:
    def __init__(self, cfg: CameraConfig):
        self.cfg = cfg
        self.cap: Optional[cv2.VideoCapture] = None
        self.connected: bool = False
        self._last_open_try = 0.0

    def open(self) -> bool:
        now = time.time()
        if now - self._last_open_try < 1.0:
            return False
        self._last_open_try = now

        self.close()
        cap = cv2.VideoCapture(self.cfg.device_index)
        if not cap.isOpened():
            log.warning("Cannot open camera index %s", self.cfg.device_index)
            self.connected = False
            self.cap = None
            return False

        # Best-effort set
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(self.cfg.width))
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(self.cfg.height))
        cap.set(cv2.CAP_PROP_FPS, int(self.cfg.fps))

        self.cap = cap
        self.connected = True
        log.info("Camera opened: /dev/video%s", self.cfg.device_index)
        return True

    def close(self) -> None:
        try:
            if self.cap is not None:
                self.cap.release()
        except Exception:
            pass
        self.cap = None
        self.connected = False

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self.cap is None or not self.connected:
            return False, None

        ok, frame = self.cap.read()
        if not ok or frame is None:
            self.connected = False
            return False, None

        # Ensure BGR uint8, 320x240
        if frame.shape[0] != INFER_H or frame.shape[1] != INFER_W:
            frame = cv2.resize(frame, (INFER_W, INFER_H), interpolation=cv2.INTER_LINEAR)
        return True, frame
