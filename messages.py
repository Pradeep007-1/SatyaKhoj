"""Bounded message readers. Never unpack an attachment to the filesystem."""

import io
import re
import struct
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException


class EvidenceError(ValueError):
    """An actionable, safe import error."""


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data.strip())


def visible(html):
    parser = VisibleText()
    parser.feed(html)
    return " ".join(parser.parts)


def email_row(headers, body, attachments, method, **extra):
    subject = headers.get("subject", "")
    info = {"Method": method, "Headers": headers, "Attachments (metadata only)": attachments, **extra}
    return {
        "timestamp": headers.get("date", ""),
        "source": headers.get("from", ""),
        "detail": subject or "Email",
        "type": "Email",
        "content": body[:32000],
        "metadata": info,
        "truncated": len(body) > 32000,
    }


def mime(data):
    if len(data) > 12 * 1024**2 or data.count(b"\n--") > 500 or data.count(b"\n") > 100000:
        raise EvidenceError("Too many MIME parts.")
    head = re.split(rb"\r?\n\r?\n", data, maxsplit=1)[0]
    if len(head) > 131072 or b"\0" in head or head.count(b"\n") > 1000:
        raise EvidenceError("Invalid or oversized mail headers.")
    msg = BytesParser(policy=policy.default).parsebytes(data)
    fields = (
        "From",
        "To",
        "Cc",
        "Bcc",
        "Reply-To",
        "Sender",
        "Date",
        "Subject",
        "Message-ID",
        "In-Reply-To",
        "Return-Path",
        "Received",
        "Content-Type",
    )
    headers = {k.lower(): "\n".join(map(str, msg.get_all(k))) for k in fields if k in msg}
    if not any(k in headers for k in ("from", "to", "date", "message-id", "subject")):
        raise EvidenceError("No recognizable email headers.")
    attachments, parts = [], []
    stack = [msg]
    while stack:
        part = stack.pop()
        name = part.get_filename()
        if name or part.is_attachment() or part.get_content_maintype() not in ("text", "multipart"):
            entry = {
                "name": name or "(unnamed)",
                "type": part.get_content_type(),
                "disposition": part.get_content_disposition(),
                "id": str(part.get("Content-ID", "")),
            }
            if not part.is_multipart():
                entry["bytes"] = len(part.get_payload(decode=True) or b"")
            attachments.append(entry)
        elif part.is_multipart():
            stack.extend(reversed(list(part.iter_parts())))
        elif part.get_content_type() in ("text/plain", "text/html"):
            parts.append(part)
    body = ""
    for part in sorted(parts, key=lambda p: p.get_content_type() != "text/plain"):
        payload = part.get_payload(decode=True) or b""
        charset = part.get_content_charset() or "utf-8"
        try:
            body = payload.decode(charset)
        except (LookupError, UnicodeError, ValueError):
            body = payload.decode("utf-8", "replace")
        if part.get_content_type() == "text/html":
            body = visible(body[:128000])
        if body.strip():
            break
    return email_row(
        headers, body, attachments, "MIME", Warnings=[type(x).__name__ for x in msg.defects]
    )


