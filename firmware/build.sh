#!/bin/bash
# Compiles the firmware for the Seeed XIAO nRF52840 Sense. No sudo: tools go to firmware/.tool (about 1.3 GB). Result: firmware/out/build and firmware/out/size.txt.
# COMPILED, NOT RUN. Nobody has loaded this onto a board.
set -e
cd "$(dirname "$0")"
VER=1.6.1; SUM=dfc19ec8da960ac5ab8b527a8964ce1ba9252b29bf025971c496efc3294f24c4; CORE=Seeeduino:nrf52@1.1.13
T=$PWD/.tool; mkdir -p "$T/dl" "$T/cli" "$T/bin" out
if [ ! -x "$T/cli/arduino-cli" ]; then
    f=$T/dl/arduino-cli_${VER}_Linux_64bit.tar.gz
    curl -fsSL -o "$f" "https://github.com/arduino/arduino-cli/releases/download/v$VER/$(basename "$f")"
    echo "$SUM  $f" | sha256sum -c -
    tar -xzf "$f" -C "$T/cli" arduino-cli
fi
cat > "$T/cli/arduino-cli.yaml" <<Y
board_manager:
  additional_urls: ["https://files.seeedstudio.com/arduino/package_seeeduino_boards_index.json"]
directories: {data: "$T/data", downloads: "$T/dl/staging", user: "$T/user"}
metrics: {enabled: false}
updater: {enable_notification: false}
Y
A="$T/cli/arduino-cli --config-file $T/cli/arduino-cli.yaml"
[ -d "$T/data/packages/Seeeduino/hardware/nrf52/1.1.13" ] || { $A core update-index; $A core install "$CORE"; }   # checks the SHA-256 in Seeed's index
# The board package wants adafruit-nrfutil to pack the upload file.
UV=$(command -v uv || echo "$HOME/.local/bin/uv")
[ -x "$T/bin/adafruit-nrfutil" ] || UV_TOOL_DIR=$T/uvtools UV_TOOL_BIN_DIR=$T/bin "$UV" tool install -q adafruit-nrfutil==0.5.3.post16
export PATH=$T/bin:$PATH
V=$T/data/packages/Seeeduino/hardware/nrf52/1.1.13/variants
ln -sf "$(command -v python3)" "$T/bin/python"          # its last build step calls 'python'
$A compile --fqbn Seeeduino:nrf52:xiaonRF52840Sense --library core --build-path "$PWD/out/build" --warnings all \
    --build-property "build.variant.path=$PWD/variant" --build-property "compiler.cpp.extra_flags=-I$V" --build-property "compiler.c.extra_flags=-I$V" boot_recorder 2>&1 | tee out/build.log | grep -E "firmware/(core|boot_recorder)|rror|Sketch uses|Global var" || true
B=$T/data/packages/Seeeduino/tools/arm-none-eabi-gcc/9-2019q4/bin/arm-none-eabi
E=out/build/boot_recorder.ino.elf; [ -f "$E" ]
{ echo "compiled, not run: $(date -u +%F), $CORE, $("$B-gcc" -dumpversion)"; "$B-size" "$E"; } | tee out/size.txt
# P0.14 must be driven low by our start-up code; the package's version, which drives it high, must be gone.
"$B-objdump" -d --no-show-raw-insn "$E" | awk '/<_Z11initVariantv>:/{p=1} /^$/{p=0} p' > out/start.txt
"$B-objdump" -d "$E" | grep -q "bl.*<_Z11initVariantv>" && grep -q "0x4000\|16384" out/start.txt && ! "$B-nm" "$E" | grep package_initVariant || { echo "P0.14 guard is missing"; exit 1; }
echo "P0.14 guard is in the image"
