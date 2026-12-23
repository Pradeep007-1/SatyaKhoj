"""Deterministic Wi-Fi and DHCP log analysis.

Handles IPv4/IPv6 classification, MAC normalisation & locally-administered
(randomised) detection, DHCP lease parsing (CSV / JSON / TXT syslog), and
cross-device correlation (NAT sharing, DHCP reassignment, overlapping leases,
multi-AP roaming). Never assumes an IP or MAC address identifies a person.
"""

from __future__ import annotations

import csv
import io
import ipaddress
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from messages import EvidenceError

FIELDS = {
    "mac": "mac macaddress clientmac clientid hardwareaddress chaddr devicemac stamac",
    "privateIp": "privateip ip ipaddress localip assignedip clientip lanip yiaddr dhcpip ipv4 ipv6",
    "publicIp": "publicip wanip externalip natip egressip globalip",
    "assignment": "assignment iptype allocation leasetype staticdynamic dhcpmode ipmode",
    "leaseStart": "leasestart leasebegin starttime start connectedat connecttime connected timestamp datetime eventtime recordedat",
    "leaseEnd": "leaseend leaseexpiry expiry expires expiresat disconnectedat disconnecttime disconnected endtime",
    "date": "date eventdate logdate",
    "time": "time eventtimeonly logtime",
    "ap": "ap accesspoint apname location zone building floor room place",
    "bssid": "bssid apmac accesspointmac",
    "ssid": "ssid wifissid wlan networkname network",
    "authUser": "user username authuser account identity login userid email",
    "hostname": "hostname host devicename clientname clienthostname",
    "action": "action event eventtype status state kind type dhcpmessage",
    "gateway": "router gateway controller nas sensor source device",
    "note": "detail description message note notes",
}
LOOKUP = {name: key for key, group in FIELDS.items() for name in group.split()}
CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")

MAC_RE = re.compile(
    r"\b(?:[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5}|[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}|[0-9A-Fa-f]{12})\b"
)
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
KV_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_-]{1,24})=(\"[^\"]*\"|[^\s,;]+)")


def _norm_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def normalize_mac(value: str) -> dict[str, Any]:
    """Return canonical MAC and locally-administered (randomised) flag."""
    raw = str(value or "").strip()
    if not raw:
        return {"mac": "", "valid": False, "randomized": False, "note": ""}
    hex_only = re.sub(r"[^0-9A-Fa-f]", "", raw).upper()
    if len(hex_only) != 12 or hex_only == "000000000000" or hex_only == "FFFFFFFFFFFF":
        return {"mac": raw, "valid": False, "randomized": False, "note": "Invalid or broadcast MAC"}
    canonical = ":".join(hex_only[i : i + 2] for i in range(0, 12, 2))
    first_octet = int(hex_only[:2], 16)
    locally_administered = bool(first_octet & 0x02)
    multicast = bool(first_octet & 0x01)
    note = ""
    if locally_administered:
        note = "Locally administered bit set (likely randomised MAC, virtual interface, or managed device)."
    elif multicast:
        note = "Multicast MAC flag set — verify source record."
    return {
        "mac": canonical,
        "valid": True,
        "randomized": locally_administered,
        "multicast": multicast,
        "note": note,
    }


def classify_ip(value: str) -> dict[str, Any]:
    """Deterministically classify IPv4/IPv6 address scope and class."""
    raw = str(value or "").strip()
    if not raw:
        return {"ip": "", "valid": False, "version": None, "scope": "", "ipClass": "", "isPrivate": False, "isPublic": False}
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return {"ip": raw, "valid": False, "version": None, "scope": "Invalid", "ipClass": "", "isPrivate": False, "isPublic": False}

    ip_class = ""
    if addr.version == 4:
        first = int(str(addr).split(".")[0])
        if first <= 127:
            ip_class = "A"
        elif first <= 191:
            ip_class = "B"
        elif first <= 223:
            ip_class = "C"
        elif first <= 239:
            ip_class = "D (Multicast)"
        else:
            ip_class = "E (Reserved)"

    if addr.is_loopback:
        scope = "Loopback"
    elif addr.is_link_local:
        scope = "Link-local"
    elif addr.is_multicast:
        scope = "Multicast"
    elif addr.version == 4 and addr in CGNAT_NET:
        scope = "CGNAT"
    elif addr.is_private:
        scope = "Private"
    elif addr.is_reserved or addr.is_unspecified:
        scope = "Reserved"
    elif addr.is_global:
        scope = "Public"
    else:
        scope = "Reserved"

    return {
        "ip": str(addr),
        "valid": True,
        "version": addr.version,
        "scope": scope,
        "ipClass": ip_class,
        "isPrivate": scope in ("Private", "CGNAT", "Link-local", "Loopback"),
        "isPublic": scope == "Public",
    }


