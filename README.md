# Pill Counter App (Patch v3)

This patch provides:
- PyQt6 GUI with MVP-style Presenter (MainPresenter)
- CPU inference for `.pth` models loaded via `Networks.model_dict`
- Stable overlay (no flicker): overlay is rendered on each camera frame with latest inference
- Virtual on-screen keyboard with expand/shrink and live input preview
- LAN report sharing with QR code (`http://<LAN_IP>:<PORT>/`) and per-transaction QR to `report.pdf`
- Start screen (touch to enter main menu)
- Larger fonts for 1024x600 (global QSS)

## Run
```bash
pip install -r requirements.txt
python app.py
```

## Configuration
`config.json` is auto-created on first run. Use Settings page to set:
- Camera index (UVC OV7670 should be 320x240)
- Model path `.pth` and Model arch (key in `Networks.model_dict`)
- Serial port to NUCLEO VCP
- QR share on/off and port

## Notes
- Place your `Networks/` package (with `model_dict`) in the same folder as `app.py` (or in PYTHONPATH).
- Reports are stored under `storage/reports/YYYYMMDD/txn_xxxxxx/`.
