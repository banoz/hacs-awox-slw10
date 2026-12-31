"""Find the SL-W10 light root and call its UPnP actions.

Port 34000 only implements power on this firmware. Brightness, color
temperature, and RGB are the DimmableLight services. Their port is chosen
at boot, so it is discovered and then remembered.
"""

from __future__ import annotations

import socket
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html import escape

SEARCH_TARGETS = (
    "urn:schemas-upnp-org:device:DimmableLight:1",
    "ssdp:all",
)


class CannotConnect(Exception):
    """The speaker did not answer as a DimmableLight."""


@dataclass
class LightRoot:
    """A reachable DimmableLight description."""

    host: str
    port: int
    name: str
    udn: str

    @property
    def origin(self) -> str:
        return f"http://{self.host}:{self.port}"


def _local_ip(host: str) -> str:
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect((host, 34000))
        return probe.getsockname()[0]
    finally:
        probe.close()


def _ssdp(host: str) -> list[str]:
    """Return description URLs heard from this host."""
    message = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 1\r\n"
        "ST: {target}\r\n"
        "\r\n"
    )
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        local = _local_ip(host)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local))
        sock.bind((local, 0))
        sock.settimeout(0.4)
        for target in SEARCH_TARGETS:
            sock.sendto(message.format(target=target).encode(), ("239.255.255.250", 1900))
        found: list[str] = []
        started = time.monotonic()
        while time.monotonic() - started < 2.5:
            try:
                data, addr = sock.recvfrom(8192)
            except socket.timeout:
                continue
            if addr[0] != host:
                continue
            for line in data.decode("latin1", "replace").split("\r\n"):
                if not line.lower().startswith("location:"):
                    continue
                location = line.split(":", 1)[1].strip()
                if location not in found:
                    found.append(location)
            if len(found) >= 3:
                break
        return found
    except OSError:
        return []
    finally:
        sock.close()


def _connects(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.25)
    try:
        return sock.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def _description(host: str, port: int) -> LightRoot | None:
    try:
        with socket.create_connection((host, port), 1.5) as sock:
            sock.sendall(f"GET /aw HTTP/1.0\r\nHost: {host}:{port}\r\n\r\n".encode())
            chunks = []
            while True:
                block = sock.recv(4096)
                if not block:
                    break
                chunks.append(block)
                if sum(len(part) for part in chunks) > 200_000:
                    break
    except OSError:
        return None
    raw = b"".join(chunks)
    head, _, body = raw.partition(b"\r\n\r\n")
    if b" 200 " not in head.split(b"\r\n", 1)[0]:
        return None
    if b"DimmableLight" not in body:
        return None
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return None
    name = udn = ""
    for element in root.iter():
        tag = element.tag.split("}")[-1]
        if tag == "friendlyName" and not name:
            name = (element.text or "").strip()
        elif tag == "UDN" and not udn:
            udn = (element.text or "").strip()
    if not udn:
        return None
    return LightRoot(host=host, port=port, name=name or host, udn=udn)


def _scan(host: str) -> LightRoot | None:
    with ThreadPoolExecutor(max_workers=128) as pool:
        open_ports = [
            port
            for port in pool.map(lambda port: port if _connects(host, port) else None, range(1024, 65536))
            if port
        ]
    for port in open_ports:
        found = _description(host, port)
        if found is not None:
            return found
    return None


def discover(host: str, cached_port: int | None = None) -> LightRoot:
    """Locate the DimmableLight root for one speaker."""
    if cached_port:
        found = _description(host, cached_port)
        if found is not None:
            return found
    for location in _ssdp(host):
        parsed = location.split("/")[2] if location.startswith("http://") else ""
        found_host, _, port_text = parsed.partition(":")
        if found_host == host and port_text.isdigit():
            found = _description(host, int(port_text))
            if found is not None:
                return found
    found = _scan(host)
    if found is None:
        raise CannotConnect
    return found


def soap(origin: str, control: str, service: str, action: str, arguments: dict[str, str] | None = None) -> str:
    """POST one UPnP action and return the response body."""
    inner = "".join(f"<{name}>{escape(value)}</{name}>" for name, value in (arguments or {}).items())
    payload = (
        '<?xml version="1.0"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        f'<s:Body><u:{action} xmlns:u="{service}">{inner}</u:{action}></s:Body></s:Envelope>'
    ).encode()
    request = urllib.request.Request(
        origin + control,
        data=payload,
        method="POST",
        headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPACTION": f'"{service}#{action}"',
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            body = response.read().decode("utf-8", "replace")
    except OSError as err:
        raise CannotConnect from err
    if "<faultcode" in body.lower() or "UPnPError" in body:
        raise CannotConnect(body[:300])
    return body


def value(body: str, tag: str) -> str | None:
    """Return the text of the first matching element."""
    start = body.find(f"<{tag}>")
    end = body.find(f"</{tag}>")
    if start < 0 or end < start:
        return None
    return body[start + len(tag) + 2 : end].strip()
