#!/usr/bin/env python3
"""Remap the approved palette of the three older What's New clips.

Requires Python GI/GStreamer VP9, NumPy and Pillow. Never overwrites inputs.
"""

import argparse
from pathlib import Path

import gi
import numpy as np
from PIL import Image

gi.require_version("Gst", "1.0")
gi.require_version("GstVideo", "1.0")
from gi.repository import Gst, GstVideo

CLIPS = ("minimize", "move-split", "detach-tab")
PALETTE = (
    ((22, 32, 43), (30, 32, 46)),
    ((22, 32, 45), (30, 32, 46)),
    ((22, 27, 35), (52, 52, 52)),
    ((23, 26, 35), (52, 52, 52)),
    ((22, 27, 37), (52, 52, 52)),
    ((20, 28, 37), (38, 38, 38)),
    ((20, 28, 35), (38, 38, 38)),
    ((36, 46, 59), (37, 39, 53)),
    ((36, 46, 57), (37, 39, 53)),
    ((31, 38, 50), (30, 32, 46)),
    ((34, 45, 53), (69, 69, 69)),
    ((36, 44, 53), (69, 69, 69)),
    ((26, 34, 43), (46, 46, 46)),
    ((28, 33, 43), (46, 46, 46)),
    ((36, 41, 51), (58, 58, 58)),
    ((48, 53, 61), (57, 57, 57)),
    ((38, 48, 59), (46, 46, 46)),
    ((46, 54, 63), (52, 52, 52)),
    ((10, 15, 23), (24, 24, 24)),
)


def build_lut():
    lut = np.empty((256, 256, 256, 3), dtype=np.uint8)
    values = np.arange(256, dtype=np.uint8)
    lut[..., 0] = values[:, None, None]
    lut[..., 1] = values[None, :, None]
    lut[..., 2] = values[None, None, :]
    anchors = np.array([old for old, _ in PALETTE], dtype=np.float32)
    targets = np.array([new for _, new in PALETTE], dtype=np.float32)
    # All selected colors are dark; outside this cube no color lies within
    # the 15 RGB-unit tolerance. Preserve bright text and semantic greens.
    bound = 80
    for red in range(bound):
        colors = lut[red, :bound, :bound].reshape(-1, 3).astype(np.float32)
        d2 = ((colors[:, None, :] - anchors[None, :, :]) ** 2).sum(axis=2)
        nearest = d2.argmin(axis=1)
        dist = np.sqrt(d2.min(axis=1))
        weight = np.clip((15 - dist) / 7, 0, 1)
        weight *= (colors[:, 2] >= colors[:, 1]) & (colors[:, 2] > colors[:, 0] + 3)
        # Blend nearby palette keys at compressed antialiased edges, while
        # exact anchor colors stay exact. This avoids high-contrast halos.
        sigma = 1.6 + 0.32 * dist
        mix = np.exp(-(d2 - d2.min(axis=1)[:, None]) / (2 * sigma[:, None] ** 2))
        mix /= mix.sum(axis=1)[:, None]
        delta = mix @ (targets - anchors)
        exact = dist == 0
        delta[exact] = (targets - anchors)[nearest[exact]]
        corrected = np.clip(colors + delta * weight[:, None], 0, 255)
        lut[red, :bound, :bound] = corrected.astype(np.uint8).reshape(bound, bound, 3)
    return lut


def transform(rgb, lut):
    return lut[rgb[..., 0], rgb[..., 1], rgb[..., 2]]


def check_error(bus):
    message = bus.pop_filtered(Gst.MessageType.ERROR)
    if message:
        error, debug = message.parse_error()
        raise RuntimeError(f"{error.message}: {debug}")