def _assignment(raw: str) -> str:
    val = _norm_key(raw)
    if not val:
        return "Unknown"
    if any(tok in val for tok in ("static", "fixed", "manual", "reserved", "reservation")):
        return "Static"
    if any(tok in val for tok in ("dynamic", "dhcp", "auto", "pool", "lease")):
        return "Dynamic"
    return "Unknown"


def is_wifi_dhcp_headers(columns: list[str]) -> bool:
    """Detect whether a table header represents Wi-Fi or DHCP logs."""
    mapped = {LOOKUP.get(_norm_key(c)) for c in columns}
    has_net_id = bool(mapped.intersection({"mac", "privateIp", "publicIp", "bssid"}))
    has_dhcp_signal = bool(
        mapped.intersection({"leaseStart", "leaseEnd", "assignment", "bssid", "publicIp", "authUser", "hostname"})
    )
    has_mac_and_ip = {"mac", "privateIp"} <= mapped
    return has_net_id and (has_dhcp_signal or has_mac_and_ip) and "ssid" in mapped or (
        has_mac_and_ip or ({"mac", "bssid"} <= mapped) or ({"privateIp", "leaseEnd"} <= mapped)
        or ({"privateIp", "publicIp"} <= mapped)
    )


def _parse_stamp(value: str, zone) -> tuple[str | None, str]:
    from ingest import parse_time

    raw = str(value or "").strip()
    if not raw:
        return None, ""
    try:
        dt = parse_time(raw, zone)
        return dt.isoformat(timespec="milliseconds" if dt.microsecond else "seconds"), raw
    except (ValueError, TypeError, OverflowError):
        return None, raw


