# X-MAKER raft converter

This project prepares OrcaSlicer G-code/Xcode for the AOSEED X-MAKER. The shell
script wraps the print in the X-MAKER header and converts motion commands.
Raft replacement runs by default when the input contains five separate Orca
raft layers. The first two converted layers have printed firmly on the user’s
printer; the revised release surface has not yet been physically verified.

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
estimates. This preserves the image, its unusual line ending, the other header
fields, blank lines, and startup moves without special cases. It keeps `T0`
adjacent to the first body line. The converter builds the raft footprint from
all extruded paths in Orca's first support layer, including curved paths. It
stops with an error if that footprint cannot be rasterized or covered safely.
Prints without five dedicated Orca raft layers are left unchanged by the Python
step, including files where support and model walls share a layer.

## What changes

The stock X-MAKER examples use approximately **0.266 mm of 1.75 mm filament
per mm of path** at **Z 0.4 mm**, **10 mm/s** on the first raft layer. Their
second raft layer uses approximately **0.0998 mm/mm** at **25 mm/s** with
diagonal hatching. The two stock top interface layers are at **Z 0.92 mm** and
**Z 1.14 mm**, with approximately **0.594 mm** line spacing, **0.04573 mm/mm**
flow, and **40 mm/s** speed. The first model layer prints at **Z 1.67 mm**,
leaving a **0.53 mm** release gap above the raft. Orca's coin example had a
thin **Z 0.2 mm** first support layer and three sparse upper interface layers.

By default, `xmaker_raft.py` rasterizes the first-layer raft footprint and
generates four layers using the stock pattern: broad bed-contact lines,
diagonal support, and two dense crossing interface layers. It removes Orca's
three thin upper layers and shifts the model to the stock release height. The
later model's XY, extrusion, and feed commands remain unchanged. When the input
already has a converted two-layer base, as in `aaa.xcode`, those two physically
tested layers are copied byte for byte and only the upper surface is rebuilt.
The shell script preserves Orca's nozzle and bed temperatures. Adjacent bed
strokes are connected where the footprint is continuous; a gap or hole triggers
a retract and travel instead.

Raft replacement updates the filament and volume estimates in the Xcode header.
The time estimate is inherited from Orca and may be inaccurate after the raft
is replaced.

The converter preserves Orca's selected bed temperature. If a non-X-MAKER
input has a startup `M140 S...` but no `M190`, the shell script adds an
`M190 S...` wait with that same target before purge/extrusion. An existing
`M190` is preserved. The raft conversion does not change either temperature.

The printer displayed “printing” and started its timer before the bed reached
60 °C. In the later `aaa.xcode` run, Pause followed by Proceed after the bed
reached 60 °C started the purge line, and the converted base printed firmly.
The files do not establish which part of the printer's heat-up or job-state
handling caused this behavior; changing the header without evidence would risk
breaking the working print sequence.

These are **native-style** paths derived from the stock files, not a byte-for-
byte copy of the X-PRINT slicer's geometry. The dense interface and release
gap need a physical check for bottom-surface quality and removability.

## Verify the converter

```sh
python3 -m unittest discover -s tests -v
```

The tests use stock X-MAKER examples, the earlier coin file, and a mixed
support/model file that must not have its model walls removed.
