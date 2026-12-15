from __future__ import annotations

import struct
from dataclasses import dataclass

from PIL import Image


HEADER_FORMAT = "<4sHHBBIQ"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
MAGIC = b"XTH\0"
LUMA_BY_VALUE = (255, 85, 170, 0)


@dataclass(frozen=True)
class XthHeader:
    width: int
    height: int
    color_mode: int
    compression: int
    data_size: int
    reserved: int


def _gray_to_value(gray: int) -> int:
    if gray >= 213:
        return 0
    if gray >= 128:
        return 2
    if gray >= 43:
        return 1
    return 3


def read_header(data: bytes) -> XthHeader:
    if len(data) < HEADER_SIZE:
        raise ValueError("XTH header is truncated")
    magic, width, height, color_mode, compression, data_size, reserved = struct.unpack(
        HEADER_FORMAT,
        data[:HEADER_SIZE],
    )
    if magic != MAGIC:
        raise ValueError("Invalid XTH magic")
    if not width or not height:
        raise ValueError("XTH dimensions must be non-zero")
    if compression != 0:
        raise ValueError("Compressed XTH files are not supported")
    expected_size = width * ((height + 7) // 8) * 2
    if data_size != expected_size:
        raise ValueError(f"Invalid XTH data size: expected {expected_size}, got {data_size}")
    if len(data) != HEADER_SIZE + data_size:
        raise ValueError("XTH payload length does not match its header")
    return XthHeader(width, height, color_mode, compression, data_size, reserved)


def encode_xth(image: Image.Image, *, color_mode: int = 1, reserved: int = 0) -> bytes:
    gray_image = image.convert("L")
    width, height = gray_image.size
    if not width or not height:
        raise ValueError("XTH dimensions must be non-zero")
    if width > 65535 or height > 65535:
        raise ValueError("XTH dimensions exceed uint16")

    column_bytes = (height + 7) // 8
    plane_size = width * column_bytes
    high_plane = bytearray(plane_size)
    low_plane = bytearray(plane_size)
    pixels = gray_image.load()

    for stored_column in range(width):
        x = width - 1 - stored_column
        column_offset = stored_column * column_bytes
        for block_y in range(column_bytes):
            high_byte = 0
            low_byte = 0
            for bit_index in range(8):
                y = block_y * 8 + bit_index
                value = _gray_to_value(pixels[x, y]) if y < height else 0
                shift = 7 - bit_index
                high_byte |= ((value >> 1) & 1) << shift
                low_byte |= (value & 1) << shift
            high_plane[column_offset + block_y] = high_byte
            low_plane[column_offset + block_y] = low_byte

    payload = bytes(high_plane + low_plane)
    header = struct.pack(
        HEADER_FORMAT,
        MAGIC,
        width,
        height,
        color_mode,
        0,
        len(payload),
        reserved,
    )
    return header + payload


def decode_xth(data: bytes) -> Image.Image:
    header = read_header(data)
    payload = data[HEADER_SIZE:]
    column_bytes = (header.height + 7) // 8
    plane_size = header.width * column_bytes
    high_plane = payload[:plane_size]
    low_plane = payload[plane_size:]
    pixels = bytearray(header.width * header.height)

    for stored_column in range(header.width):
        x = header.width - 1 - stored_column
        column_offset = stored_column * column_bytes
        for block_y in range(column_bytes):
            high_byte = high_plane[column_offset + block_y]
            low_byte = low_plane[column_offset + block_y]
            for bit_index in range(8):
                y = block_y * 8 + bit_index
                if y >= header.height:
                    break
                shift = 7 - bit_index
                value = (((high_byte >> shift) & 1) << 1) | ((low_byte >> shift) & 1)
                pixels[y * header.width + x] = LUMA_BY_VALUE[value]

    return Image.frombytes("L", (header.width, header.height), bytes(pixels))