def _build_event(d: dict[str, str], ref: str, raw: str, zone) -> dict[str, Any]:
    date_part = d.get("date", "").strip()
    time_part = d.get("time", "").strip()
    start_raw = d.get("leaseStart", "").strip() or " ".join(filter(None, [date_part, time_part]))
    start_iso, start_orig = _parse_stamp(start_raw, zone)
    end_iso, end_orig = _parse_stamp(d.get("leaseEnd", ""), zone)
    if not start_iso:
        raise ValueError("Missing or invalid timestamp")

    mac_info = normalize_mac(d.get("mac", ""))
    priv_info = classify_ip(d.get("privateIp", ""))
    pub_info = classify_ip(d.get("publicIp", ""))
    assign = _assignment(d.get("assignment", ""))
    bssid = d.get("bssid", "").strip()
    if bssid:
        bssid_norm = normalize_mac(bssid)
        bssid = bssid_norm["mac"] if bssid_norm["valid"] else bssid
    ssid = d.get("ssid", "").strip()
    ap = d.get("ap", "").strip()
    auth_user = d.get("authUser", "").strip()
    hostname = d.get("hostname", "").strip()
    action = d.get("action", "").strip() or "Lease / Session"
    gateway = d.get("gateway", "").strip()
    note = d.get("note", "").strip()

    wifi = {
        "mac": mac_info["mac"],
        "macValid": mac_info["valid"],
        "randomized": mac_info["randomized"],
        "macNote": mac_info["note"],
        "privateIp": priv_info["ip"],
        "privateScope": priv_info["scope"],
        "privateClass": priv_info["ipClass"],
        "publicIp": pub_info["ip"],
        "publicScope": pub_info["scope"],
        "publicClass": pub_info["ipClass"],
        "assignment": assign,
        "leaseStart": start_iso,
        "leaseEnd": end_iso,
        "leaseEndOriginal": end_orig,
        "ap": ap,
        "bssid": bssid,
        "ssid": ssid,
        "authUser": auth_user,
        "hostname": hostname,
        "action": action,
        "gateway": gateway,
    }

    flags = []
    if mac_info["randomized"]:
        flags.append("Randomised MAC")
    if priv_info["valid"] and priv_info["isPublic"]:
        flags.append("Public IP in private field")
    if pub_info["valid"] and pub_info["isPrivate"]:
        flags.append("Private/CGNAT IP in public field")
    if not end_iso:
        flags.append("No lease end / disconnect")
    wifi["flags"] = flags

    metadata = {
        "Method": "Wi-Fi / DHCP log",
        "MAC": mac_info["mac"] or "—",
        "Randomised MAC": "Yes (locally administered)" if mac_info["randomized"] else ("No" if mac_info["valid"] else "Unknown"),
        "Private IP": f"{priv_info['ip']} ({priv_info['scope']}{', Class ' + priv_info['ipClass'] if priv_info['ipClass'] else ''})" if priv_info["ip"] else "—",
        "Public IP": f"{pub_info['ip']} ({pub_info['scope']}{', Class ' + pub_info['ipClass'] if pub_info['ipClass'] else ''})" if pub_info["ip"] else "—",
        "Assignment": assign,
        "Lease start": start_orig or start_iso,
        "Lease end": end_orig or "Not recorded",
        "Access point": ap or "—",
        "BSSID": bssid or "—",
        "SSID": ssid or "—",
        "Auth user": auth_user or "—",
        "Hostname": hostname or "—",
        "Gateway": gateway or "—",
        "Action": action,
    }
    if flags:
        metadata["Flags"] = " · ".join(flags)

    parts = [
        mac_info["mac"] or hostname or "Unknown client",
        priv_info["ip"],
        f"NAT {pub_info['ip']}" if pub_info["ip"] else "",
        ssid or ap,
        assign if assign != "Unknown" else "",
        note,
    ]
    detail = " · ".join(p for p in parts if p)
    return {
        "time": start_iso,
        "original": start_orig,
        "location": ap or ssid or "",
        "type": "Wi-Fi",
        "detail": detail,
        "ref": ref,
        "raw": raw,
        "lat": None,
        "lon": None,
        "source": auth_user or hostname or gateway or ssid or mac_info["mac"],
        "metadata": metadata,
        "wifi": wifi,
    }


def _read_csv_wifi(text: str, zone) -> tuple[list[dict], list[str]] | None:
    lines = io.StringIO(text, newline="")
    first_header = None
    header_line = 0
    sep = ","
    for i, line in enumerate(lines, 1):
        if i > 20:
            break
        if not line.strip():
            continue
        for candidate in (",", ";", "\t", "|"):
            if candidate not in line:
                continue
            try:
                cols = next(csv.reader([line], delimiter=candidate))
            except csv.Error:
                continue
            if is_wifi_dhcp_headers(cols):
                first_header = cols
                header_line = i
                sep = candidate
                break
        if first_header is not None:
            break
    if first_header is None:
        return None

    mapped = [LOOKUP.get(_norm_key(c)) for c in first_header]
    source = io.StringIO(text, newline="")
    for _ in range(header_line):
        next(source)
    reader = csv.reader(source, delimiter=sep, strict=True)
    events: list[dict] = []
    errors: list[str] = []
    for idx, row in enumerate(reader, header_line + 1):
        if not any(cell.strip() for cell in row):
            continue
        if len(events) + len(errors) >= 5000:
            raise EvidenceError("Split the Wi-Fi/DHCP log into at most 5,000 records.")
        d: dict[str, str] = {}
        for key, value in zip(mapped, row):
            if key and value.strip() and key not in d:
                d[key] = value.strip()
        ref = f"Line {idx}"
        try:
            events.append(_build_event(d, ref, sep.join(row)[:4000], zone))
        except (ValueError, TypeError, OverflowError):
            errors.append(ref)
    if not events:
        raise EvidenceError("Wi-Fi/DHCP header found, but no valid records could be parsed.")
    return events, errors


