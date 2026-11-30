"""区域文件（.mca）区块级替换：解压 → 替换 → 重压缩 → 重建表头 → 回读校验。"""

from __future__ import annotations

import gzip
import os
import struct
import zlib

SECTOR = 4096


class RegionError(Exception):
    pass


def read_entries(blob: bytes):
    """yield (index, offset_sector, sector_count, raw_payload)。"""
    if len(blob) < 2 * SECTOR:
        return
    header = blob[:SECTOR]
    for i in range(1024):
        entry = header[i * 4:i * 4 + 4]
        if len(entry) < 4:
            return
        offset = (entry[0] << 16) | (entry[1] << 8) | entry[2]
        count = entry[3]
        if not offset or not count:
            continue
        pos = offset * SECTOR
        if pos + 5 > len(blob):
            raise RegionError("chunk %d offset out of file" % i)
        length = struct.unpack(">I", blob[pos:pos + 4])[0]
        ctype = blob[pos + 4]
        payload = blob[pos + 5:pos + 4 + length]
        if len(payload) != length - 1:
            raise RegionError("chunk %d truncated" % i)
        yield i, ctype, payload


def decompress(ctype: int, payload: bytes) -> bytes:
    if ctype == 1:
        return gzip.decompress(payload)
    if ctype == 2:
        return zlib.decompress(payload)
    if ctype == 3:
        return payload
    raise RegionError("unknown compression type %d" % ctype)


def recompress(data: bytes) -> tuple[int, bytes]:
    return 2, zlib.compress(data, 6)


def rewrite(path: str, transform, dry: bool = False) -> dict:
    """transform(bytes) -> (new_bytes, hits)。只重压缩真正命中的区块。"""
    with open(path, "rb") as fh:
        blob = fh.read()
    if len(blob) < 2 * SECTOR:
        return {"file": path, "hits": 0, "chunks": 0, "empty": True}

    timestamps = blob[SECTOR:2 * SECTOR]
    chunks = list(read_entries(blob))
    rebuilt = []
    hits = 0
    for index, ctype, payload in chunks:
        data = decompress(ctype, payload)
        data2, n = transform(data)
        if n:
            hits += n
            rebuilt.append((index, *recompress(data2)))
        else:
            rebuilt.append((index, ctype, payload))

    if not hits or dry:
        return {"file": path, "hits": hits, "chunks": len(chunks), "empty": False}

    out = bytearray(2 * SECTOR)
    sector = 2
    order = {}
    for index, ctype, payload in rebuilt:
        body = bytes([ctype]) + payload
        total = 4 + len(body)
        sectors = (total + SECTOR - 1) // SECTOR
        if sectors > 255 or sector > 0xFFFFFF:
            raise RegionError("%s too large to rebuild" % path)
        out += struct.pack(">I", len(body)) + body
        out += b"\x00" * (sectors * SECTOR - total)
        out[index * 4:index * 4 + 4] = bytes(
            [(sector >> 16) & 255, (sector >> 8) & 255, sector & 255, sectors]
        )
        order[index] = sector
        sector += sectors
    out[SECTOR:2 * SECTOR] = timestamps

    tmp = path + ".symbiote-tmp"
    with open(tmp, "wb") as fh:
        fh.write(out)
    os.replace(tmp, path)
    verify(path)
    return {"file": path, "hits": hits, "chunks": len(chunks), "empty": False}


def verify(path: str) -> None:
    with open(path, "rb") as fh:
        blob = fh.read()
    for index, ctype, payload in read_entries(blob):
        decompress(ctype, payload)  # 解不开就抛错