def encode(source, destination, lut):
    # The originals contain only video. Preserve original presentation time
    # and frame duration without changing the action, zoom, or crop.
    decode = Gst.parse_launch(
        f'filesrc location="{source}" ! decodebin ! videoconvert ! '
        "video/x-raw,format=RGB ! appsink name=out sync=false max-buffers=3"
    )
    sink = decode.get_by_name("out")
    decode.set_state(Gst.State.PLAYING)
    output = None
    count = 0
    try:
        sample = sink.emit("try-pull-sample", 10 * Gst.SECOND)
        if sample is None:
            check_error(decode.get_bus())
            raise RuntimeError(f"Unable to decode {source}")
        info = GstVideo.VideoInfo.new_from_caps(sample.get_caps())
        w, h = info.width, info.height
        duration_ok, duration = decode.query_duration(Gst.Format.TIME)
        rate = f"{info.fps_n}/{info.fps_d}"
        caps = f"video/x-raw,format=RGB,width={w},height={h},framerate={rate}"
        output = Gst.parse_launch(
            f'appsrc name=in format=time is-live=false block=true caps="{caps}" ! queue ! '
            "videoconvert ! video/x-raw,format=I420 ! "
            "vp9enc end-usage=cq cq-level=5 min-quantizer=0 max-quantizer=12 "
            "target-bitrate=1800000 deadline=1000000 cpu-used=4 row-mt=true threads=4 ! "
            f'webmmux ! filesink location="{destination}"'
        )
        appsrc = output.get_by_name("in")
        output.set_state(Gst.State.PLAYING)
        while sample is not None:
            buffer = sample.get_buffer()
            ok, mapped = buffer.map(Gst.MapFlags.READ)
            if not ok:
                raise RuntimeError("Unable to map decoded frame")
            try:
                rgb = (
                    np.frombuffer(mapped.data, np.uint8)
                    .reshape(h, info.stride[0])[:, : w * 3]
                    .reshape(h, w, 3)
                )
                corrected = transform(rgb, lut)
                # RGB rows in these clips are naturally aligned to four bytes.
                outbuf = Gst.Buffer.new_allocate(None, corrected.nbytes, None)
                outbuf.fill(0, corrected.tobytes())
            finally:
                buffer.unmap(mapped)
            outbuf.pts = buffer.pts
            outbuf.duration = buffer.duration
            nominal = Gst.util_uint64_scale_int(Gst.SECOND, info.fps_d, info.fps_n)
            if outbuf.duration == Gst.CLOCK_TIME_NONE:
                outbuf.duration = nominal
            # Matroska has millisecond PTS granularity. Match the original
            # container duration at the final frame, not the rounded sum.
            if duration_ok and 0 < duration - outbuf.pts < nominal * 1.1:
                outbuf.duration = duration - outbuf.pts
            if appsrc.emit("push-buffer", outbuf) != Gst.FlowReturn.OK:
                raise RuntimeError("Encoder rejected a frame")
            count += 1
            sample = sink.emit("try-pull-sample", 10 * Gst.SECOND)
            if sample is None and not sink.get_property("eos"):
                check_error(decode.get_bus())
                raise RuntimeError("Decoder stopped before EOS")
        check_error(decode.get_bus())
        appsrc.emit("end-of-stream")
        message = output.get_bus().timed_pop_filtered(
            60 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS
        )
        if message is None or message.type != Gst.MessageType.EOS:
            raise RuntimeError(f"Encoding did not finish: {message}")
    finally:
        decode.set_state(Gst.State.NULL)
        if output is not None:
            output.set_state(Gst.State.NULL)
    print(f"{source.name}: {count} frames, {w} × {h}, {rate} fps", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    source, destination = args.source.resolve(), args.destination.resolve()
    if source == destination:
        parser.error("Use a separate output directory")
    destination.mkdir(parents=True, exist_ok=True)
    for name in CLIPS:
        for ext in (".webm", ".png"):
            if not (source / (name + ext)).is_file():
                parser.error(f"Missing footage {name + ext}")
            if (destination / (name + ext)).exists():
                parser.error(f"Output already exists: {name + ext}")
    Gst.init(None)
    lut = build_lut()
    for name in CLIPS:
        encode(source / (name + ".webm"), destination / (name + ".webm"), lut)
        poster = np.asarray(Image.open(source / (name + ".png")).convert("RGB"))
        Image.fromarray(transform(poster, lut)).save(destination / (name + ".png"))


if __name__ == "__main__":
    main()
