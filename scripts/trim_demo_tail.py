#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Trim a silent VP9 WebM demonstration without re-encoding its video."""

from __future__ import annotations

import argparse
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst


def trim(source: Path, destination: Path, seconds: float) -> None:
    if destination.exists() or source.resolve() == destination.resolve():
        raise ValueError("Use a new output file; never overwrite the source")
    Gst.init(None)
    decoder = Gst.parse_launch(
        "filesrc name=source ! matroskademux ! appsink name=out sync=false"
    )
    decoder.get_by_name("source").set_property("location", str(source))
    sink = decoder.get_by_name("out")
    decoder.set_state(Gst.State.PLAYING)
    writer = None
    try:
        sample = sink.emit("try-pull-sample", 10 * Gst.SECOND)
        if (
            sample is None
            or sample.get_caps().get_structure(0).get_name() != "video/x-vp9"
        ):
            raise ValueError("Expected a silent VP9 WebM video")
        writer = Gst.parse_launch(
            "appsrc name=in format=time is-live=false ! webmmux ! filesink name=destination"
        )
        writer.get_by_name("destination").set_property("location", str(destination))
        appsrc = writer.get_by_name("in")
        appsrc.set_property("caps", sample.get_caps())
        writer.set_state(Gst.State.PLAYING)
        count = 0
        cutoff = int(seconds * Gst.SECOND)
        while sample is not None:
            buffer = sample.get_buffer()
            if buffer.pts >= cutoff:
                break
            if appsrc.emit("push-buffer", buffer.copy()) != Gst.FlowReturn.OK:
                raise RuntimeError("Muxer rejected a video packet")
            count += 1
            sample = sink.emit("try-pull-sample", 10 * Gst.SECOND)
        appsrc.emit("end-of-stream")
        result = writer.get_bus().timed_pop_filtered(
            20 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS
        )
        if result is None or result.type != Gst.MessageType.EOS or count == 0:
            raise RuntimeError("WebM output did not complete")
        print(f"Copied {count} encoded video packets without re-encoding")
    finally:
        decoder.set_state(Gst.State.NULL)
        if writer is not None:
            writer.set_state(Gst.State.NULL)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--end",
        type=float,
        required=True,
        help="Keep frames before this timestamp in seconds",
    )
    args = parser.parse_args()
    if args.end <= 0:
        parser.error("--end must be positive")
    trim(args.source, args.destination, args.end)


if __name__ == "__main__":
    main()
