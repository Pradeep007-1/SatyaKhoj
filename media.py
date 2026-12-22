"""Image and video derivatives. The database always receives the original bytes."""

import io
import json
import os
import re
import subprocess
import sys
import threading
from datetime import timedelta
from pathlib import Path

from PIL import ExifTags, Image, ImageOps

from messages import EvidenceError

IMAGES = {
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
    "bmp": "BMP",
    "tif": "TIFF",
    "tiff": "TIFF",
}
VIDEOS = {"mp4", "mov", "avi", "webm", "mkv"}


def suffix(name):
    if not name or len(name) > 240 or re.search(r"[/\\:\x00-\x1f]", name) or "." not in name:
        raise EvidenceError("Use a plain filename with its extension.")
    return name.rsplit(".", 1)[1].lower()


def inspect_image(data, name=None):
    try:
        with Image.open(io.BytesIO(data), formats=list(set(IMAGES.values()))) as image:
            if name and IMAGES.get(suffix(name)) != image.format:
                raise EvidenceError("Image content does not match its filename.")
            w, h = image.size
            if w * h > 18000000 or max(w, h) > 12000:
                raise EvidenceError("Image exceeds 18 MP or 12,000 pixels on one side.")
            image.load()
            meta = {"Format": image.format, "Dimensions": f"{w} × {h}", "Image": "First image only"}
            lat = lon = None
            try:
                exif = image.getexif()
                tags = exif.get_ifd(34665)
                for key in (
                    271,
                    272,
                    274,
                    305,
                    306,
                    315,
                    33434,
                    33437,
                    34855,
                    36867,
                    36868,
                    36881,
                    37386,
                    42036,
                ):
                    value = tags.get(key, exif.get(key))
                    if value is not None:
                        meta[ExifTags.TAGS.get(key, str(key))] = str(value)[:256]
                gps = exif.get_ifd(34853)
                if gps:

                    def degrees(key, positive, negative):
                        d, m, s = map(float, gps[key])
                        ref = gps[key - 1]
                        if isinstance(ref, bytes):
                            ref = ref.decode("ascii")
                        if ref not in (positive, negative) or not (
                            0 <= m < 60 and 0 <= s < 60 and d >= 0
                        ):
                            raise ValueError()
                        return (d + m / 60 + s / 3600) * (-1 if ref == negative else 1)

                    x, y = degrees(2, "N", "S"), degrees(4, "E", "W")
                    if abs(x) <= 90 and abs(y) <= 180:
                        lat, lon = x, y
                        meta["EXIF coordinates"] = [lat, lon]
                    else:
                        raise ValueError()
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                ArithmeticError,
                IndexError,
                SyntaxError,
            ):
                meta["Warning"] = "Incomplete or unreadable EXIF fields"
            try:
                page = ImageOps.exif_transpose(image)
            except (OSError, ValueError, KeyError, TypeError, SyntaxError, AttributeError):
                page = image.copy()
            page.thumbnail((2200, 2200))
            return page, meta, lat, lon
    except EvidenceError:
        raise
    except Exception as err:
        raise EvidenceError("Unreadable or damaged image. Check its format and dimensions.") from err


def photo_record(name, data, zone):
    from ingest import parse_time
    from investigate import read_text

    page, meta, lat, lon = inspect_image(data, name)
    original = meta.get("DateTimeOriginal", "")
    stamp = None
    if original:
        try:
            t = parse_time(original.replace(":", "-", 2) + meta.get("OffsetTimeOriginal", ""), zone)
            if 2 <= t.year <= 9998:
                stamp = t.isoformat(timespec="seconds")
        except (ValueError, OverflowError, OSError, Warning):
            meta["Capture time warning"] = "Invalid EXIF date or offset"
    text = read_text(page)
    meta["Method"] = "EXIF and OCR · unverified"
    return {
        "time": stamp,
        "original": original or "No capture time",
        "location": "",
        "type": "Photo",
        "detail": "Photo captured" if stamp else "Image",
        "source": meta.get("Model", name),
        "lat": lat,
        "lon": lon,
        "ref": "Image 1 · EXIF 36867" if original else "Image 1",
        "raw": text,
        "content": text,
        "metadata": meta,
    }


video_slot = threading.Lock()


def video_records(ext, data, interval, start, zone):
    from tempfile import TemporaryDirectory

    from ingest import parse_time

    if not re.fullmatch(r"[1-9]\d{0,2}", str(interval)) or int(interval) > 120:
        raise EvidenceError("Use a whole frame interval from 1 to 120 seconds.")
    if not video_slot.acquire(blocking=False):
        raise EvidenceError("Another video is processing. Try again shortly.")
    try:
        with TemporaryDirectory() as folder:
            path = Path(folder) / "clip"
            path.write_bytes(data)
            try:
                run = subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).with_name("video_worker.py")),
                        str(path),
                        ext,
                        str(interval),
                    ],
                    env={
                        key: value
                        for key, value in os.environ.items()
                        if key.upper()
                        in {
                            "PATH",
                            "PYTHONPATH",
                            "SYSTEMROOT",
                            "TEMP",
                            "TMP",
                            "TMPDIR",
                            "WINDIR",
                            "LANG",
                            "LC_ALL",
                            "LD_LIBRARY_PATH",
                        }
                    },
                    check=False,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    timeout=60,
                )
            except subprocess.TimeoutExpired as err:
                raise EvidenceError("Video processing exceeded 60 seconds. Try a shorter clip.") from err
        if run.returncode or not run.stdout:
            raise EvidenceError(
                "Video processing failed. Check codec support and installed dependencies."
            )
        result = json.loads(run.stdout)
        if "error" in result:
            raise EvidenceError(result["error"])
    finally:
        video_slot.release()
    meta = result["metadata"]
    start = start.strip()
    raw = start or meta["Creation tag"]
    anchor = None
    if raw:
        try:
            anchor = parse_time(raw, zone)
            if not 2 <= anchor.year <= 9998:
                raise ValueError()
        except Exception as err:
            if start:
                raise EvidenceError("Check the supplied video start time.") from err
            anchor = None
    meta["Time basis"] = (
        ("Reviewer start" if start else "Unverified container creation time")
        if anchor
        else "Relative only"
    )
    events = []
    for frame in result["frames"]:
        seconds = frame["seconds"]
        stamp = (
            (anchor + timedelta(seconds=seconds)).isoformat(timespec="milliseconds") if anchor else None
        )
        ref = f"Frame {frame['index']} · +{seconds:.3f} s"
        attrs = {
            **meta,
            "Presentation timestamp": frame["pts"],
            "Time base": frame["base"],
            "Offset (s)": seconds,
        }
        events.append(
            {
                "time": stamp,
                "original": raw or "No absolute start",
                "ref": ref,
                "location": "",
                "lat": None,
                "lon": None,
                "type": "Video frame",
                "source": ext.upper(),
                "detail": ref + " · " + (frame["text"][:150] or "No OCR text"),
                "content": frame["text"],
                "raw": frame["text"],
                "metadata": attrs,
            }
        )
    return events
