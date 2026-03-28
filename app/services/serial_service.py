from __future__ import annotations

import logging
import struct
import time
from dataclasses import dataclass
from typing import Optional, Tuple, List

log = logging.getLogger("serial")

SOF = 0xA5

# Commands (MVP)
CMD_PING = 0x01
CMD_GET_STATUS = 0x02
CMD_GET_WEIGHT = 0x10
CMD_TARE = 0x11
CMD_CALIBRATE = 0x12
CMD_RESET_SCALE = 0x13
CMD_SET_STREAM = 0x14

# Responses/events
RSP_ACK = 0x80
RSP_ERR = 0x81
EVT_WEIGHT = 0x90


def crc16_ccitt(data: bytes, poly: int = 0x1021, init: int = 0xFFFF) -> int:
    crc = init
    for b in data:
        crc ^= (b << 8) & 0xFFFF
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ poly) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc & 0xFFFF


@dataclass
class SerialFrame:
    cmd: int
    payload: bytes


class SerialProtocol:
    """Frame: [SOF][LEN][CMD][PAYLOAD...][CRC16_LE]
    LEN counts CMD+PAYLOAD bytes (1..255).
    CRC16 over [LEN][CMD][PAYLOAD...]
    """

    @staticmethod
    def encode(cmd: int, payload: bytes = b"") -> bytes:
        if len(payload) > 254:
            raise ValueError("payload too large")
        ln = 1 + len(payload)
        body = bytes([ln, cmd]) + payload
        crc = crc16_ccitt(body)
        return bytes([SOF]) + body + struct.pack("<H", crc)

    @staticmethod
    def try_decode(buf: bytearray) -> Optional[SerialFrame]:
        # Need at least SOF+LEN+CMD+CRC
        while buf and buf[0] != SOF:
            buf.pop(0)
        if len(buf) < 1 + 1 + 1 + 2:
            return None

        ln = buf[1]
        total = 1 + 1 + ln + 2  # sof + len + (cmd+payload) + crc
        if len(buf) < total:
            return None

        body = bytes(buf[1: 1 + 1 + ln])  # len + cmd+payload
        crc_rx = struct.unpack("<H", bytes(buf[1 + 1 + ln: total]))[0]
        crc_ok = (crc16_ccitt(body) == crc_rx)
        frame_bytes = bytes(buf[:total])
        del buf[:total]

        if not crc_ok:
            log.warning("CRC mismatch for frame: %s", frame_bytes.hex(" "))
            return None

        cmd = body[1]
        payload = body[2:]
        return SerialFrame(cmd=cmd, payload=payload)


def pack_float32_le(v: float) -> bytes:
    return struct.pack("<f", float(v))


def unpack_float32_le(b: bytes) -> float:
    return float(struct.unpack("<f", b)[0])


def unpack_weight_event(payload: bytes) -> Tuple[float, bool]:
    """Payload: float32 weight_g + uint8 stable"""
    if len(payload) < 5:
        raise ValueError("bad weight payload")
    w = unpack_float32_le(payload[:4])
    stable = bool(payload[4] & 0x01)
    return w, stable