def _read_json_wifi(obj: Any, zone) -> tuple[list[dict], list[str]] | None:
    rows = None
    if isinstance(obj, list):
        rows = obj
    elif isinstance(obj, dict):
        for k in ("leases", "dhcp", "wifi", "wifi_logs", "records", "logs", "sessions"):
            if isinstance(obj.get(k), list):
                rows = obj[k]
                break
    if not rows or not isinstance(rows[0], dict):
        return None
    sample_keys = list(rows[0].keys())
    if not is_wifi_dhcp_headers(sample_keys):
        return None
    events: list[dict] = []
    errors: list[str] = []
    for i, item in enumerate(rows):
        if len(events) + len(errors) >= 5000:
            raise EvidenceError("Split the Wi-Fi/DHCP JSON into at most 5,000 records.")
        if not isinstance(item, dict):
            errors.append(f"$[{i}]")
            continue
        d: dict[str, str] = {}
        for k, v in item.items():
            key = LOOKUP.get(_norm_key(k))
            if key and v not in (None, "") and key not in d:
                d[key] = str(v).strip()
        ref = f"$[{i}]"
        try:
            events.append(_build_event(d, ref, json.dumps(item, ensure_ascii=False)[:4000], zone))
        except (ValueError, TypeError, OverflowError):
            errors.append(ref)
    if not events:
        return None
    return events, errors


def _read_txt_wifi(text: str, zone) -> tuple[list[dict], list[str]] | None:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None
    dhcp_hits = sum(
        1
        for ln in lines[:40]
        if ("DHCP" in ln.upper() or "dnsmasq" in ln.lower() or "hostapd" in ln.lower() or ("mac=" in ln.lower() and "ip=" in ln.lower()))
    )
    if dhcp_hits == 0:
        return None

    events: list[dict] = []
    errors: list[str] = []
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if len(events) + len(errors) >= 5000:
            raise EvidenceError("Split the Wi-Fi/DHCP TXT log into at most 5,000 records.")
        ref = f"Line {i}"
        ts_match = re.match(
            r"^\[?(\d{4}[-/]\d{1,2}[-/]\d{1,2}[T ]\d{1,2}:\d{2}(?::\d{2})?(?:Z|[+-]\d\d:?\d\d)?|\d{1,2}[-/]\d{1,2}[-/]\d{4}[, ]+\d{1,2}:\d{2}(?::\d{2})?(?:\s?[APap][Mm])?)",
            line,
        )
        if not ts_match:
            errors.append(ref)
            continue
        d: dict[str, str] = {"leaseStart": ts_match[1]}
        kvs = KV_RE.findall(line)
        for k, v in kvs:
            mapped = LOOKUP.get(_norm_key(k))
            if mapped and mapped not in d:
                d[mapped] = v.strip('"')
        if "mac" not in d:
            macs = MAC_RE.findall(line)
            if macs:
                d["mac"] = macs[0]
        if "privateIp" not in d:
            ips = IPV4_RE.findall(line)
            if ips:
                d["privateIp"] = ips[0]
        action_match = re.search(r"\b(DHCP(?:ACK|OFFER|REQUEST|DISCOVER|RELEASE|NAK)|CONNECTED|DISCONNECTED|ASSOC|DISASSOC)\b", line, re.I)
        if action_match and "action" not in d:
            d["action"] = action_match[1].upper()
            if d["action"].startswith("DHCP") and "assignment" not in d:
                d["assignment"] = "Dynamic"
        if not (d.get("mac") or d.get("privateIp") or d.get("publicIp")):
            errors.append(ref)
            continue
        try:
            events.append(_build_event(d, ref, line[:4000], zone))
        except (ValueError, TypeError, OverflowError):
            errors.append(ref)
    if not events:
        return None
    return events, errors


