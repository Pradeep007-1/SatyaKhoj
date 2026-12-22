"""Generate tiny media containing known text, not mocked parser results."""

import io

from PIL import Image, ImageDraw, ImageFont


def image():
    page = Image.new("RGB", (640, 160), "white")
    draw = ImageDraw.Draw(page)
    draw.text((28, 40), "DELHI 1234", fill="black", font=ImageFont.load_default(size=60))
    return page


def clip(ext, codec=None, dated=True):
    import av

    output = io.BytesIO()
    fmt = {"mkv": "matroska"}.get(ext, ext)
    codec = (
        codec or {"mp4": "mpeg4", "mov": "mpeg4", "avi": "mpeg4", "webm": "libvpx", "mkv": "libvpx"}[ext]
    )
    with av.open(output, "w", format=fmt) as movie:
        if dated:
            movie.metadata["creation_time"] = "2026-12-18T14:30:00Z"
        stream = movie.add_stream(codec, rate=2)
        page = image()
        stream.width, stream.height = page.size
        stream.pix_fmt = "yuv420p"
        for i in range(5):
            frame = av.VideoFrame.from_image(page)
            frame.pts = i
            for packet in stream.encode(frame):
                movie.mux(packet)
        for packet in stream.encode():
            movie.mux(packet)
    return output.getvalue()


def outlook_mail():
    """Construct a small Unicode CFB document with MAPI streams and an attachment.

    Use regular 4096-byte streams so the fixture does not require a MiniFAT writer.
    """
    import struct

    end, free = 0xFFFFFFFE, 0xFFFFFFFF
    header = bytearray(512)
    header[:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    struct.pack_into("<5H", header, 24, 62, 3, 65534, 9, 6)
    struct.pack_into("<9I", header, 40, 0, 1, 1, 0, 4096, end, 0, end, 0)
    struct.pack_into("<109I", header, 76, 0, *[free] * 108)
    entries = bytearray(1536)
    fat = [0xFFFFFFFD, 2, 3, end]
    buf = bytearray()

    def entry(i, name, data=None, left=free, right=free, child=free):
        offset = i * 128
        raw = (name + "\0").encode("utf-16-le")
        entries[offset : offset + len(raw)] = raw
        kind = 5 if i == 0 else (1 if data is None else 2)
        struct.pack_into("<HBBIII", entries, offset + 64, len(raw), kind, 1, left, right, child)
        struct.pack_into(
            "<IQ",
            entries,
            offset + 116,
            len(fat) if data is not None else end,
            4096 if data is not None else 0,
        )
        if data is not None:
            buf.extend(data.ljust(4096, b"\0"))
            fat.extend([*range(len(fat) + 1, len(fat) + 8), end])

    entry(0, "Root Entry", child=4)
    # Directory siblings sorted by name length, then case-insensitive name.
    ticks = struct.pack("<IIQ", 0x00390040, 0, 134105418000000000)
    entry(1, "__properties_version1.0", bytes(32) + ticks)

    def prop(i, key, text, **links):
        entry(i, "__substg1.0_" + key + "001F", text.encode("utf-16-le"), **links)

    prop(2, "0037", "Studio update", left=3, right=5)
    prop(3, "001A", "IPM.Note")
    prop(4, "0E04", "Investigator", left=2, right=6)
    prop(5, "0C1F", "test@example.invalid")
    prop(6, "1000", "Package received in Delhi", left=1, right=7)
    entry(7, "__attach_version1.0_#00000000", child=8)
    prop(8, "3707", "note.txt", left=9)
    entry(9, "__substg1.0_37010102", b"File content")
    return (
        bytes(header)
        + struct.pack("<128I", *fat, *[free] * (128 - len(fat)))
        + bytes(entries)
        + bytes(buf)
    )
