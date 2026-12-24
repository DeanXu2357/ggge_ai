from __future__ import annotations

import numpy as np

from ggge_ai_2.device.decode import H264Decoder
from tests.ggge_ai_2.unit.device.h264 import encode, gray, yuv_round_trip

SHADES = (20, 60, 100, 140, 180)


def test_decodes_each_frame_after_the_config_packet():
    config, *pictures = encode([gray(shade) for shade in SHADES])
    decoder = H264Decoder()

    assert decoder.feed(config) is None
    for packet, shade in zip(pictures, SHADES, strict=True):
        frame = decoder.feed(packet)
        assert frame is not None
        expected = float(yuv_round_trip(gray(shade)).mean())
        assert abs(float(frame.to_ndarray(format="bgr24").mean()) - expected) < 1


def test_decoded_frame_keeps_the_bgr_order():
    blue = np.zeros((1080, 2340, 3), np.uint8)
    blue[:, :, 0] = 255
    config, picture = encode([blue])
    decoder = H264Decoder()
    decoder.feed(config)

    frame = decoder.feed(picture)

    assert frame is not None
    image = frame.to_ndarray(format="bgr24")
    assert image[:, :, 0].mean() > 200
    assert image[:, :, 1].mean() < 60
    assert image[:, :, 2].mean() < 60


def test_reset_drops_packets_until_the_next_config_packet():
    first_config, first_picture, second_picture = encode([gray(40), gray(80)])
    new_config, new_picture = encode([gray(200)], first_n=10)
    decoder = H264Decoder()
    decoder.feed(first_config)
    decoder.feed(first_picture)

    decoder.reset()

    assert decoder.feed(second_picture) is None
    assert decoder.feed(new_config) is None
    frame = decoder.feed(new_picture)
    assert frame is not None
    expected = float(yuv_round_trip(gray(200)).mean())
    assert abs(float(frame.to_ndarray(format="bgr24").mean()) - expected) < 1
