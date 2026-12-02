# X-MAKER raft converter

This project prepares OrcaSlicer G-code/Xcode for the AOSEED X-MAKER. The shell
script wraps the print in the X-MAKER header and converts motion commands.
The original conversion remains the default. Raft replacement is a separate,
experimental mode because it has not been validated on the printer.

## Use

Python 3 and Bash are required. No Python packages are needed.

```sh
./orka-x-maker-fix.sh input.gcode output.xcode
# Experimental raft replacement only when explicitly selected:
./orka-x-maker-fix.sh --raft input.gcode output-with-raft.xcode
```

The input can also be an existing `.xcode` file. The output ends with
`;End of Gcode`, retains the `;LAYER_COUNT` marker expected by X-MAKER, and
uses CRLF line endings. The converter builds the raft footprint from all
extruded paths in Orca's first support layer, including curved paths. It
stops with an error if that footprint cannot be rasterized or covered safely.
Prints without an Orca raft are left unchanged by the Python step.

## What changes

The stock X-MAKER examples use approximately **0.266 mm of 1.75 mm filament
per mm of path** at **Z 0.4 mm**, **10 mm/s** on the first raft layer. Their
second raft layer uses approximately **0.0998 mm/mm** at **25 mm/s** with
diagonal hatching. Orca's coin example had a thin **Z 0.2 mm** first support
layer and a sparse horizontal second layer.

In `--raft` mode, `xmaker_raft.py` rasterizes the existing first-layer footprint. It generates a
wide hatch on the bed, a diagonal support hatch above it, shifts later layers
up by the increase in first-layer height, and retains the later Orca interface
and model toolpaths. It also delays full fan speed until after the second
raft layer. The shell script preserves the later nozzle and bed temperature
commands. Adjacent bed strokes are connected into one continuous extruded
path where the connector stays inside the original raft footprint; a gap or
hole triggers a retract and travel instead.

The raft mode updates the filament and volume estimates in the Xcode header.
The time estimate is inherited from Orca and may be inaccurate after the raft
is replaced.

These are **native-style** paths derived from the stock files, not a byte-for-
byte copy of the X-PRINT slicer's geometry. Review the first two layers on
the printer before letting a full print continue. Printer behavior has not
been physically verified in this repository.

## Verify the converter

```sh
python3 -m unittest discover -s tests -v
```

The tests use a stock X-MAKER example, the earlier coin file, and a distinct
model with thousands of short curved first-layer segments.
