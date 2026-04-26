#!/usr/bin/env python3
"""
MBTA Transit Agent WebSocket client.

Connects to ws://mbta.agent.mitdataworksai.com/ws, sends a natural-language
query, and prints the agent's final answer. Zero third-party dependencies —
uses only the Python standard library (socket + RFC 6455 framing).

Usage:
    python3 client.py "What alerts are on the Red Line?"
    python3 client.py --raw "When is the next Green Line train at Park St?"
    python3 client.py --conversation-id abc123 "Follow-up question"
    python3 client.py --timeout 60 "Plan a route from Harvard to Downtown Crossing"
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import socket
import ssl
import struct
import sys
import time
from urllib.parse import urlparse

DEFAULT_URL = os.environ.get(
    "MBTA_AGENT_WS_URL", "ws://mbta.agent.mitdataworksai.com/ws"
)
DEFAULT_TIMEOUT = 45.0  # seconds to wait for the final "response" frame

# ---- RFC 6455 framing --------------------------------------------------------

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _handshake(sock: socket.socket, host: str, path: str, port: int) -> None:
    key = base64.b64encode(secrets.token_bytes(16)).decode()
    host_header = host if port in (80, 443) else f"{host}:{port}"
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host_header}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "User-Agent: mbta-agent-skill/1.0\r\n"
        "Origin: http://mbta.agent.mitdataworksai.com\r\n"
        "\r\n"
    )
    sock.sendall(req.encode("ascii"))

    # Read response headers until \r\n\r\n
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError("Server closed during handshake")
        buf += chunk
    header_end = buf.index(b"\r\n\r\n") + 4
    headers = buf[:header_end].decode("iso-8859-1", errors="replace")
    status_line = headers.split("\r\n", 1)[0]
    if "101" not in status_line:
        raise ConnectionError(f"Unexpected handshake response: {status_line!r}")

    # Anything after the headers is unexpected pre-frame data; keep it on the socket buffer.
    leftover = buf[header_end:]
    if leftover:
        # Stash on the socket object for the frame reader to consume first.
        sock._ws_prebuffer = leftover  # type: ignore[attr-defined]


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    prebuf: bytes = getattr(sock, "_ws_prebuffer", b"")
    if prebuf:
        if len(prebuf) >= n:
            out = prebuf[:n]
            sock._ws_prebuffer = prebuf[n:]  # type: ignore[attr-defined]
            return out
        sock._ws_prebuffer = b""  # type: ignore[attr-defined]
        out = prebuf
        n -= len(prebuf)
    else:
        out = b""
    while n > 0:
        chunk = sock.recv(n)
        if not chunk:
            raise ConnectionError("Connection closed while reading frame")
        out += chunk
        n -= len(chunk)
    return out


def _mask(payload: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % 4] for i, b in enumerate(payload))


def _send_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
    header = bytearray()
    header.append(0x80 | opcode)  # FIN + opcode
    length = len(payload)
    mask_bit = 0x80  # client frames MUST be masked
    if length < 126:
        header.append(mask_bit | length)
    elif length < (1 << 16):
        header.append(mask_bit | 126)
        header.extend(struct.pack(">H", length))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack(">Q", length))
    mask_key = secrets.token_bytes(4)
    header.extend(mask_key)
    sock.sendall(bytes(header) + _mask(payload, mask_key))


def _recv_frame(sock: socket.socket) -> tuple[int, bytes, bool]:
    b1, b2 = _recv_exact(sock, 2)
    fin = bool(b1 & 0x80)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F
    if length == 126:
        (length,) = struct.unpack(">H", _recv_exact(sock, 2))
    elif length == 127:
        (length,) = struct.unpack(">Q", _recv_exact(sock, 8))
    mask_key = _recv_exact(sock, 4) if masked else None
    payload = _recv_exact(sock, length) if length else b""
    if mask_key:
        payload = _mask(payload, mask_key)
    return opcode, payload, fin


def _recv_message(sock: socket.socket) -> tuple[int, bytes]:
    """Assemble a full message, handling continuation frames and control frames."""
    opcode = None
    buf = bytearray()
    while True:
        op, payload, fin = _recv_frame(sock)
        if op == OP_PING:
            _send_frame(sock, OP_PONG, payload)
            continue
        if op == OP_PONG:
            continue
        if op == OP_CLOSE:
            # Echo back the close frame and raise.
            try:
                _send_frame(sock, OP_CLOSE, payload[:2] if len(payload) >= 2 else b"")
            except OSError:
                pass
            raise ConnectionError("Server sent CLOSE frame")
        if op == OP_CONT:
            if opcode is None:
                raise ConnectionError("Unexpected CONTINUATION frame")
            buf.extend(payload)
        else:
            opcode = op
            buf.extend(payload)
        if fin:
            assert opcode is not None
            return opcode, bytes(buf)


# ---- High-level client -------------------------------------------------------


class MbtaAgentClient:
    def __init__(self, url: str = DEFAULT_URL, timeout: float = DEFAULT_TIMEOUT):
        self.url = url
        self.timeout = timeout
        self._sock: socket.socket | None = None

    def __enter__(self) -> "MbtaAgentClient":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def connect(self) -> None:
        parsed = urlparse(self.url)
        scheme = parsed.scheme.lower()
        if scheme not in ("ws", "wss"):
            raise ValueError(f"Unsupported scheme: {parsed.scheme!r}")
        host = parsed.hostname
        if not host:
            raise ValueError(f"Invalid URL: {self.url!r}")
        port = parsed.port or (443 if scheme == "wss" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        sock = socket.create_connection((host, port), timeout=self.timeout)
        if scheme == "wss":
            ctx = ssl.create_default_context()
            sock = ctx.wrap_socket(sock, server_hostname=host)
        sock.settimeout(self.timeout)
        _handshake(sock, host, path, port)
        self._sock = sock

    def close(self) -> None:
        if self._sock is not None:
            try:
                _send_frame(self._sock, OP_CLOSE, b"\x03\xe8")  # 1000 normal closure
            except OSError:
                pass
            try:
                self._sock.close()
            finally:
                self._sock = None

    def ask(
        self,
        message: str,
        *,
        conversation_id: str | None = None,
        force_protocol: str = "auto",
        collect_events: bool = False,
    ) -> dict:
        """Send a query and return the final response payload.

        If collect_events=True, returned dict includes an "events" list with every
        intermediate frame the server sent before the final 'response' message.
        """
        if self._sock is None:
            raise RuntimeError("Not connected. Use 'with MbtaAgentClient()' or call connect().")

        request = {
            "message": message,
            "force_protocol": force_protocol,
        }
        if conversation_id:
            request["conversation_id"] = conversation_id

        _send_frame(self._sock, OP_TEXT, json.dumps(request).encode("utf-8"))

        deadline = time.monotonic() + self.timeout
        events: list[dict] = []
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"No final response within {self.timeout:.0f}s "
                    f"(got {len(events)} intermediate event(s))"
                )
            self._sock.settimeout(remaining)
            opcode, payload = _recv_message(self._sock)
            if opcode != OP_TEXT:
                # Binary frames aren't expected from this agent — skip.
                continue
            try:
                frame = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                # Not JSON — capture raw for debugging but keep waiting.
                if collect_events:
                    events.append({"type": "raw", "data": payload.decode("utf-8", "replace")})
                continue

            msg_type = frame.get("type")
            if msg_type == "response":
                if collect_events:
                    frame["events"] = events
                return frame
            # Intermediate event (progress, thinking, tool_call, etc.)
            if collect_events:
                events.append(frame)


def ask_once(
    message: str,
    *,
    url: str = DEFAULT_URL,
    timeout: float = DEFAULT_TIMEOUT,
    conversation_id: str | None = None,
    force_protocol: str = "auto",
) -> dict:
    """Convenience: open a connection, ask one question, close."""
    with MbtaAgentClient(url=url, timeout=timeout) as client:
        return client.ask(
            message,
            conversation_id=conversation_id,
            force_protocol=force_protocol,
        )


# ---- CLI ---------------------------------------------------------------------


def _main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(
        prog="mbta-agent",
        description="Query the MBTA Transit Conversational Intelligence agent.",
    )
    p.add_argument("message", nargs="+", help="The natural-language question.")
    p.add_argument("--url", default=DEFAULT_URL, help=f"WebSocket URL (default: {DEFAULT_URL})")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                   help=f"Seconds to wait for the agent's response (default: {DEFAULT_TIMEOUT})")
    p.add_argument("--conversation-id", default=None, help="Continue an existing conversation.")
    p.add_argument("--force-protocol", default="auto", help="Override protocol (default: auto).")
    p.add_argument("--raw", action="store_true", help="Print the full JSON response, not just the text.")
    p.add_argument("--events", action="store_true",
                   help="With --raw, also include every intermediate event from the agent.")
    args = p.parse_args(argv)

    question = " ".join(args.message).strip()
    if not question:
        print("error: empty message", file=sys.stderr)
        return 2

    try:
        with MbtaAgentClient(url=args.url, timeout=args.timeout) as client:
            frame = client.ask(
                question,
                conversation_id=args.conversation_id,
                force_protocol=args.force_protocol,
                collect_events=args.events,
            )
    except (ConnectionError, TimeoutError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    if args.raw:
        json.dump(frame, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
    else:
        print(frame.get("response", ""))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
