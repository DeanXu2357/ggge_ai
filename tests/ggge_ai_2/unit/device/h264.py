from __future__ import annotations

from collections.abc import Sequence

import av
import numpy as np

from ggge_ai_2.device.session import Packet

CONFIG_NAL_TYPES = frozenset({7, 8})


def _nal_units(data: bytes) -> list[bytes]:
    starts = []
    i = data.find(b"\x00\x00\x01")
    while i != -1:
        start = i - 1 if i > 0 and data[i - 1] == 0 else i
        starts.append(start)
        i = data.find(b"\x00\x00\x01", i + 3)
    return [data[a:b] for a, b in zip(starts, [*starts[1:], len(data)], strict=True)]


def _nal_type(unit: bytes) -> int:
    header = unit.index(b"\x00\x00\x01") + 3
    return unit[header] & 0x1F


def encode(
    images: Sequence[np.ndarray],
    first_n: int = 1,
    first_ns: int = 0,
    step_ns: int = 33_000_000,
    colormatrix: str = "undef",
) -> list[Packet]:
    """Encode BGR images as scrcpy sends them: one config packet with the SPS and the PPS,
    then one packet for each image.

    The config packet takes first_n and first_ns; image i takes first_n + 1 + i and
    first_ns + i * step_ns.
    """
    height, width = images[0].shape[:2]
    encoder = av.CodecContext.create("libx264", "w")
    encoder.width, encoder.height = width, height
    encoder.pix_fmt = "yuv420p"
    encoder.options = {
        "preset": "ultrafast",
        "tune": "zerolatency",
        "bf": "0",
        "x264-params": f"colormatrix={colormatrix}",
    }
    payloads: list[bytes] = []
    for image in images:
        frame = av.VideoFrame.from_ndarray(image, format="bgr24").reformat(format="yuv420p")
        payloads.extend(bytes(packet) for packet in encoder.encode(frame))
    payloads.extend(bytes(packet) for packet in encoder.encode(None))
    assert len(payloads) == len(images)
    units = _nal_units(payloads[0])
    config = b"".join(u for u in units if _nal_type(u) in CONFIG_NAL_TYPES)
    payloads[0] = b"".join(u for u in units if _nal_type(u) not in CONFIG_NAL_TYPES)
    packets = [Packet(first_n, first_ns, config=True, keyframe=False, payload=config)]
    for i, payload in enumerate(payloads):
        packets.append(
            Packet(
                first_n + 1 + i,
                first_ns + i * step_ns,
                config=False,
                keyframe=i == 0,
                payload=payload,
            )
        )
    return packets


def gray(shade: int, width: int = 2340, height: int = 1080) -> np.ndarray:
    return np.full((height, width, 3), shade, np.uint8)


def yuv_round_trip(image: np.ndarray) -> np.ndarray:
    """The image after the conversion to YUV 4:2:0 and back, without a codec."""
    frame = av.VideoFrame.from_ndarray(image, format="bgr24").reformat(format="yuv420p")
    return frame.to_ndarray(format="bgr24")
