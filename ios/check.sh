#!/bin/bash
# What can be checked on Linux: the tests of EdgeholdCore, the byte comparison with Python, and a type check of the app against empty stubs.
# Needs `swift` on the PATH. It proves nothing about iOS itself: only Xcode on a Mac can compile the app.
set -eo pipefail
cd "$(dirname "$0")"; B=$PWD/build; mkdir -p $B/stubs
swift test --package-path EdgeholdCore --scratch-path $B/spm 2>&1 | grep -E 'error|failed|Executed' | tail -12
T=$B/spm/debug/skrtool; $T copy ../fixtures/linked_turns.skr $B/copy.skr; cmp $B/copy.skr ../fixtures/linked_turns.skr && echo "written by Swift, same bytes as Python"
S="swiftc -swift-version 5 -I $B/stubs -I $(dirname $(find $B/spm/ -name EdgeholdCore.swiftmodule | head -1))"
for m in CoreBluetooth CoreLocation CoreMotion UIKit Combine WebKit; do $S -parse-as-library -emit-module -module-name $m -o $B/stubs/$m.swiftmodule stubs/$m/m.swift; done
$S -typecheck -parse-as-library $(ls App/*.swift | grep -vE 'EdgeholdApp|BandScreen|BandStore') stubs/BandStore.swift && echo "app type-checks against the stubs, except the SwiftUI screens and the Keychain"
swiftc -frontend -parse App/EdgeholdApp.swift App/BandScreen.swift App/BandStore.swift && echo "EdgeholdApp, BandScreen, BandStore: syntax only"
python3 -I test_band_key.py
