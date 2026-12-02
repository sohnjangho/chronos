"""받은 꾸러미 막기 시험의 작은 손수 만든 zip(몇 백 바이트 ~ 몇 KB). 불어나는 엔티티 · 큰 꾸러미 · 잘 줄어드는 큰 내용은
만들지 않는다 — 엔티티는 한 단계짜리 작은 것 하나, 항목 수 상한은 시험이 작게 바꿔 본다. 한도 시험은 5초 SIGALRM 아래(within)."""

import io
import signal
import struct
import time
import zipfile
from contextlib import contextmanager

DTD = b'<!DOCTYPE x [<!ENTITY e "ga">]>'  # 한 단계짜리 작은 엔티티 하나 — 불어나지 않는다


def rebuilt(data: bytes, compress: dict[str, int] | None = None, change: dict[str, bytes] | None = None,
            extra: dict[str, bytes] | None = None) -> bytes:
    """꾸러미 사본: compress = {이름: 압축 방식}(나머지는 원래 방식), change = {이름: 새 바이트}, extra = 끝에 더할 항목."""
    compress, change = compress or {}, change or {}
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w") as zout:
        for info in zin.infolist():
            body = change.get(info.filename, zin.read(info))
            zout.writestr(info.filename, body, compress_type=compress.get(info.filename, info.compress_type))
        for name, body in (extra or {}).items():
            zout.writestr(name, body, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def declared(data: bytes, name: str, size: int, crc: int | None = None) -> bytes:
    """중앙 디렉터리(zipfile 이 믿는 목록)에 적힌 name 의 압축 풀린 크기를 size 로(crc 를 주면 CRC 도) — 내용은 그대로 작다."""
    out, i = bytearray(data), data.find(b"PK\x01\x02")
    while i != -1:
        if out[i + 46:i + 46 + struct.unpack_from("<H", out, i + 28)[0]] == name.encode():
            struct.pack_into("<I", out, i + 24, size)
            if crc is not None:
                struct.pack_into("<I", out, i + 16, crc)
        i = data.find(b"PK\x01\x02", i + 4)
    return bytes(out)


def with_dtd(xml: bytes, prolog: bytes = b"") -> bytes:
    """XML 선언 뒤(없으면 맨 앞)에 prolog(주석 등)와 작은 DTD 를 넣는다."""
    if xml.startswith(b"<?xml"):
        end = xml.index(b"?>") + 2
        return xml[:end] + prolog + DTD + xml[end:]
    return prolog + DTD + xml


def part(data: bytes, name: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(name)


@contextmanager
def within(seconds: int = 5):
    """안의 일이 seconds 초를 넘으면 TimeoutError(SIGALRM). 먼저 걸려 있던 alarm 은 남은 시간으로 되돌린다."""
    def stop(*_):
        raise TimeoutError(f"{seconds}초를 넘었습니다")

    old = signal.signal(signal.SIGALRM, stop)
    before, started = signal.alarm(seconds), time.monotonic()
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
        if before:
            signal.alarm(max(1, before - int(time.monotonic() - started)))
