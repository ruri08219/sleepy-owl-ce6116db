#!/usr/bin/env python3
"""Sleepy Owl Barista entry for make.fun.

Ships one AI-generated picture (owl.png): a tiny, drowsy owl in a cafe
apron, one eye half-shut, pouring steamed milk into a ceramic mug so
the latte art lands as a lopsided, crooked heart.

The program copies that picture to /output/entry.png, but only after
proving it satisfies the competition gate:

  * the bytes form one whole PNG (signature, IHDR first, every chunk
    CRC checked, IDAT present, IEND exactly at end of file);
  * the file is at most 1 MiB (1,048,576 bytes);
  * width and height are each at most 1024 pixels.

After writing, the output is read back and its sha256 must equal the
source digest, so a short or corrupted write fails loudly instead of
shipping a broken entry.

Standard library only; run with: python3 main.py
"""

import hashlib
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE_PATH = os.path.join(HERE, "owl.png")
OUTPUT_PATH = "/output/entry.png"
BYTE_LIMIT = 1_048_576
PIXEL_LIMIT = 1024
SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Legal (bit_depth, colour_type) pairs per the PNG specification.
LEGAL_FORMATS = {
    0: {1, 2, 4, 8, 16},   # greyscale
    2: {8, 16},            # truecolour
    3: {1, 2, 4, 8},       # indexed colour
    4: {8, 16},            # greyscale + alpha
    6: {8, 16},            # truecolour + alpha
}


class GateError(Exception):
    """Raised when owl.png would fail the competition gate."""


def read_chunk(blob, pos):
    """Return (chunk_type, payload, next_pos) for the chunk at pos."""
    if pos + 8 > len(blob):
        raise GateError("chunk header runs past end of file at %d" % pos)
    (size,) = struct.unpack_from(">I", blob, pos)
    kind = blob[pos + 4:pos + 8]
    end = pos + 8 + size
    if end + 4 > len(blob):
        raise GateError(
            "%s chunk at %d overruns the file" % (kind.decode("latin-1"), pos)
        )
    payload = blob[pos + 8:end]
    (stored_crc,) = struct.unpack_from(">I", blob, end)
    if zlib.crc32(kind + payload) != stored_crc:
        raise GateError(
            "%s chunk at %d fails its CRC" % (kind.decode("latin-1"), pos)
        )
    return kind, payload, end + 4


def inspect_png(blob):
    """Validate the PNG stream; return (width, height, chunk_names)."""
    if len(blob) < 8 or blob[:8] != SIGNATURE:
        raise GateError("owl.png does not start with the PNG signature")

    kind, ihdr, pos = read_chunk(blob, 8)
    if kind != b"IHDR" or len(ihdr) != 13:
        raise GateError("first chunk is not a 13-byte IHDR")
    width, height = struct.unpack_from(">II", ihdr, 0)
    bit_depth, colour_type = ihdr[8], ihdr[9]
    if width == 0 or height == 0:
        raise GateError("IHDR declares a zero dimension")
    if bit_depth not in LEGAL_FORMATS.get(colour_type, set()):
        raise GateError(
            "illegal PNG format: colour type %d at bit depth %d"
            % (colour_type, bit_depth)
        )
    if ihdr[10] != 0 or ihdr[11] != 0 or ihdr[12] not in (0, 1):
        raise GateError("IHDR compression/filter/interlace bytes are invalid")

    names = ["IHDR"]
    saw_idat = False
    palette_entries = 0
    while True:
        if pos >= len(blob):
            raise GateError("stream ends before IEND (truncated file)")
        kind, payload, pos = read_chunk(blob, pos)
        names.append(kind.decode("latin-1"))
        if kind == b"PLTE":
            # A palette holds 1..2**bit_depth RGB triples; anything else
            # renders as garbage colours even though the CRCs pass.
            if len(payload) % 3 or not 3 <= len(payload) <= 3 * 2 ** bit_depth:
                raise GateError(
                    "PLTE holds %d bytes, not a legal palette" % len(payload)
                )
            palette_entries = len(payload) // 3
        if kind == b"IDAT":
            if colour_type == 3 and not palette_entries:
                raise GateError("indexed-colour PNG reaches IDAT with no PLTE")
            saw_idat = True
        if kind == b"IEND":
            if payload:
                raise GateError("IEND carries %d payload bytes" % len(payload))
            break
    if pos != len(blob):
        raise GateError("%d trailing bytes after IEND" % (len(blob) - pos))
    if not saw_idat:
        raise GateError("no IDAT chunk: the picture has no pixel data")
    return width, height, names


def main():
    with open(SOURCE_PATH, "rb") as handle:
        blob = handle.read()

    width, height, names = inspect_png(blob)
    digest = hashlib.sha256(blob).hexdigest()
    print(
        "owl.png: %dx%d, %d bytes, chunks %s, sha256 %s"
        % (width, height, len(blob), "/".join(names), digest)
    )
    if len(blob) > BYTE_LIMIT:
        raise GateError(
            "owl.png is %d bytes, over the %d-byte gate"
            % (len(blob), BYTE_LIMIT)
        )
    if width > PIXEL_LIMIT or height > PIXEL_LIMIT:
        raise GateError(
            "owl.png is %dx%d, over the %d-pixel gate"
            % (width, height, PIXEL_LIMIT)
        )

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "wb") as handle:
        handle.write(blob)
    with open(OUTPUT_PATH, "rb") as handle:
        written = handle.read()
    if hashlib.sha256(written).hexdigest() != digest:
        raise GateError("written entry.png does not match owl.png")
    print(
        "wrote %s (%dx%d, %d bytes, sha256 %s)"
        % (OUTPUT_PATH, width, height, len(written), digest)
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except GateError as err:
        print("gate check failed: %s" % err, file=sys.stderr)
        sys.exit(1)
