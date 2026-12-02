#!/bin/bash
set -euo pipefail

RAFT_MODE=1
if [ "${1:-}" = "--no-raft" ]; then
    RAFT_MODE=0
    shift
fi

if [ $# -lt 1 ] || [ $# -gt 2 ]; then
    echo "Використання: $0 [--no-raft] <input.gcode|input.xcode> [output.xcode]"
    exit 1
fi

IN="$1"
OUT="${2:-$1}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
IMAGE_SOURCE="$SCRIPT_DIR/01 Dual Tone Whistle.xcode"

if [ ! -f "$IN" ]; then
    echo "Помилка: файл не знайдено: $IN"
    exit 1
fi
NATIVE_INPUT=0
if head -n 1 "$IN" | tr -d '\r' | grep -q '^;Generated with IME3D Slicer\.$'; then
    NATIVE_INPUT=1
fi

BASE="$(basename "$OUT" .xcode)"
ID="$(date +%s)"
TMP_HEADER="/tmp/${BASE}_h_${ID}.txt"
TMP_BODY="/tmp/${BASE}_b_${ID}.gcode"
TMP_OUT="/tmp/${BASE}_o_${ID}.xcode"

echo "Аналізую файл... Це може зайняти пару секунд."

coords="$(grep -E '^(G0|G1|K1|W0)( |$)' "$IN" || true)"
if [ -n "$coords" ]; then
    X_MAX=$(echo "$coords" | grep -oE 'X-?[0-9]+(\.[0-9]+)?' | tr -d 'X' | sort -n | tail -n 1 || true)
    X_MIN=$(echo "$coords" | grep -oE 'X-?[0-9]+(\.[0-9]+)?' | tr -d 'X' | sort -n | head -n 1 || true)
    Y_MAX=$(echo "$coords" | grep -oE 'Y-?[0-9]+(\.[0-9]+)?' | tr -d 'Y' | sort -n | tail -n 1 || true)
    Y_MIN=$(echo "$coords" | grep -oE 'Y-?[0-9]+(\.[0-9]+)?' | tr -d 'Y' | sort -n | head -n 1 || true)
    Z_MAX=$(echo "$coords" | grep -oE 'Z-?[0-9]+(\.[0-9]+)?' | tr -d 'Z' | sort -n | tail -n 1 || true)
fi

X_MAX="${X_MAX:-0}"
X_MIN="${X_MIN:-0}"
Y_MAX="${Y_MAX:-0}"
Y_MIN="${Y_MIN:-0}"
Z_MAX="${Z_MAX:-0}"

WIDTH=$(awk -v a="$X_MAX" -v b="$X_MIN" 'BEGIN{d=a-b; if (d<0) d=-d; printf "%d", d}')
DEPTH=$(awk -v a="$Y_MAX" -v b="$Y_MIN" 'BEGIN{d=a-b; if (d<0) d=-d; printf "%d", d}')
HEIGHT=$(awk -v z="$Z_MAX" 'BEGIN{if (z<0) z=0; printf "%d", z}')

RAW_TIME="$(grep -E '; estimated printing time' "$IN" | tail -n 1 || true)"
HOURS=$(echo "$RAW_TIME" | grep -oE '[0-9]+h' | tr -d 'h' || true)
MINS=$(echo "$RAW_TIME" | grep -oE '[0-9]+m' | tr -d 'm' || true)
SECS=$(echo "$RAW_TIME" | grep -oE '[0-9]+s' | tr -d 's' || true)
HOURS="${HOURS:-0}"
MINS="${MINS:-0}"
SECS="${SECS:-0}"
TOTAL_SECS=$((HOURS * 3600 + MINS * 60 + SECS))

if [ "$TOTAL_SECS" -le 0 ]; then
    TOTAL_SECS="$(grep -Eo '^;TIME:[0-9]+' "$IN" | tail -n 1 | cut -d: -f2 || true)"
    TOTAL_SECS="${TOTAL_SECS:-0}"
fi

LEN_RAW=$(grep '; filament used \[mm\]' "$IN" | tail -n 1 | awk -F'=' '{print $2}' | xargs || true)
if [ -z "$LEN_RAW" ]; then
    LEN_RAW=$(grep -Eo '^;Filament used:[0-9]+' "$IN" | head -n 1 | cut -d: -f2 || true)
fi
LEN_RAW="${LEN_RAW:-0}"
LEN_USED=$(awk -v x="$LEN_RAW" 'BEGIN{if (x<0) x=0; printf "%.0f", x}')
VOL_USED=$(awk -v x="$LEN_RAW" 'BEGIN{if (x<0) x=0; printf "%d", x*2.405}')
if grep -q '^;Volume used:[0-9]' "$IN"; then
    VOL_USED=$(grep -Eo '^;Volume used:[0-9]+' "$IN" | head -n 1 | cut -d: -f2)
fi
WEIGHT=$(awk -v v="$VOL_USED" 'BEGIN{w=v*1.25/1000; if (w<1) w=1; printf "%d", w}')

LAYER_COUNT="$(grep -Eo '^;LAYER_COUNT:[0-9]+' "$IN" | tail -n 1 | cut -d: -f2 || true)"
if [ -z "${LAYER_COUNT:-}" ]; then
    LAYER_COUNT="$(grep -Eo '; total layer number[[:space:]]*[:=][[:space:]]*[0-9]+' "$IN" | tail -n 1 | grep -Eo '[0-9]+' || true)"
fi
if [ -z "${LAYER_COUNT:-}" ] || [ "$LAYER_COUNT" -le 0 ]; then
    LAYER_COUNT="$(grep -c '^;LAYER_CHANGE' "$IN" || true)"
fi
LAYER_COUNT="${LAYER_COUNT:-0}"

SEED="00000041"
IMG1="$(grep -m 1 '^;iVBOR' "$IMAGE_SOURCE" || true)"
IMG2="$(grep '^;iVBOR' "$IMAGE_SOURCE" | sed -n '2p' || true)"
if [ -z "${IMG1:-}" ] || [ -z "${IMG2:-}" ]; then
    IMG1=';iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAACX0lEQVR4nO2Xv0vDQBSHv6SptS2YSmsVpYpLpS6C6CKI6OKig6ODkyA66uLk6ODSwaWDf4IOLmKn0qX6HygpSmsLpU3SXO98vV6u9y7n8n7hB8eR3L3P73uX964YI8YYY4xp9YmH68S693Yid0p6n/fPz9Y76C6T6ALpAunXz89U3D9eK6U907iP9L678G76M5I7X+j2W7B66O5p6R0fSrr3H6mC6IKuB9IeP0p9C6SLoAukC6RdfKUK0gXSBdIF0i++UoRoA+kC6QLpF18pQrSBdIF0gfSLrxQh2kC6QLpA+sVXiRAtkB6QHvXzcxWvUoRoA+kC6QLpF18lQrRAekB6tH/768e7VYoQbSBdIF0g/eKrRIgWSA9Ij97Yv4uK+8RXiRAtkB6QHm0M76NOfDAnvlyEaIH0gPSon57OqXm7688Nn8yXixAtkB6QHvXW5m0S109P56ReP7yP8O18uQjRAukB6dGGWpuS'
    IMG2=';iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAAsTAAALEwEAmpwYAAAAB3RJTUUH5gMREh07C1S9pAAAAB1pVFh0Q29tbWVudAAAAAAAQ3JlYXRlZCB3aXRoIEdJTVBkclYhAAAAnElEQVRYw+2VwQ7AIAhD7f//cm96MJOyAs6cl8Y0HmsLpS0i8vInInI6An99NoD7vYvIs7M3E6vO3m6S1dm7S7I6+7iS7u7+XmS3+3uR3+7fS777f9f3Xl9v/v39v/r39//u39//u39//u39//u39//u39//u39//u39//u39//u39//u39//u39//u39//u7/G8D93r0fL2M78wA8AAAAAElFTkSuQmCC'
fi

{
    echo ";Generated with IME3D Slicer."
    echo ";FLAVOR:Marlin"
    echo ";Layer height: 0.18"
    echo
    echo ";Start Of Image"
    echo "$IMG1"
    echo "$IMG2"
    echo
    echo ";PRINTER:X-MAKER"
    echo ";Filament type:X-MAKER PLA(1.75mm)"
    echo ";ESMode:true"
    echo ";VIDEO_MODE:1"
    echo ";SEED:$SEED"
    echo ";TIME:$TOTAL_SECS"
    echo ";Filament used:$LEN_USED"
    echo ";Volume used:$VOL_USED"
    echo ";WEIGHT:$WEIGHT"
    echo ";WIDTH:$WIDTH"
    echo ";DEPTH:$DEPTH"
    echo ";HEIGHT:$HEIGHT"
    echo ";End of header                                               "
    echo
    echo "T0"
} > "$TMP_HEADER"

# Відкидаємо вже існуючий x-maker заголовок, якщо він є.
awk '
BEGIN { skip = 0 }
NR == 1 && $0 ~ /^;Generated with IME3D Slicer\./ { skip = 1 }
skip == 1 && $0 ~ /^;End of header/ { skip = 2; next }
skip == 1 { next }
skip == 2 && $0 ~ /^T0$/ { next }
{ print }
' "$IN" > "$TMP_BODY"

# Якщо є Orca EXECUTABLE_BLOCK, беремо тільки його.
if grep -q '^; EXECUTABLE_BLOCK_START' "$TMP_BODY"; then
    awk '
    /^; EXECUTABLE_BLOCK_START/ { in_exec = 1; next }
    /^; EXECUTABLE_BLOCK_END/ { in_exec = 0; exit }
    in_exec == 1 { print }
    ' "$TMP_BODY" > "${TMP_BODY}.exec"
    mv "${TMP_BODY}.exec" "$TMP_BODY"
fi

# Нормалізуємо тимчасове тіло до LF без CR для стабільних regex/awk.
tr -d '\r' < "$TMP_BODY" > "${TMP_BODY}.lf"
mv "${TMP_BODY}.lf" "$TMP_BODY"

# Прибираємо службові блоки Orca та лінії з Unicode.
awk '
/^; *(HEADER_BLOCK_START|HEADER_BLOCK_END|EXECUTABLE_BLOCK_START|EXECUTABLE_BLOCK_END|CONFIG_BLOCK_START|CONFIG_BLOCK_END)/ { next }
/^; generated by OrcaSlicer/ { next }
{ print }
' "$TMP_BODY" > "${TMP_BODY}.clean1"
mv "${TMP_BODY}.clean1" "$TMP_BODY"

# Залишаємо тільки ASCII (щоб прошивка не падала на кирилиці/UTF-8).
LC_ALL=C tr -cd '\11\12\15\40-\176' < "$TMP_BODY" > "${TMP_BODY}.ascii"
mv "${TMP_BODY}.ascii" "$TMP_BODY"

# Конвертація до більш "native" стилю X-MAKER.
sed -E \
    -e 's/^G1([[:space:]]|$)/K1\1/' \
    -e 's/^G0([[:space:]]|$)/W0\1/' \
    -e 's/^G10[[:space:]]+S([0-9]{3})([[:space:]]|$)/M104 S\1\2/' \
    -e 's/^W1([[:space:]]|$)/G28\1/' \
    -e 's/^M831([[:space:]]|$)/G92 E0\1/' \
    -e '/^M73[[:space:]]/d' \
    -e '/^;Generated with IME3D Slicer\.$/d' \
    -e '/^;FLAVOR:Marlin$/d' \
    "$TMP_BODY" > "${TMP_BODY}.converted"
mv "${TMP_BODY}.converted" "$TMP_BODY"

# Прибираємо inline-коментарі в рядках команд (можуть ламати парсер на принтері).
sed -E '/^[[:space:]]*;/! s/[[:space:]]*;.*$//' "$TMP_BODY" > "${TMP_BODY}.nocomment"
mv "${TMP_BODY}.nocomment" "$TMP_BODY"

# Прибираємо зайві службові рядки в тілі, які вже є в шапці.
awk '
/^;Generated with IME3D Slicer\.$/ { next }
/^;FLAVOR:Marlin$/ { next }
/^T0$/ { next }
{ print }
' "$TMP_BODY" > "${TMP_BODY}.dedup"
mv "${TMP_BODY}.dedup" "$TMP_BODY"

# Прибираємо зайві порожні рядки.
awk 'NF || prev_blank==0 { print } { prev_blank=(NF==0) }' "$TMP_BODY" > "${TMP_BODY}.squeezed"
mv "${TMP_BODY}.squeezed" "$TMP_BODY"
awk 'BEGIN { leading = 1 } leading && NF == 0 { next } { leading = 0; print }' \
    "$TMP_BODY" > "${TMP_BODY}.trimmed"
mv "${TMP_BODY}.trimmed" "$TMP_BODY"

# Orca can provide M140 without a blocking bed wait. Add M190 using the
# temperature selected by Orca, before the first purge/extrusion move.
# Existing X-MAKER files (including stock examples) keep their startup intact.
if [ "$NATIVE_INPUT" -eq 0 ]; then
    python3 - "$TMP_BODY" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
lines = path.read_text().splitlines()
first_layer = next((i for i, line in enumerate(lines)
                    if line == ";LAYER_CHANGE" or line.startswith(";LAYER:")),
                   len(lines))
startup = lines[:first_layer]
if not any(re.match(r"^M190(?:\s|$)", line) for line in startup):
    targets = []
    for i, line in enumerate(startup):
        match = re.fullmatch(r"M140 S(\d+(?:\.\d+)?)", line)
        if match and float(match.group(1)) > 0:
            targets.append((i, match.group(1)))
    if not targets:
        raise ValueError("Orca startup has no M140 bed target for M190")
    position = max(i for i, line in enumerate(startup)
                   if line.startswith(("M140 ", "M109 ", "G28")))
    first_extrusion = next((i for i, line in enumerate(startup)
                            if re.match(r"^(?:K1|G1)\s", line)
                            and re.search(r"(?:^|\s)E-?\d", line)), first_layer)
    if position >= first_extrusion:
        raise ValueError("cannot place M190 before Orca's first extrusion")
    lines.insert(position + 1, f"M190 S{targets[-1][1]}")
    path.write_text("\n".join(lines) + "\n")
PY
fi

if [ "$LAYER_COUNT" -gt 0 ] && ! grep -q '^;LAYER_COUNT:' "$TMP_BODY"; then
    awk -v lc="$LAYER_COUNT" '
    BEGIN { inserted = 0 }
    {
        print
        if (!inserted && ($0 ~ /^K1 .*E-6\.5.*F2100/ || $0 ~ /^K1 .*F2100.*E-6\.5/)) {
            print ";LAYER_COUNT:" lc
            inserted = 1
        }
    }' "$TMP_BODY" > "${TMP_BODY}.layered"
    mv "${TMP_BODY}.layered" "$TMP_BODY"
fi

# Принтер перевіряє цілісність по останньому маркеру.
# Гарантуємо, що фінальний рядок тіла: ;End of Gcode
sed -E '/^;End of Gcode[[:space:]]*$/d' "$TMP_BODY" > "${TMP_BODY}.nomarker"
mv "${TMP_BODY}.nomarker" "$TMP_BODY"
echo ";End of Gcode" >> "$TMP_BODY"

cat "$TMP_HEADER" "$TMP_BODY" > "$TMP_OUT"

if [ "$RAFT_MODE" -eq 1 ]; then
    # Orca passes only the script path and file name; raft conversion is the default.
    python3 "$SCRIPT_DIR/xmaker_raft.py" "$TMP_OUT"
fi

# X-MAKER краще читає CRLF.
perl -pe 's/\r?\n/\r\n/g' "$TMP_OUT" > "$OUT"

rm -f "$TMP_HEADER" "$TMP_BODY" "$TMP_OUT"
echo "Готово! Файл підготовлено для X-Maker: $OUT"
