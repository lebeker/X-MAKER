import sys
import subprocess
import tempfile
import unittest
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xmaker_raft import convert, net_filament_movement, segments  # noqa: E402


class RaftConversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = (ROOT / "obj_36_Citadels+Coin_PLA_4m32s_temp-fixed.xcode").read_text().splitlines()
        cls.converted, cls.report = convert(cls.original)

    def test_native_example_is_not_rewritten(self):
        path = ROOT / "01 Dual Tone Whistle.xcode"
        stock = path.read_text().splitlines()
        output, report = convert(stock)
        self.assertEqual(output, stock)
        self.assertIn("left unchanged", report)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "stock.xcode"
            subprocess.run([sys.executable, str(ROOT / "xmaker_raft.py"),
                            str(path), str(target)],
                           check=True, capture_output=True, text=True)
            self.assertEqual(target.read_bytes(), path.read_bytes())

    def test_four_raft_layers_use_native_dimensions_and_flow(self):
        markers = [i for i, line in enumerate(self.converted) if line == ";LAYER_CHANGE"]
        def without_usage(lines):
            return [line for line in lines if not line.startswith((
                ";Filament used:", ";Volume used:"))]
        self.assertEqual(without_usage(self.converted[:markers[0]]),
                         without_usage(self.original[:markers[0]]))
        self.assertEqual([line for line in self.converted if line.startswith(";LAYER_COUNT:")],
                         [";LAYER_COUNT:18"])
        self.assertEqual([self.converted[i + 1] for i in markers[:5]],
                         [";Z:0.4", ";Z:0.7", ";Z:0.92", ";Z:1.14", ";Z:1.4"])
        first_layer = self.converted[markers[0]:markers[1]]
        self.assertLessEqual(sum(line.startswith("W0 X") for line in first_layer), 4)
        expected = [(0.26608, 600), (0.0998, 1500),
                    (0.04573, 2400), (0.04573, 2400)]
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
        old_markers = [i for i, line in enumerate(self.original)
                       if line == ";LAYER_CHANGE"]
        old_top, _ = segments(self.original[:old_markers[5]])
        old_before_top, _ = segments(self.original[:old_markers[4]])
        new_top, _ = segments(self.converted[:markers[4]])
        new_before_top, _ = segments(self.converted[:markers[3]])
        old_length = sum(seg.length for seg in old_top[len(old_before_top):])
        new_length = sum(seg.length for seg in new_top[len(new_before_top):])
        self.assertGreater(new_length, 1.5 * old_length)

    def test_later_geometry_and_temperature_are_preserved(self):
        self.assertIn("M104 S215", self.converted)
        delta = (net_filament_movement(self.converted)
                 - net_filament_movement(self.original))
        old_used = int(next(line.split(":")[1] for line in self.original
                            if line.startswith(";Filament used:")))
        new_used = int(next(line.split(":")[1] for line in self.converted
                            if line.startswith(";Filament used:")))
        self.assertAlmostEqual(new_used - old_used, delta, delta=0.5)
        original_markers = [i for i, line in enumerate(self.original) if line == ";LAYER_CHANGE"]
        new_markers = [i for i, line in enumerate(self.converted) if line == ";LAYER_CHANGE"]
        z_shift = 1.4 - float(self.original[original_markers[5] + 1][3:])
        for old, new in zip(original_markers[5:], new_markers[4:]):
            self.assertAlmostEqual(float(self.converted[new + 1][3:]),
                                   float(self.original[old + 1][3:]) + z_shift)
        first_model = self.converted[new_markers[4]:new_markers[5]]
        first_extrusion = next(i for i, line in enumerate(first_model)
                               if line.startswith("K1 X") and " E" in line)
        self.assertIn("K1 Z1.4", first_model[:first_extrusion])
        self.assertEqual(self.converted[-1], ";End of Gcode")
        old_model = original_markers[5]
        new_model = new_markers[4]
        old_reset = self.original.index("G92 E0", old_model)
        new_reset = self.converted.index("G92 E0", new_model)
        def commands_without_z(lines):
            return [re.sub(r"(?<!\S)Z-?(?:\d+(?:\.\d*)?|\.\d+)", "Z*", line)
                    for line in lines if line and not line.startswith(";")]
        self.assertEqual(commands_without_z(self.converted[new_reset + 1:]),
                         commands_without_z(self.original[old_reset + 1:]))

    def test_upper_raft_strokes_cross_the_layer_below(self):
        marks = [i for i, line in enumerate(self.converted)
                 if line == ";LAYER_CHANGE"]
        directions = []
        for layer in (1, 2, 3):
            before, _ = segments(self.converted[:marks[layer]])
            through, _ = segments(self.converted[:marks[layer + 1]])
            longest = max(through[len(before):], key=lambda stroke: stroke.length)
            dx = longest.end[0] - longest.start[0]
            dy = longest.end[1] - longest.start[1]
            directions.append(dx * dy > 0)
        self.assertEqual(directions, [True, False, True])

    def test_command_forms_and_layer_markers_match_working_files(self):
        stock = (ROOT / "01 Dual Tone Whistle.xcode").read_text().splitlines()
        def signatures(lines):
            return {(parts[0], "".join(sorted(value[0] for value in parts[1:]
                                           if value[0].isalpha())))
                    for line in lines if line and not line.startswith(";")
                    for parts in [line.split()]}
        self.assertFalse(signatures(self.converted)
                         - signatures(self.original) - signatures(stock))
        for marker in (";LAYER_COUNT:", ";LAYER_CHANGE", ";BEFORE_LAYER_CHANGE",
                       ";AFTER_LAYER_CHANGE", ";G92 E0"):
            expected_delta = 0 if marker == ";LAYER_COUNT:" else -1
            self.assertEqual(sum(line.startswith(marker) for line in self.converted),
                             sum(line.startswith(marker) for line in self.original) + expected_delta)
        for command in ("G92 E0", "M104 ", "M109 ", "M140 ", "M190 ",
                        "M204 ", "M106 "):
            expected_delta = -1 if command == "G92 E0" else 0
            self.assertEqual(sum(line.startswith(command) for line in self.converted),
                             sum(line.startswith(command) for line in self.original) + expected_delta)
        old_first = self.original.index(";LAYER_CHANGE")
        new_first = self.converted.index(";LAYER_CHANGE")
        self.assertEqual([line for line in self.original[:old_first]
                          if line and not line.startswith(";")],
                         [line for line in self.converted[:new_first]
                          if line and not line.startswith(";")])

    def test_unknown_first_layer_is_rejected(self):
        altered = [line.replace(";TYPE:Support", ";TYPE:Outer wall")
                   for line in self.original]
        output, report = convert(altered)
        self.assertEqual(output, altered)
        self.assertIn("left unchanged", report)

    def test_raft_preserves_orca_first_layer_and_later_bed_targets(self):
        altered = self.original.copy()
        for old, new in (("M140 S50", "M140 S60"),
                         ("M190 S50", "M190 S60")):
            altered[altered.index(old)] = new
        output, report = convert(altered)
        first = output.index(";LAYER_CHANGE")
        self.assertIn("M140 S60", output[:first])
        self.assertIn("M190 S60", output[:first])
        source_first = altered.index(";LAYER_CHANGE")
        self.assertEqual([line for line in output[first:] if line.startswith("M140 ")],
                         [line for line in altered[source_first:] if line.startswith("M140 ")])
        self.assertIn("Converted five raft layers", report)

    def test_orca_input_adds_bed_wait_from_selected_target(self):
        source = self.original[self.original.index(";TYPE:Custom"):]
        source = [line for line in source if line != "M190 S50"]
        source[source.index("M140 S50")] = "M140 S58"
        with tempfile.TemporaryDirectory() as directory:
            input_path = Path(directory) / "orca.gcode"
            output_path = Path(directory) / "xmaker.xcode"
            input_path.write_text("\n".join(source) + "\n")
            subprocess.run([str(ROOT / "orka-x-maker-fix.sh"),
                            str(input_path), str(output_path)],
                           check=True, capture_output=True, text=True)
            lines = output_path.read_text().splitlines()
            first = lines.index(";LAYER_CHANGE")
            startup = lines[:first]
            self.assertIn("M140 S58", startup)
            self.assertIn("M190 S58", startup)
            self.assertLess(startup.index("M140 S58"), startup.index("M190 S58"))
            self.assertLess(startup.index("M190 S58"),
                            startup.index("K1 X25 Y0 E18 F720"))

    def test_mixed_model_and_support_layers_are_not_rewritten(self):
        source = (ROOT / "111.xcode").read_text().splitlines()
        output, report = convert(source)
        self.assertEqual(output, source)
        self.assertIn("left unchanged", report)

    def test_support_only_layer_after_raft_is_preserved(self):
        source = self.original.copy()
        marks = [i for i, line in enumerate(source) if line == ";LAYER_CHANGE"]
        for i in range(marks[5], marks[6]):
            if source[i].startswith(";TYPE:"):
                source[i] = ";TYPE:Support"
        # A support-only layer can start 0.2 mm after the last Orca raft layer.
        for i in range(marks[5], len(source)):
            line = source[i]
            if line.startswith(";Z:"):
                source[i] = f";Z:{float(line[3:]) - 0.2:g}"
            elif re.fullmatch(r";-?(?:\d+(?:\.\d*)?|\.\d+)", line):
                source[i] = f";{float(line[1:]) - 0.2:g}"
            elif line.startswith(("K1 ", "W0 ")):
                source[i] = re.sub(r"(?<!\S)Z(-?(?:\d+(?:\.\d*)?|\.\d+))",
                                   lambda match: f"Z{float(match.group(1)) - 0.2:g}", line)
        source[marks[5] + 2] = ";HEIGHT:0.2"
        converted, report = convert(source)
        converted_marks = [i for i, line in enumerate(converted)
                           if line == ";LAYER_CHANGE"]
        self.assertIn("Converted five raft layers", report)
        self.assertEqual([converted[i + 1] for i in converted_marks[:6]],
                         [";Z:0.4", ";Z:0.7", ";Z:0.92", ";Z:1.14",
                          ";Z:1.4", ";Z:1.6"])
        self.assertIn(";TYPE:Support",
                      converted[converted_marks[4]:converted_marks[5]])
        first_block = converted[converted_marks[0]:converted_marks[1]]
        first_strokes, _ = segments(converted[:converted_marks[1]])
        purge_strokes, _ = segments(converted[:converted_marks[0]])
        first_stroke = first_strokes[len(purge_strokes)]
        self.assertGreater(first_stroke.length, 5)
        self.assertAlmostEqual(first_stroke.extrusion / first_stroke.length,
                               0.26608, places=4)
        self.assertEqual(first_block[1], ";Z:0.4")

    def test_existing_printed_base_is_kept_when_rebuilding_release_surface(self):
        old_marks = [i for i, line in enumerate(self.original)
                     if line == ";LAYER_CHANGE"]
        native_marks = [i for i, line in enumerate(self.converted)
                        if line == ";LAYER_CHANGE"]
        upper = []
        for line in self.original[old_marks[2]:]:
            if line.startswith(";Z:"):
                line = f";Z:{float(line[3:]) + 0.2:g}"
            elif re.fullmatch(r";-?(?:\d+(?:\.\d*)?|\.\d+)", line):
                line = f";{float(line[1:]) + 0.2:g}"
            elif line.startswith(("K1 ", "W0 ")):
                line = re.sub(r"(?<!\S)Z(-?(?:\d+(?:\.\d*)?|\.\d+))",
                              lambda match: f"Z{float(match.group(1)) + 0.2:g}", line)
            upper.append(line)
        old_style = (self.original[:old_marks[0]]
                     + self.converted[native_marks[0]:native_marks[2]] + upper)
        old_style_marks = [i for i, line in enumerate(old_style)
                           if line == ";LAYER_CHANGE"]
        upgraded, report = convert(old_style)
        upgraded_marks = [i for i, line in enumerate(upgraded)
                          if line == ";LAYER_CHANGE"]
        self.assertIn("kept two existing base layers", report)
        self.assertEqual(upgraded[upgraded_marks[0]:upgraded_marks[2]],
                         old_style[old_style_marks[0]:old_style_marks[2]])
        self.assertEqual([upgraded[i + 1] for i in upgraded_marks[:5]],
                         [";Z:0.4", ";Z:0.7", ";Z:0.92", ";Z:1.14", ";Z:1.4"])

    def test_shell_pipeline_keeps_required_xcode_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "test.xcode"
            baseline = Path(directory) / "baseline.xcode"
            source = str(ROOT / "obj_36_Citadels+Coin_PLA_4m32s_temp-fixed.xcode")
            subprocess.run([str(ROOT / "orka-x-maker-fix.sh"), "--no-raft",
                            source, str(baseline)],
                           check=True, capture_output=True, text=True)
            subprocess.run([str(ROOT / "orka-x-maker-fix.sh"), source,
                            str(output)], check=True, capture_output=True, text=True)
            data = output.read_bytes()
            lines = data.decode("ascii").splitlines()
            self.assertEqual([line for line in lines if line.startswith(";LAYER_COUNT:")],
                             [";LAYER_COUNT:18"])
            self.assertEqual(lines[-1], ";End of Gcode")
            self.assertEqual(data.count(b"\r\n"), data.count(b"\n"))
            def prefix(path):
                raw = path.read_bytes().split(b";LAYER_CHANGE", 1)[0]
                return re.sub(rb"(?m)^;(Filament used|Volume used):[0-9]+",
                              rb";\1:*", raw)
            self.assertEqual(prefix(output), prefix(baseline))

    def test_orca_single_file_invocation_replaces_raft_in_place(self):
        source = ROOT / "obj_36_Citadels+Coin_PLA_4m32s_temp-fixed.xcode"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "orcaslicer-output.xcode"
            target.write_bytes(source.read_bytes())
            subprocess.run([str(ROOT / "orka-x-maker-fix.sh"), str(target)],
                           check=True, capture_output=True, text=True)
            lines = target.read_text().splitlines()
            markers = [i for i, line in enumerate(lines) if line == ";LAYER_CHANGE"]
            self.assertEqual([lines[i + 1] for i in markers[:5]],
                             [";Z:0.4", ";Z:0.7", ";Z:0.92", ";Z:1.14", ";Z:1.4"])
            self.assertEqual(lines.count(";LAYER_COUNT:18"), 1)

    def test_no_raft_shell_keeps_original_print_commands(self):
        source = ROOT / "obj_36_Citadels+Coin_PLA_4m32s_temp-fixed.xcode"
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "default.xcode"
            subprocess.run([str(ROOT / "orka-x-maker-fix.sh"), "--no-raft",
                            str(source), str(output)],
                           check=True, capture_output=True, text=True)
            def commands(path):
                return [line for line in path.read_text().splitlines()
                        if line and not line.startswith(";")]
            self.assertEqual(commands(output), commands(source))


if __name__ == "__main__":
    unittest.main()
