from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Optional


@dataclass
class CameraSettings:
    device_index: int = 0
    width: int = 320
    height: int = 240
    fps: int = 30


@dataclass
class ModelSettings:
    model_path: str = ""
    model_arch: str = ""  # key for Networks.model_dict
    threshold: float = 0.25
    nms_ksize: int = 5
    min_peak: float = 0.25
    max_peaks: int = 500
    realtime_fps: int = 8
    smoothing_alpha: float = 0.0  # 0 disables, 0.2..0.6 recommended


@dataclass
class SerialSettings:
    port: str = "/dev/ttyACM0"
    baud: int = 115200
    stream_weight: bool = True
    stable_window: int = 8


@dataclass
class ShareSettings:
    enable_qr_share: bool = True
    port: int = 5000
    bind_all: bool = True  # if enable_qr_share => bind 0.0.0.0


@dataclass
class StorageSettings:
    root_dir: str = "storage"
    reports_dir: str = "storage/reports"
    logs_dir: str = "storage/logs"


@dataclass
class AppConfig:
    camera: CameraSettings = field(default_factory=CameraSettings)
    model: ModelSettings = field(default_factory=ModelSettings)
    serial: SerialSettings = field(default_factory=SerialSettings)
    share: ShareSettings = field(default_factory=ShareSettings)
    storage: StorageSettings = field(default_factory=StorageSettings)

    @staticmethod
    def default() -> "AppConfig":
        return AppConfig()

    @staticmethod
    def load(path: str) -> "AppConfig":
        if not os.path.exists(path):
            cfg = AppConfig.default()
            cfg.save(path)
            return cfg

        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f) or {}

        def _load_dc(dc_cls, d):
            kwargs = {}
            for k in dc_cls.__dataclass_fields__.keys():
                if k in d:
                    kwargs[k] = d[k]
            return dc_cls(**kwargs)

        cfg = AppConfig(
            camera=_load_dc(CameraSettings, data.get("camera", {})),
            model=_load_dc(ModelSettings, data.get("model", {})),
            serial=_load_dc(SerialSettings, data.get("serial", {})),
            share=_load_dc(ShareSettings, data.get("share", {})),
            storage=_load_dc(StorageSettings, data.get("storage", {})),
        )

        # normalize paths
        Path(cfg.storage.root_dir).mkdir(parents=True, exist_ok=True)
        Path(cfg.storage.reports_dir).mkdir(parents=True, exist_ok=True)
        Path(cfg.storage.logs_dir).mkdir(parents=True, exist_ok=True)
        return cfg

    def save(self, path: str) -> None:
        Path(os.path.dirname(path) or ".").mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2, ensure_ascii=False)