def outlook(data):
    """Read ordinary Outlook MAPI streams without executing embedded objects."""
    import olefile

    if not data.startswith(olefile.MAGIC):
        raise EvidenceError("Expected an Outlook compound MSG file.")
    with olefile.OleFileIO(io.BytesIO(data), raise_defects=olefile.DEFECT_INCORRECT) as ole:
        names = ole.listdir(streams=True, storages=False)
        if len(names) > 2000 or not ole.exists("__properties_version1.0"):
            raise EvidenceError("Invalid or oversized Outlook properties.")
        budget = 2 * 1024**2

        def read(path):
            nonlocal budget
            if not ole.exists(path):
                return b""
            budget -= ole.get_size(path)
            if budget < 0:
                raise EvidenceError("MSG text exceeds 2 MB.")
            return ole.openstream(path).read()

        def prop(code, prefix=""):
            return prefix + "__substg1.0_" + code

        def text(code, prefix=""):
            key = prop(code, prefix)
            raw = read(key + "001F")
            if raw:
                return raw.decode("utf-16-le", "replace").rstrip("\0")
            return read(key + "001E").decode(encoding, "replace").rstrip("\0")

        properties = read("__properties_version1.0")
        values = {
            struct.unpack_from("<I", properties, i)[0]: properties[i + 8 : i + 16]
            for i in range(32, len(properties) - 15, 16)
        }
        encoding = "cp1252"
        if 0x3FFD0003 in values:
            cp = int.from_bytes(values[0x3FFD0003][:4], "little")
            try:
                b"".decode("cp" + str(cp))
                encoding = "cp" + str(cp)
            except LookupError:
                pass
        cls = text("001A")
        if cls and not cls.upper().startswith(("IPM.NOTE", "REPORT.", "IPM.SCHEDULE")):
            raise EvidenceError("This MSG is not a mail message.")
        headers = {}
        transport = text("007D")
        if transport:
            message = BytesParser(policy=policy.default).parsebytes(
                transport[:64000].encode(), headersonly=True
            )
            for k in (
                "Date",
                "From",
                "To",
                "Cc",
                "Bcc",
                "Subject",
                "Message-ID",
                "Reply-To",
                "Received",
            ):
                if k in message:
                    headers[k.lower()] = "\n".join(map(str, message.get_all(k)))
        for k, codes in {
            "from": ["5D01", "0C1F", "0C1A", "0065"],
            "to": ["0E04"],
            "cc": ["0E03"],
            "bcc": ["0E02"],
            "subject": ["0037"],
            "message-id": ["1035"],
        }.items():
            for code in codes:
                value = text(code)
                if value:
                    headers.setdefault(k, value)
                    break
        for tag, label in ((0x00390040, "Submit time"), (0x0E060040, "Delivery time")):
            if tag in values:
                ticks = int.from_bytes(values[tag], "little")
                if 0 < ticks < 2650467744000000000:
                    dt = datetime(1601, 1, 1, tzinfo=UTC) + timedelta(microseconds=ticks // 10)
                    headers[label] = dt.isoformat()
                    headers.setdefault("date", dt.isoformat())
        attachments, recipients = [], []
        for folder in sorted({p[0] for p in names if len(p) > 1}):
            prefix = folder + "/"
            if folder.startswith("__attach_version1.0_"):
                binary = prop("37010102", prefix)
                attachments.append(
                    {
                        "name": text("3707", prefix) or text("3704", prefix) or "(unnamed)",
                        "type": text("370E", prefix),
                        "id": text("3712", prefix),
                        "bytes": ole.get_size(binary) if ole.exists(binary) else None,
                    }
                )
            if folder.startswith("__recip_version1.0_"):
                recipients.append(
                    {
                        "name": text("3001", prefix),
                        "address": text("39FE", prefix) or text("3003", prefix),
                    }
                )
        body = text("1000")
        if not body:
            html = text("1013") or read(prop("10130102")).decode("utf8", "replace")
            body = visible(html[:128000]) if html else ""
        if not headers and not body and not recipients:
            raise EvidenceError("No readable Outlook mail properties.")
        return email_row(
            headers,
            body,
            attachments,
            "Outlook MAPI",
            Recipients=recipients,
            Body="Plain or HTML" if body else "Unavailable (RTF and encrypted bodies unsupported)",
        )


def mail_rows(ext, data):
    if ext == "msg":
        yield outlook(data), "MSG 1"
    elif ext == "eml":
        yield mime(data), "EML message 1"
    else:
        starts = []
        for m in re.finditer(rb"(?m)^From [^\r\n]+(?:\r?\n|$)", data):
            if len(starts) >= 200:
                raise EvidenceError("Split mailboxes into at most 200 messages.")
            starts.append(m)
        if not starts or starts[0].start():
            raise EvidenceError("Expected an MBOX with 1–200 envelope separators.")
        for i, start in enumerate(starts):
            end = starts[i + 1].start() if i + 1 < len(starts) else len(data)
            try:
                row = mime(data[start.end() : end])
            except (ValueError, TypeError, IndexError, LookupError, RecursionError):
                row = None
            yield row, f"MBOX message {i + 1} · byte {start.start()}"


def android(data):
    try:
        stream = ElementTree.iterparse(io.BytesIO(data), events=("start", "end"), forbid_dtd=True)
        depth = nodes = 0
        positions = {}
        for action, element in stream:
            if action == "start":
                depth += 1
                nodes += 1
                if nodes > 20000 or depth > 16:
                    raise EvidenceError("SMS backup exceeds the XML limits.")
                if depth == 1 and element.tag != "smses":
                    raise EvidenceError("Expected an Android SMS backup with an <smses> root.")
                continue
            if depth == 2:
                positions[element.tag] = positions.get(element.tag, 0) + 1
                ref = f"/smses/{element.tag}[{positions[element.tag]}]"
                a = element.attrib
                if element.tag == "sms" and {"address", "body", "type"} <= a.keys():
                    yield dict(a), ref
                else:
                    yield None, ref
            element.clear()
            depth -= 1
    except (ElementTree.ParseError, DefusedXmlException, LookupError) as err:
        raise EvidenceError("Malformed SMS XML. DTDs and entities are disabled.") from err


def chat(row, method):
    """Require both body and participant information; never infer a call from SMS direction."""

    def field(*keys):
        return next(
            (
                str(row[k]).strip()
                for k in keys
                if isinstance(row.get(k), (str, int)) and str(row[k]).strip() not in ("", "null")
            ),
            "",
        )

    body = field("body", "message", "messagetext", "text", "content", "msg", "smsbody")
    sender = field("sender", "from", "author", "sendername")
    receiver = field("receiver", "to", "recipient")
    peer = field("address", "number", "phone", "phonenumber")
    kind = field("type", "category", "eventtype", "calltype").casefold()
    if not body or not (sender or receiver or peer):
        return
    if kind not in (
        "",
        "1",
        "2",
        "3",
        "4",
        "5",
        "6",
        "sms",
        "message",
        "chat",
        "sent",
        "received",
        "inbox",
        "incoming",
        "outgoing",
    ):
        return
    if not kind and not (sender or receiver or field("direction") or "body" in row):
        return
    direction = field("direction", "messagedirection") or kind
    direction = {
        "1": "incoming",
        "2": "outgoing",
        "3": "draft",
        "4": "outbox",
        "5": "failed",
        "6": "queued",
        "sent": "outgoing",
        "received": "incoming",
        "inbox": "incoming",
        "in": "incoming",
        "out": "outgoing",
    }.get(direction.lower(), direction.lower())
    if direction in ("message", "chat", "sms"):
        direction = ""
    if direction == "incoming":
        sender = sender or peer
    elif direction == "outgoing":
        receiver = receiver or peer
    info = {
        "Method": method,
        "Sender": sender,
        "Receiver": receiver,
        "Direction": direction,
        "Contact": field("contactname", "contact", "name"),
        "Address": peer,
        "Message ID": field("messageid", "id"),
        "Sent timestamp": field("datesent"),
    }
    return {k: v for k, v in info.items() if v}, body
