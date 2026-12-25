#!/bin/bash
# Build the firmware and put it on a connected ESP32.
#   ./flash.sh           build, flash, then show the board's log (Ctrl+] to quit)
#   ./flash.sh build     build only
#   ./flash.sh wifi      build, then update online boards of this type over Wi-Fi (app must be running)
#   ./flash.sh PORT      use a specific port, e.g. /dev/cu.usbserial-0001
#   ./flash.sh check [PORT]   read the security settings and back up a product's original software
# Choose the hardware with BOARD, a folder name in firmware/boards/ (default: devkit-esp32):
#   BOARD=shelly-1-mini-gen3 ./flash.sh build
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
board="${BOARD:-devkit-esp32}"
if [[ ! "$board" =~ ^[a-z0-9-]+$ ]] || [ ! -f "$here/firmware/boards/$board/bsp.c" ]; then
  echo "Unknown board '$board'. Choose one of:"
  for f in "$here"/firmware/boards/*/bsp.c; do echo "  $(basename "$(dirname "$f")")"; done
  exit 1
fi
mode="flash"
case "${1:-}" in build|wifi|check) mode="$1"; shift;; esac
# ESP-IDF can't handle spaces in folder paths, so it lives in a disk image on this
# drive, which mounts at a path without spaces. The build happens there too.
image="$here/esp-tools.sparsebundle"
tools=/Volumes/esp-tools
if [ ! -d "$tools/esp-idf" ]; then
  [ -d "$image" ] || { echo "Missing $image"; exit 1; }
  hdiutil attach "$image" -nobrowse -quiet
fi
idf="$tools/esp-idf"
work="$tools/build-$board"
export IDF_PATH="$idf" IDF_TOOLS_PATH="$tools/espressif"

[ -f "$idf/export.sh" ] || { echo "ESP-IDF not found at $idf"; exit 1; }
if [ ! -f "$here/firmware/main/secrets.h" ]; then
  echo "First create your Wi-Fi settings:"
  echo "  cp firmware/main/secrets.example.h firmware/main/secrets.h"
  echo "then edit firmware/main/secrets.h."
  exit 1
fi

key="$here/firmware/main/ota_key.h"
if [ ! -f "$key" ]; then   # lets the app control the boards; both boards and app must share it
  (umask 077; printf '#pragma once\n#define OTA_KEY "%s"\n' "$(openssl rand -hex 32)" > "$key")
fi

port=""
if [ "$mode" = "flash" ] || [ "$mode" = "check" ]; then
  port="${1:-}"
  if [ -z "$port" ]; then
    shopt -s nullglob
    ports=(/dev/cu.usbserial* /dev/cu.wchusbserial* /dev/cu.SLAB_USBtoUART* /dev/cu.usbmodem*)
    if [ ${#ports[@]} -eq 0 ]; then
      echo "No board found. Check that the USB cable carries data, not just power."
      echo "If it does, the board's CP210x or CH340 USB driver may be missing."
      exit 1
    elif [ ${#ports[@]} -gt 1 ]; then
      echo "More than one serial port found. Run ./flash.sh with one of these:"
      printf '  %s\n' "${ports[@]}"
      exit 1
    fi
    port="${ports[0]}"
  fi
fi

export PATH="/opt/homebrew/bin:$PATH"
# shellcheck disable=SC1091
. "$idf/export.sh" >/dev/null

# Finished products carry a warning file: back up each one before replacing its software.
warning="$here/firmware/boards/$board/BEFORE_FLASHING.txt"
backups="$here/data/backups"
if [ "$mode" = "check" ] || { [ "$mode" = "flash" ] && [ -f "$warning" ]; }; then
  [ -f "$warning" ] && cat "$warning"
  mac="$(esptool.py -p "$port" --no-stub --after no_reset read_mac | awk '/^MAC:/ {gsub(":", "", $2); mac = $2} END {print mac}')" || true
  [ -n "$mac" ] || { echo "Couldn't read the device. Is it in download mode?"; exit 1; }
  backup="$backups/$board-$mac.bin"
fi
if [ "$mode" = "check" ]; then
  (umask 077; mkdir -p "$backups")   # a backup can contain your Wi-Fi password
  fuses="$(espefuse.py -p "$port" --before no_reset summary)"
  echo "$fuses"
  if [ -e "$backup" ]; then echo "Already backed up: $backup"; exit 0; fi
  esptool.py -p "$port" -b 460800 --before no_reset --after no_reset read_flash 0 ALL "$backup.part"
  mv "$backup.part" "$backup"
  echo "Backup: $backup"
  echo "Before flashing, check above that SECURE_BOOT_EN is False and SPI_BOOT_CRYPT_CNT is Disable."
  echo "Otherwise this device won't run our firmware, or the backup can't simply be restored."
  exit 0
fi
if [ "$mode" = "flash" ] && [ -f "$warning" ]; then
  [ -f "$backup" ] || { echo "No backup of this device yet. Run: BOARD=$board ./flash.sh check"; exit 1; }
  read -r -p "To replace its software, type the board name ($board): " answer
  [ "$answer" = "$board" ] || { echo "Cancelled."; exit 1; }
fi

mkdir -p "$work"
chmod 700 "$work"   # the copy contains your Wi-Fi password
# Saved settings would otherwise hide changes to the defaults.
for f in "$here/firmware/sdkconfig.defaults" "$here/firmware/boards/$board/sdkconfig.defaults"; do
  if [ "$f" -nt "$work/sdkconfig" ]; then rm -f "$work/sdkconfig"; fi
done
rsync -a --delete --exclude build --exclude sdkconfig "$here/firmware/" "$work/"
cd "$work"
if [ -z "$port" ]; then idf.py -DBOARD="$board" build; else idf.py -DBOARD="$board" -p "$port" build flash monitor; fi
if [ "$mode" = "wifi" ]; then cd "$here"; /usr/bin/python3 -m app.remote update "$work/build/motion-$board.bin"; fi
