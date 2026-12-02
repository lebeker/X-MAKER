# X-MAKER raft converter

This project prepares OrcaSlicer G-code/Xcode for the AOSEED X-MAKER. The shell
script wraps the print in the X-MAKER header and converts motion commands.
Raft replacement runs by default when the input contains an Orca raft. It has
been checked against working files but has not been validated on the printer.

## Use

Python 3 and Bash are required. No Python packages are needed.

```sh
./orka-x-maker-fix.sh input.gcode output.xcode
# In OrcaSlicer, enter only the full path to orka-x-maker-fix.sh as the post-processing script.
# For a diagnostic conversion without raft replacement:
./orka-x-maker-fix.sh --no-raft input.gcode output-without-raft.xcode
```

The input can also be an existing `.xcode` file. The output ends with
`;End of Gcode`, retains the `;LAYER_COUNT` marker expected by X-MAKER, and
uses CRLF line endings. The raft converter copies every byte before the first
layer from the shell converter's output, changing only the filament and volume
estimates and the first-layer bed target/wait. This preserves the image, its
unusual line ending, the other header fields, blank lines, and startup moves
without special cases. It keeps `T0`
adjacent to the first body line. The converter builds the
raft footprint from all extruded paths in Orca's first support layer, including
curved paths. It
stops with an error if that footprint cannot be rasterized or covered safely.
Prints without an Orca raft are left unchanged by the Python step.

## What changes

The stock X-MAKER examples use approximately **0.266 mm of 1.75 mm filament
per mm of path** at **Z 0.4 mm**, **10 mm/s** on the first raft layer. Their
second raft layer uses approximately **0.0998 mm/mm** at **25 mm/s** with
diagonal hatching. Orca's coin example had a thin **Z 0.2 mm** first support
layer and a sparse horizontal second layer.

By default, `xmaker_raft.py` rasterizes the existing first-layer footprint. It generates a
wide hatch on the bed, a diagonal support hatch above it, shifts later layers
up by the increase in first-layer height, and retains the later Orca interface
and model toolpaths. It also delays full fan speed until after the second
raft layer. The shell script preserves the later nozzle and bed temperature
commands. Adjacent bed strokes are connected into one continuous extruded
path where the connector stays inside the original raft footprint; a gap or
hole triggers a retract and travel instead.

Raft replacement updates the filament and volume estimates in the Xcode header.
The time estimate is inherited from Orca and may be inaccurate after the raft
is replaced.

For a PLA raft, the converter sets the startup `M140` and `M190` commands to
50 °C, matching the coin file that moved and the bed target in the two stock
X-MAKER examples. Orca's later bed command remains unchanged (55 °C in the
coin profile). This overrides Orca's 60 °C first-layer bed target. It makes the
startup wait reachable at the same target as the verified moving file; physical
printing and adhesion still need printer validation.

In both the earlier moving `c2.xcode` and the reported motionless `CCoin.xcode`,
startup runs `G28`, heats the nozzle, then executes `M190 S60` before the purge
line and raft. The printer can display a running job and advance its progress
bar during heat-up; that display does not establish that the purge or raft
commands have run. At a bed temperature below 60 °C, `M190 S60` should still
be waiting. The movement seen only after pressing Stop is a separate event and
does not establish that the raft was executed. This file analysis cannot
determine what happened after the bed would have reached 60 °C.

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
