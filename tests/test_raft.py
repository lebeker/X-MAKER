import sys
import subprocess
import tempfile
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
        self.assertEqual(self.converted[:markers[0]], self.original[:markers[0]])
        self.assertEqual([line for line in self.converted if line.startswith(";LAYER_COUNT:")],
                         [";LAYER_COUNT:18"])
        self.assertEqual([self.converted[i + 1] for i in markers[:3]],
                         [";Z:0.4", ";Z:0.7", ";Z:1"])
        first_layer = self.converted[markers[0]:markers[1]]
        self.assertLessEqual(sum(line.startswith("W0 X") for line in first_layer), 4)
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

    def test_curved_nonparallel_raft_is_converted(self):
        source = (ROOT / "111.xcode").read_text().splitlines()
        output, report = convert(source)
        self.assertIn("Converted raft", report)
        markers = [i for i, line in enumerate(output) if line == ";LAYER_CHANGE"]
        self.assertEqual([output[i + 1] for i in markers[:4]],
                         [";Z:0.4", ";Z:0.7", ";Z:0.9", ";Z:1.1"])
        self.assertEqual(sum(line.startswith(";LAYER_COUNT:") for line in output), 1)
        self.assertIn(";XMAKER_RAFT_BASE: wide hatch", output)
        self.assertIn(";XMAKER_RAFT_SUPPORT: diagonal crosshatch", output)
        before, _ = segments(output[:markers[0]])
        through_first, _ = segments(output[:markers[1]])
        first_layer = through_first[len(before):]
        x_values = [x for seg in first_layer for x, _ in (seg.start, seg.end)]
        self.assertGreater(max(x_values) - min(x_values), 30)

    def test_shell_pipeline_keeps_required_xcode_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "test.xcode"
            subprocess.run([str(ROOT / "orka-x-maker-fix.sh"),
                            str(ROOT / "obj_36_Citadels+Coin_PLA_4m32s_temp-fixed.xcode"),
                            str(output)], check=True, capture_output=True, text=True)
            data = output.read_bytes()
            lines = data.decode("ascii").splitlines()
            self.assertEqual(sum(line.startswith(";LAYER_COUNT:") for line in lines), 1)
            self.assertEqual(lines[-1], ";End of Gcode")
            self.assertEqual(data.count(b"\r\n"), len(lines))


if __name__ == "__main__":
    unittest.main()
