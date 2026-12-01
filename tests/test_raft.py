import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xmaker_raft import convert, segments  # noqa: E402


class RaftConversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = (ROOT / "obj_36_Citadels+Coin_PLA_4m32s_temp-fixed.xcode").read_text().splitlines()
        cls.converted, cls.report = convert(cls.original)

    def test_native_example_is_not_rewritten(self):
        stock = (ROOT / "01 Dual Tone Whistle.xcode").read_text().splitlines()
        output, report = convert(stock)
        self.assertEqual(output, stock)
        self.assertIn("left unchanged", report)

    def test_first_two_layers_use_native_dimensions_and_flow(self):
        markers = [i for i, line in enumerate(self.converted) if line == ";LAYER_CHANGE"]
        self.assertEqual([self.converted[i + 1] for i in markers[:3]],
                         [";Z:0.4", ";Z:0.7", ";Z:1"])
        expected = [(0.26608, 600), (0.0998, 1500)]
        for layer, (flow, feed) in enumerate(expected):
            block = self.converted[markers[layer]:markers[layer + 1]]
            moves, _ = segments(self.converted[:markers[layer + 1]])
            previous, _ = segments(self.converted[:markers[layer]])
            strokes = moves[len(previous):]
            self.assertGreaterEqual(len(strokes), 10)
            self.assertTrue(any(line == f"K1 F{feed}" for line in block))
            for stroke in strokes:
                self.assertAlmostEqual(stroke.extrusion / stroke.length, flow, places=4)
                for x, y in (stroke.start, stroke.end):
                    self.assertTrue(0 <= x <= 150 and 0 <= y <= 150)

    def test_later_geometry_and_temperature_are_preserved(self):
        self.assertIn("M104 S215", self.converted)
        original_markers = [i for i, line in enumerate(self.original) if line == ";LAYER_CHANGE"]
        new_markers = [i for i, line in enumerate(self.converted) if line == ";LAYER_CHANGE"]
        for old, new in zip(original_markers[2:], new_markers[2:]):
            self.assertAlmostEqual(float(self.converted[new + 1][3:]),
                                   float(self.original[old + 1][3:]) + 0.2)
        self.assertEqual(self.converted[-1], ";End of Gcode")

    def test_unknown_first_layer_is_rejected(self):
        altered = [line.replace(";TYPE:Support", ";TYPE:Outer wall")
                   for line in self.original]
        output, report = convert(altered)
        self.assertEqual(output, altered)
        self.assertIn("left unchanged", report)


if __name__ == "__main__":
    unittest.main()