def read(ext: str, data: bytes, zone) -> tuple[list[dict], list[str]] | None:
    """Return (events, errors) if file looks like Wi-Fi/DHCP logs, else None."""
    if ext not in ("csv", "json", "txt"):
        return None
    text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    if "\0" in text:
        return None
    if ext == "csv":
        return _read_csv_wifi(text, zone)
    if ext == "json":
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            return None
        return _read_json_wifi(obj, zone)
    return _read_txt_wifi(text, zone)


def _to_dt(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso)
    except ValueError:
        return None


def correlate_wifi(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic network correlation across Wi-Fi/DHCP events.

    Returns summary metrics and grouped findings:
    - sharedPublicIps: public IPs used by 2+ distinct MACs (NAT).
    - reassignedIps: private IPs assigned to 2+ distinct MACs over time.
    - overlappingLeases: same private IP with overlapping leases for 2+ MACs.
    - randomizedMacs: distinct locally-administered MACs.
    - multiApDevices: MACs observed on 2+ APs or BSSIDs.
    - missingLeaseEnds: count of records lacking leaseEnd/disconnect.
    """
    rows = [e for e in events if e.get("wifi") and not e.get("failed")]
    pub_to_macs: dict[str, set[str]] = defaultdict(set)
    priv_to_records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    mac_to_aps: dict[str, set[str]] = defaultdict(set)
    unique_macs: set[str] = set()
    rand_macs: set[str] = set()
    gateways: set[str] = set()
    missing_ends = 0

    for e in rows:
        w = e["wifi"]
        mac = w.get("mac") or ""
        if mac:
            unique_macs.add(mac)
            if w.get("randomized"):
                rand_macs.add(mac)
            ap_key = w.get("bssid") or w.get("ap") or ""
            if ap_key:
                mac_to_aps[mac].add(ap_key)
        if w.get("publicIp"):
            pub_to_macs[w["publicIp"]].add(mac or w.get("hostname") or e.get("ref", ""))
        if w.get("privateIp"):
            priv_to_records[w["privateIp"]].append(e)
        if w.get("gateway"):
            gateways.add(w["gateway"])
        if not w.get("leaseEnd"):
            missing_ends += 1

    shared_public = [
        {"publicIp": ip, "devices": len(macs), "sampleMacs": sorted(macs)[:8]}
        for ip, macs in sorted(pub_to_macs.items(), key=lambda x: -len(x[1]))
        if len(macs) > 1
    ]

    reassigned = []
    overlaps = []
    for ip, recs in priv_to_records.items():
        macs = {r["wifi"].get("mac") for r in recs if r["wifi"].get("mac")}
        if len(macs) > 1:
            reassigned.append({"privateIp": ip, "devices": len(macs), "macs": sorted(macs)[:8], "records": len(recs)})
            ordered = sorted(recs, key=lambda r: r["wifi"].get("leaseStart") or "")
            for idx in range(len(ordered) - 1):
                a, b = ordered[idx], ordered[idx + 1]
                ma, mb = a["wifi"].get("mac"), b["wifi"].get("mac")
                if not ma or not mb or ma == mb:
                    continue
                ea = _to_dt(a["wifi"].get("leaseEnd"))
                sb = _to_dt(b["wifi"].get("leaseStart"))
                if ea and sb and sb < ea:
                    overlaps.append({
                        "privateIp": ip,
                        "macA": ma,
                        "macB": mb,
                        "overlapStart": b["wifi"].get("leaseStart"),
                        "leaseAEnd": a["wifi"].get("leaseEnd"),
                        "sources": [a.get("ref"), b.get("ref")],
                    })

    multi_ap = [
        {"mac": mac, "aps": sorted(aps)}
        for mac, aps in sorted(mac_to_aps.items())
        if len(aps) > 1
    ]

    return {
        "totalRecords": len(rows),
        "uniqueDevices": len(unique_macs),
        "randomizedMacs": sorted(rand_macs),
        "sharedPublicIps": shared_public,
        "reassignedIps": reassigned,
        "overlappingLeases": overlaps,
        "multiApDevices": multi_ap,
        "gateways": sorted(gateways),
        "missingLeaseEnds": missing_ends,
    }
