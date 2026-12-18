"""Одна довжина uint32 big-endian і рівно стільки байтів JSON UTF-8."""
import json
import os
import socket
import struct

HOST = os.environ.get("BROKER_HOST", "127.0.0.1")
HEADER = struct.Struct(">I")

def nadislaty(sock, obj):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    sock.sendall(HEADER.pack(len(data)) + data)

def otrymaty_rivno(sock, n):
    """Не з'їсти байти наступної рамки й не зациклитися після EOF."""
    data = bytearray()
    while len(data) < n:
        part = sock.recv(min(65536, n - len(data)))
        if not part:
            raise ConnectionError(f"з'єднання закрито: отримано {len(data)} з {n} байтів")
        data.extend(part)
    return data

def otrymaty(sock):
    (n,) = HEADER.unpack(otrymaty_rivno(sock, HEADER.size))
    return json.loads(otrymaty_rivno(sock, n).decode("utf-8"))

def pidkliuchytys(port, taimaut=None):
    sock = socket.create_connection((HOST,port),timeout=taimaut)
    sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
    return sock

def zapyt(sock, obj):
    nadislaty(sock,obj)
    return otrymaty(sock)
