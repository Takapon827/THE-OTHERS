#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import socket
import struct
import select
from typing import Optional, Tuple, List

LISTEN_PORTS = {
    9100: "A",
    9101: "B",
    9102: "C",
    9103: "D",
}

LISTEN_IP = "0.0.0.0"

ROUTING_MODE = "AUTO"

ATOMS = {
    "A": ("192.168.50.60", 9001),
    "B": ("192.168.50.115",  9002),
    "C": ("192.168.50.118", 9003),
    "D": ("192.168.50.184", 9004),
}

BROADCAST_ON_UNROUTED = False

VERBOSE = True


def _read_osc_string(buf: bytes, offset: int) -> Tuple[str, int]:
    end = buf.find(b"\x00", offset)
    if end == -1:
        raise ValueError("OSC string not terminated")
    s = buf[offset:end].decode("utf-8", errors="replace")
    next_off = (end + 4) & ~0x03
    return s, next_off

def _parse_osc(buf: bytes) -> Tuple[str, str, List[object]]:
    addr, off = _read_osc_string(buf, 0)
    tags, off = _read_osc_string(buf, off)
    if not tags.startswith(","):
        raise ValueError("OSC typetag must start with ','")

    args: List[object] = []
    for t in tags[1:]:
        if t == "i":
            (v,) = struct.unpack(">i", buf[off:off+4])
            off += 4
            args.append(v)
        elif t == "f":
            (v,) = struct.unpack(">f", buf[off:off+4])
            off += 4
            args.append(v)
        elif t == "s":
            v, off = _read_osc_string(buf, off)
            args.append(v)
        else:
            raise ValueError(f"OSC type '{t}' not supported")
    return addr, tags, args


def _clean_tag(token: str) -> str:
    token = token.strip()
    token = token.lstrip("/")
    token = token.split("/")[-1]
    token = token.split(",")[0]
    token = token.rstrip(":")
    return token.upper()


def parse_by_tag(data: bytes) -> Tuple[Optional[str], Optional[bytes]]:
    try:
        addr, _tags, args = _parse_osc(data)
        tag = _clean_tag(addr)
        if tag in ATOMS:
            payload = " ".join(str(a) for a in args).strip()
            if payload == "":
                return tag, b"\n"
            return tag, (payload + "\n").encode("utf-8")
    except Exception:
        pass

    try:
        text = data.decode("utf-8", errors="strict").strip()
    except UnicodeDecodeError:
        return None, None

    if not text:
        return None, None

    head, *rest = text.split(maxsplit=1)
    tag = _clean_tag(head)

    if tag in ATOMS and rest:
        payload = rest[0].strip()
        return tag, (payload + "\n").encode("utf-8")

    return None, None


def payload_from_port(data: bytes) -> bytes:
    try:
        text = data.decode("utf-8", errors="strict").strip()
        return (text + "\n").encode("utf-8")
    except UnicodeDecodeError:
        return data


def route(dat: bytes, local_port: int) -> Tuple[Optional[str], Optional[bytes], str]:
    if ROUTING_MODE in ("AUTO", "PORT"):
        tag = LISTEN_PORTS.get(local_port)
        if tag in ATOMS:
            return tag, payload_from_port(dat), f"PORT:{local_port}->{tag}"

        if ROUTING_MODE == "PORT":
            return None, None, f"PORT:{local_port} unmapped"

    if ROUTING_MODE in ("AUTO", "TAG"):
        tag2, payload2 = parse_by_tag(dat)
        if tag2 in ATOMS and payload2 is not None:
            return tag2, payload2, "TAG:parsed"

    return None, None, "UNROUTED"


def main():
    socks = []
    for p in sorted(LISTEN_PORTS.keys()):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind((LISTEN_IP, p))
        socks.append(s)

    sock_out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    print("[Bridge] ==== START ====")
    print(f"[Bridge] LISTEN_IP={LISTEN_IP}")
    print(f"[Bridge] ROUTING_MODE={ROUTING_MODE}")
    print(f"[Bridge] BROADCAST_ON_UNROUTED={BROADCAST_ON_UNROUTED}")
    print("[Bridge] Listen ports:")
    for p, t in sorted(LISTEN_PORTS.items()):
        print(f"  - {p} -> {t}")
    print("[Bridge] Atom targets:")
    for t, (ip, port) in ATOMS.items():
        print(f"  - {t}: {ip}:{port}")
    print("[Bridge] =================\n")

    try:
        while True:
            r, _, _ = select.select(socks, [], [])
            for s in r:
                data, src = s.recvfrom(4096)
                local_port = s.getsockname()[1]

                tag, payload, reason = route(data, local_port)

                if VERBOSE:
                    try:
                        prev = (payload or b"").decode("utf-8", errors="replace").strip()
                    except Exception:
                        prev = f"<{len(payload or b'')} bytes>"
                    print(f"[Bridge] from={src} on_port={local_port} reason={reason} tag={tag} payload='{prev}'")

                if tag is None or payload is None:
                    if BROADCAST_ON_UNROUTED:
                        for _t, (ip, port) in ATOMS.items():
                            sock_out.sendto(data, (ip, port))
                    continue

                ip, port = ATOMS[tag]
                sock_out.sendto(payload, (ip, port))

    except KeyboardInterrupt:
        print("\n[Bridge] Stop requested. Bye.")
    finally:
        for s in socks:
            try:
                s.close()
            except Exception:
                pass
        try:
            sock_out.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()