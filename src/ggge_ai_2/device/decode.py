from __future__ import annotations

import av

from ggge_ai_2.device.session import Packet


def _codec() -> av.VideoCodecContext:
    context = av.CodecContext.create("h264", "r")
    assert isinstance(context, av.VideoCodecContext)
    return context


class H264Decoder:
    """Decode the packets of one phone session in order.

    A phone session starts with a config packet. The decoder drops each packet before
    it, because a picture packet cannot be decoded without the SPS and the PPS.
    """

    def __init__(self) -> None:
        self._codec = _codec()
        self._config: bytes | None = None
        self._configured = False

    def feed(self, packet: Packet) -> av.VideoFrame | None:
        if packet.config:
            self._config = packet.payload
            self._configured = True
            return None
        if not self._configured:
            return None
        data = packet.payload
        if self._config is not None:
            # The scrcpy client puts the config packet in front of the next packet; the
            # decoder then reads the SPS and the PPS with the keyframe.
            data = self._config + data
            self._config = None
        frames = self._codec.decode(av.Packet(data))
        return frames[-1] if frames else None

    def reset(self) -> None:
        self._codec = _codec()
        self._config = None
        self._configured = False
