import struct
import unittest

from PIL import Image

from todo_sync.xth import decode_xth, encode_xth, read_header


class XthTests(unittest.TestCase):
    def test_encodes_expected_header_and_dual_bitplanes(self):
        image = Image.new("L", (4, 8))
        for x, level in enumerate([255, 85, 170, 0]):
            for y in range(8):
                image.putpixel((x, y), level)

        encoded = encode_xth(image)

        values = struct.unpack("<4sHHBBIQ", encoded[:22])
        self.assertEqual(values, (b"XTH\0", 4, 8, 1, 0, 8, 0))
        self.assertEqual(
            encoded[22:],
            bytes([0xFF, 0xFF, 0x00, 0x00, 0xFF, 0x00, 0xFF, 0x00]),
        )

    def test_round_trip_preserves_four_gray_levels(self):
        image = Image.new("L", (5, 9))
        levels = [0, 85, 170, 255]
        for y in range(image.height):
            for x in range(image.width):
                image.putpixel((x, y), levels[(x + y) % 4])

        decoded = decode_xth(encode_xth(image))

        self.assertEqual(decoded.tobytes(), image.tobytes())

    def test_x3_payload_has_verified_dimensions_and_size(self):
        encoded = encode_xth(Image.new("L", (528, 792), 255))
        header = read_header(encoded)

        self.assertEqual((header.width, header.height, header.color_mode), (528, 792, 1))
        self.assertEqual(len(encoded), 104566)


if __name__ == "__main__":
    unittest.main()
