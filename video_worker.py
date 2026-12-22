"""Short-lived FFmpeg decoder. Only accepts a private, size-limited processing copy."""

import json
import math
import sys

import av

from investigate import read_text


def decode(path, ext, step):
    with open(path, "rb") as file:
        head = file.read(4096)
        file.seek(0)
        if ext in ("mov", "mp4"):
            valid = head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free")
            if head[4:8] == b"ftyp":
                valid = valid and (head[8:12] == b"qt  ") == (ext == "mov")
            fmt = "mov"
        elif ext == "avi":
            valid = head.startswith(b"RIFF") and head[8:12] == b"AVI "
            fmt = "avi"
        else:
            doc = b"webm" if ext == "webm" else b"matroska"
            valid = (
                head.startswith(b"\x1a\x45\xdf\xa3")
                and b"\x42\x82" + bytes([128 + len(doc)]) + doc in head
            )
            fmt = "matroska"
        if not valid:
            raise ValueError("Video container does not match the selected extension.")
        options = {
            "protocol_whitelist": "pipe",
            "max_streams": "16",
            "probesize": "1048576",
            "analyzeduration": "3000000",
            "enable_drefs": "0",
            "use_absolute_path": "0",
        }
        with av.open(file, format=fmt, options=options) as video:
            stream = next((s for s in video.streams.video if not (int(s.disposition) & 1024)), None)
            if not stream:
                raise ValueError("No playable video track.")
            codec = stream.codec_context
            if codec.name not in (
                "h264",
                "hevc",
                "vp8",
                "vp9",
                "mpeg4",
                "mjpeg",
                "mpeg2video",
                "av1",
                "libdav1d",
                "prores",
            ):
                raise ValueError("Unsupported video codec. Use H.264, MPEG-4, VP8 or VP9.")
            if not (
                0 < codec.width * codec.height <= 2073600 and max(codec.width, codec.height) <= 2048
            ):
                raise ValueError("Video must be 1080p or smaller.")
            codec.thread_count = 1
            codec.options = {"max_pixels": "2073600", "err_detect": "explode"}
            duration = (
                float(stream.duration * stream.time_base)
                if stream.duration
                else (video.duration / av.time_base if video.duration else None)
            )
            rate = stream.average_rate or stream.guessed_rate
            fps = float(rate) if rate else None
            if (duration and duration > 120.1) or (fps and fps > 120):
                raise ValueError("Clips are limited to 120 seconds and 120 fps.")
            created = video.metadata.get("creation_time") or stream.metadata.get("creation_time", "")
            metadata = {
                "Container": ext.upper(),
                "Video track": stream.index,
                "Codec": codec.name,
                "Dimensions": f"{codec.width} × {codec.height}",
                "Frame rate (fps)": fps,
                "Duration (s)": duration,
                "Creation tag": created[:100],
                "Interval (s)": step,
                "Method": "FFmpeg presentation times and frame OCR · first video track",
            }
            frames = []
            base = None
            previous = -1
            target = 0
            for i, frame in enumerate(video.decode(stream)):
                if i >= 3600 or frame.width * frame.height > 2073600:
                    raise ValueError("Clip exceeds 3,600 frames or 1080p.")
                if frame.is_corrupt:
                    raise ValueError("Corrupt video frame.")
                if frame.pts is None or frame.time_base is None:
                    raise ValueError("Missing frame presentation timestamp.")
                pts = float(frame.pts * frame.time_base)
                if base is None:
                    base = pts
                elapsed = round(pts - base, 6)
                if not math.isfinite(elapsed) or elapsed < previous or elapsed > 120:
                    raise ValueError("Invalid presentation times or clip over 120 seconds.")
                previous = elapsed
                if elapsed < target:
                    continue
                if len(frames) >= 12:
                    raise ValueError(
                        "More than 12 samples. Increase the interval or use a shorter clip."
                    )
                text = read_text(frame.to_image())
                frames.append(
                    {
                        "index": i,
                        "seconds": elapsed,
                        "pts": frame.pts,
                        "base": str(frame.time_base),
                        "text": text,
                    }
                )
                target = (int(elapsed // step) + 1) * step
            if not frames:
                raise ValueError("No decodable frames.")
            if duration is None:
                metadata["Estimated duration (s)"] = previous + (1 / fps if fps else 0)
            if not fps and previous > 0:
                metadata["Estimated fps"] = i / previous
            return {"metadata": metadata, "frames": frames}


if __name__ == "__main__":
    try:
        result = decode(sys.argv[1], sys.argv[2], int(sys.argv[3]))
    except av.error.FFmpegError:
        result = {"error": "Corrupted video or unsupported codec."}
    except ValueError as exc:
        result = {"error": str(exc)[:180]}
    except (RuntimeError, OSError, ImportError, OverflowError, ArithmeticError, TypeError):
        result = {"error": "Unable to decode the video or read frame text."}
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
