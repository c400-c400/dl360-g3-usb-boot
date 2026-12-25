# Reproducing USB Boot in the HP ProLiant DL360 G3 P31 BIOS

[Русский](REPRODUCE.md) · **English** · [Project overview](../README.en.md)

**Goal** — build a verifiable firmware image with a dedicated `USB Storage` entry from the USB Boot 0.2.4 source tree and your own copy of the factory P31 ROM. This guide gives an engineer or an AI assistant enough information to reproduce the build independently.

Follow the steps in order. Everything up to the hardware checks runs locally. The build ends with verified files. Flashing a particular server requires separate authorization from its owner.

## 1. Choose the output

| Image | Contents | Purpose |
| --- | --- | --- |
| `usb.rom` | USB Boot, IPL registration, A20 check, factory date | Base build with standard over-current reporting |
| `nocp.rom` | NOCP patch for the specific OHCI controller | Isolated controller test |
| `combined.rom` | USB Boot and NOCP, factory date | Reproduce the code used on the test server |
| `r8.rom` | `combined.rom` with two updated identification fields | Byte-for-byte reproduction of the flashed `P31 USB Boot 0.2.4 r8` firmware |

**All four builds preserve the factory splash screen, video code and PXE.** I tested a custom image in intermediate builds. Start with the unmodified ROM and keep the original graphics for r8.

The project version is **0.2.4**. The bottom line of the menu reads `Version 0.24     Created by C400`. This is the on-screen format. The lab build displays `P31 USB Boot 0.2.4 r8` during POST.

## 2. Required inputs

1. **USB Boot source tree** in a separate directory. The reference snapshot is Git commit `73327b1259bc24eb05e1d455cc579a8ce2ff7773`. You need `Makefile`, `src/`, `tools/image.py`, `tests/` and `patches/p31/`. Without Git, identify the version from the source and verify the checksum of the compiled loader.
2. **Original system ROM** for the HP ProLiant DL360 G3, P31 family, dated `03/03/2005`. The uncompressed image must be exactly 1,048,576 bytes. SMBIOS reports 2 MiB on the test server. One ROM bank occupies 1 MiB.
3. **Patch sources and scripts** from this repository. The USB Boot tree also contains the three patch files in `patches/p31/`. The main build can use them directly. Section 7 includes equivalent standalone Python code for labeling r8 and checking its SHA-256 digest.
4. **Build environment** with Linux, GCC targeting 32-bit x86, GNU Binutils, Make and Python 3. I built the reference image on Gentoo with GCC 16.2.1, target `i686-pc-linux-gnu` and Binutils 2.47. I used Unicorn 2.1.4 to test code in memory. Testing the standalone loader in a virtual machine requires an x86 emulator with QMP and a test BIOS.

HP ROMPaq 4.20M handles unpacking and repacking the archive. With a verified `P31.ROM`, Linux and the source files are sufficient to produce a new raw image. Obtain the vendor files separately.

### Directories and variables

The examples use Bash. Substitute your own paths for the four variables. Build in a clean copy of the source tree. Use a new output directory outside that tree.

```bash
set -euo pipefail
export LC_ALL=C
USB=/work/usb-boot
GUIDE=/work/dl360-g3-usb-boot
STOCK=/work/original/P31.ROM
OUT=/work/p31-r8
mkdir -m 700 "$OUT"
cd "$USB"
gcc -dumpmachine
gcc -dumpfullversion
ld --version | head -n 1
```

`GUIDE` points to the repository containing this document, the patches, `tools/mark-r8.py` and the verification scripts. With only the USB Boot source tree, set `PATCH="$USB/patches/p31"` and use the standalone code in section 7. With the full set of files, use `PATCH="$GUIDE/patches/p31"`.

## 3. Obtain the factory image

I used HP SoftPaq `SP30091`, which contains `CPQP3101.A63`. The Linux update component `cp005348.scexe` contained the same version. Both archives matched byte for byte. The package release date differs from the BIOS date. The date that matters for this patch is **03/03/2005** inside P31.

These checksums identify the files used for this project. The release description is available in the [SoftPaq SP30091 archive](https://ftp.zx.net.nz/pub/archive/ftp.compaq.com/pub/softpaq/sp30001-30500/sp30091.txt).

| File | SHA-256 |
| --- | --- |
| `sp30091.exe` | `90cedc62a13f731f72d530cdb9000b9bd718253a14c10b1f26d0913d2bfc63b7` |
| `CPQP3101.A63`, original | `dc4d58b1fe46a86eca0b6c1dabdab4a40374cc8d47d56102706a7cf23d89d68d` |
| `ROMPAQ.EXE` 4.20M | `db53d35a44c9e5239a445fbeb5c2ace60df1629863e96caaa4541418d938ff2a` |
| `cp005348.scexe` | `ad0bcc851939dc4f02c7c8ca224708644127b14994e4f6a3718380bb42d6d9ff` |
| `P31.ROM`, original | `f6c72a160a423976a85f36cae7879b0e8e9a9803f1a3f699a6ad7c7023c8bc8b` |

If you have only the archive, place a copy and `ROMPAQ.EXE` in a separate directory. Run these commands in an isolated DOS environment.

```dos
ROMPAQ.EXE /V CPQP3101.A63
ROMPAQ.EXE /D CPQP3101.A63 P31.ROM
```

Check the size and SHA-256 digest. Keep the factory image separate from the build outputs.

```bash
test "$(wc -c < "$STOCK")" -eq 1048576
printf '%s  %s\n' f6c72a160a423976a85f36cae7879b0e8e9a9803f1a3f699a6ad7c7023c8bc8b "$STOCK" | sha256sum -c -
```

**Stop if either check fails.** Even another P31 release may have different code addresses and data. Keep the expected hash in the script and treat these offsets as specific to this board and firmware.

## 4. Build USB Boot

The P31 BIOS uses `build/loader-ipl.bin`. It has a 16-bit entry point, saves the caller's context and returns via `retf`. The separate `usb-boot.lnx` format is for launching from GRUB.

```bash
cd "$USB"
make -j2 test
make -j2 build/bench.bin
wc -c build/loader.bin build/universal/loader.bin build/loader-ipl.bin
grep -E 'image_end =|bss_end =' build/loader-ipl.map
sha256sum build/loader-ipl.bin
```

`make test` checks the image formats and creates test disks. The separate `tests/usb_vm.py` script exercises USB in a virtual machine.

| Build | Code size | Purpose |
| --- | ---: | --- |
| `build/loader.bin` | 14,579 bytes | Standalone OHCI |
| `build/universal/loader.bin` | 18,099 bytes | OHCI, UHCI, EHCI |
| `build/loader-ipl.bin` | 14,595 bytes | OHCI for P31 |
| `build/loader-ipl.map` | Linker map | `image_end = 0x3903`, `bss_end = 0xBE00` |

Reference SHA-256 for `loader-ipl.bin` is `526d552a7c569e78d16e98fe244900f127be2b87e33e474477deeb325ab95308`.

In the compact build, BSS must end below `0xC000`. If the linker reports `insufficient space for the resident stack`, check `-Oz`, `-fno-inline-functions-called-once`, `-mpreferred-stack-boundary=2` and the placement of `.bss.sector`. In r8, temporary USB descriptors use the first 512 bytes of the read window. The loader reads the boot sector again after selection. This preserves the stack reserve and the 32 KiB window. If the hash differs, check the tool versions and source revision. Keep the size check in `src/layout.ld`.

### Source layout

| Files | Responsibility |
| --- | --- |
| `src/entry.S`, `src/e820.S` | x86 mode transitions, relocation, E820 checks, BIOS handlers, return from IPL |
| `src/host.c`, `src/ohci.c`, `src/uhci.c`, `src/ehci.c` | PCI discovery, controller selection, transfer scheduling, port control |
| `src/usb.c` | Devices, hubs, interfaces, manufacturer and model strings |
| `src/storage.c` | USB Mass Storage, SCSI commands, read cache, tuning, `INT 13h` |
| `src/keyboard.c` | HID to BIOS key translation and `INT 16h` |
| `src/main.c` | Menu, selection, timer, booting the selected drive |
| `src/ram.S` | Header for the standalone build launched through `linux16` |

## 5. How the P31 patch works

### ROM layout

Offsets are relative to the beginning of the unpacked file. The end of each range is inclusive. Addresses in the form `F000:xxxx` refer to the executable copy of the BIOS in memory.

| ROM offset | Purpose |
| --- | --- |
| `0xD13C0–0xD14C6` | 263 bytes of USB entry code. Registration at `F000:13C0`, dispatcher at `F000:1400` |
| `0xD14E0–0xD1585` | 166 bytes for the optional, independent NOCP routine |
| `0xD6B52–0xD6B54` | Call to device registration. `E8 36 00` → `E8 6B A8` |
| `0xD6A83–0xD6A87` | Jump to dispatcher. `3D 80 00 75 18` → `E9 7A A9 90 90` |
| `0xD6964–0xD6966` | NOCP only. `E8 C9 06` → `E8 79 AB` |
| `0xE3000–0xE6913` | USB Boot r8 block, 14,612 bytes including the header and padding |
| `0xBB788–0xBB7A2` | Lab identification only. POST string, 27 bytes |
| `0xDFFCA–0xDFFD3` | Lab identification only. Date, 10 bytes in `MM/DD/YYYY` format |

The registration code calls the original PCI handler first. It then checks the entry count and adds a type 4 `USB Storage` entry if the IPL table has room. The dispatcher handles type 4, leaves type `0x80` with the original network path and returns to the BIOS at `F000:6AA0` on failure. The floppy, CD and hard disk paths are handled earlier in the chain.

The USB entry has 288 bytes available up to `F000:14E0`. NOCP has 184 bytes up to `F000:1598`. The maximum block size including the header is `0xC620` (50,720 bytes). In r8, the first 16 bytes contain `UB31`, the length, a checksum and reserved space. The header is followed by `loader-ipl.bin` and one padding byte. The sum of all 16-bit little-endian words must be zero modulo 65,536.

### Why the CD-ROM and USB boot order mattered

P31 could leave A20 disabled when starting the first device. The CD-ROM path begins with a call at `F000:6EB8` that transfers control to `1000:D736`, where the BIOS invokes its A20 enable routine. The earlier USB entry relied on that state to read `0xFFFE3000`. A disabled floppy drive and pressing Esc to cancel PXE had no such effect.

The entry in `patches/p31/usb.S` now follows these steps.

1. Check the amount of conventional memory and enter flat addressing through `F000:1600`.
2. Check whether a temporary write to `0x30000` is mirrored at `0x130000`. Restore the original scratch word immediately.
3. If masking causes the two addresses to alias, exit through `F000:162F` and call `F000:A43F`. Record that the patch enabled A20.
4. Copy the block from `0xFFFE3000` to `0x30000`. Check the signature, length and checksum. Call the code at `3001:0000`.
5. If the loader returns, call `F000:A50E` only if the patch enabled A20. Restore the registers and resume IPL.

The A20 check concerns access to the ROM. USB device discovery begins after the copy. A failure before that point can look like an immediate boot from RAID.

### Resident memory

On the test server, the field at `0040:0013` contains 637 KiB and the EBDA begins at `0x9F400`. Before boot, E820 describes usable memory through `0x9F3FF` and a reserved region starting at `0x9F400`. OHCI needs 64 KiB. Once the handler is installed, the boundary moves to `0x8F400`. The range `0x8F400–0x9FFFF` becomes reserved. If the two original entries differ from the expected map, IPL returns control to the BIOS.

Before handoff, the loader installs `INT 13h` for reads from disk `80h` and `INT 16h` if a USB keyboard is present. It copies the first sector to `0x7C00` and passes the drive number in `DL`. The next loader can read the drive through the BIOS. Test the transition to the operating system's own driver separately.

### Optional NOCP patch

The onboard controller on the test server is at PCI `00:0f.2`, ID `1166:0220`, class and revision `0x0C031005`, BAR0 `0xF5E70000` and OHCI revision `0x10` in the low byte of `HcRevision`. The patch checks these values, MMIO enablement and the four-port configuration. On a match, it sets bit 12 of `HcRhDescriptorA` at offset `+0x48` and preserves all other bits. On a mismatch, the handler passes control to the original routine at `F000:7030`.

**On a different server, start with the USB patch alone.** NOCP disables over-current reporting by the controller. On the test unit the log reported over-current even with the ports empty. Section 11 describes the USB power measurements and keyboard test. These measurements cannot establish the behavior of electrical protection under other loads.

In `src/ohci.c`, the code under `#ifndef USB_IPL` applies to standalone builds. It enables NOCP for the four-port `1166:0220` controller. The `USB_IPL` BIOS build omits this call. Test standalone CD boot separately.

## 6. Apply the patch

Use the copies in this repository or the matching files from the USB Boot source tree. Each invocation starts from the original ROM. The script checks SHA-256, the bytes expected at each patch site, the code size and the available space. It creates a new file at an unused path.

```bash
PATCH="$GUIDE/patches/p31"
for file in apply.py usb.S nocp.S; do
    cmp "$PATCH/$file" "$USB/patches/p31/$file"
done
LOADER="$USB/build/loader-ipl.bin"
python3 "$PATCH/apply.py" "$STOCK" "$OUT/usb.rom" --usb "$LOADER"
```

To reproduce the test configuration with NOCP, build the separate images below. The commands operate on files only.

```bash
python3 "$PATCH/apply.py" "$STOCK" "$OUT/nocp.rom" --nocp
python3 "$PATCH/apply.py" "$STOCK" "$OUT/combined.rom" --usb "$LOADER" --nocp
sha256sum "$OUT"/*.rom
```

With just the USB Boot source tree, use `PATCH="$USB/patches/p31"` and skip the comparison between the two copies.

## 7. Reproduce r8 exactly

The base build retains the original POST fields. Two additional edits produce the exact r8 image. Run `tools/mark-r8.py` only on a verified `combined.rom`.

```bash
python3 "$GUIDE/tools/mark-r8.py" "$OUT/combined.rom" "$OUT/r8.rom"
```

If the script is unavailable, the following code performs the same operation. It requires only the combined build.

```bash
python3 - "$OUT/combined.rom" "$OUT/r8.rom" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

source, output = map(Path, sys.argv[1:])
rom = bytearray(source.read_bytes())
if sha256(rom).hexdigest() != 'cd2333552479ea4d76cf704b637b5a64778cd1b84962ab34e0aab1a58d9ba4cb':
    raise SystemExit('Unexpected input')
rom[0xBB788:0xBB7A3] = b'P31 USB Boot 0.2.4 r8'.ljust(27, b'\0')
rom[0xDFFCA:0xDFFD4] = b'12/25/2026'
if sha256(rom).hexdigest() != '97e838e6c1eff05d10a4a9f9e03d70939fb75d661c1cfb73adaa8c7eeb164831':
    raise SystemExit('Unexpected r8 image')
with output.open('xb') as f:
    f.write(rom)
PY
```

**The date `12/25/2026` identifies this experimental revision.** It is needed only for exact reproduction. When packing the ROM, use the same date inside the image and in the archive. A mismatch once made the primary and backup BIOS versions appear identical in RBSU.

### Reference checksums

| Output | SHA-256 |
| --- | --- |
| `usb.rom` | `53fcbfbcee7d832717119a3538ee4b80ecd20b8c60072e99fe7a661e07bb1544` |
| `nocp.rom` | `f045d3356c01d7caf6fc4247aa4ab259de3c0f7f3af5acb021400aad3e10a23a` |
| `combined.rom` | `cd2333552479ea4d76cf704b637b5a64778cd1b84962ab34e0aab1a58d9ba4cb` |
| `r8.rom` | `97e838e6c1eff05d10a4a9f9e03d70939fb75d661c1cfb73adaa8c7eeb164831` |
| `UB31` block, 14,612 bytes | `3d5682d129c51af8f1cef77dbf0912e31e395951b3582419eccb86eb67492b1e` |
| USB entry, 263 bytes | `29af7e0201c58791c4201c5476d53ae884ec4792db6c9cbe11205742c16f4105` |
| NOCP routine, 166 bytes | `0abdbb092220018f44e16a3da51afd66478de979bce662f9a130c7047c507f79` |

If a checksum differs, compare `loader-ipl.bin` first, then the `UB31` block and both entry routines, then the entire image. These checksums come from the reference build. I also checked the factory graphics at `0xA4000–0xA5BFF`, the later splash area at `0x42080–0x4857F` and PXE at `0x7A000–0x897FF`. All three ranges in r8 match the original.

## 8. Verify without a physical server

The Unicorn tests require Python 3 and the `unicorn` package. Run Python without `-O` so that assertions remain active.

```bash
python3 -m venv "$OUT/venv"
"$OUT/venv/bin/python" -m pip install unicorn==2.1.4
PY="$OUT/venv/bin/python"
"$PY" "$GUIDE/tests/verify-p31.py" "$STOCK" "$OUT/usb.rom"
"$PY" "$GUIDE/tests/verify-p31.py" "$STOCK" "$OUT/combined.rom"
"$PY" "$GUIDE/tests/verify-p31.py" "$STOCK" "$OUT/r8.rom"
"$PY" "$GUIDE/tests/verify-usb-menu.py" "$USB/build"
```

The P31 check reads the ROM and compares every byte outside the permitted ranges. The emulator executes the IPL paths for CD-ROM, floppy, hard disk, PXE and USB. It tests a full table, USB in first and second place, both initial A20 states, failure to enable A20, invalid signature, length and checksum, return with no controller and restoration of the VGA mode. For builds with NOCP, it tests both starting modes, repeated application and hardware mismatches.

The menu test executes 32-bit code from `loader-ipl.bin` with synthetic device responses. It checks the VGA area at `0xB8000`, row dimensions and positions, gray selection, manufacturer, model, VID:PID fallback, timer, port and ID updates, automatic boot with one drive and handoff to the second drive's boot sector. Video mode and USB exchanges are simulated.

For an independent driver test, use a VM with QMP. Substitute the local paths to the emulator, its data directory and BIOS. Run this from the USB Boot root after `make test`.

```bash
python3 tests/usb_vm.py --vm /path/to/qemu-system-i386 \
    --data /path/to/qemu-data --bios /path/to/bios.bin
```

This test runs standalone USB Boot on virtual devices. The VM uses its own system BIOS. Record binary checks, controller emulation and physical hardware results separately.

## 9. Package with ROMPaq

For r8, create a separate DOS directory with your copy of `ROMPAQ.EXE` and a **copy** of `r8.rom` named `P31.ROM`. Keep the original archive in its own directory.

```dos
ROMPAQ.EXE /C P31.ROM CPQP310 1A63 12/25/2026 64
ROMPAQ.EXE /V CPQP3101.A63
ROMPAQ.EXE /D CPQP3101.A63 ROUND.ROM
```

`CPQP310` is the product identifier, `1A63` is the ROM index and `64` is the block size in KiB. For an unlabeled build, use `03/03/2005`. The Linux update component requires a 64 KiB block size.

Copy the files from DOS into a new `$OUT/pack` subdirectory and verify r8.

```bash
cmp "$OUT/r8.rom" "$OUT/pack/ROUND.ROM"
python3 "$GUIDE/tests/verify-online-rompaq.py" "$OUT/pack/CPQP3101.A63" 12/25/2026
sha256sum "$OUT/pack/CPQP3101.A63"
```

The script checks all 16 headers, the identifier, date, length and CRC32 of each compressed block. The ROMPaq checksum for r8 is `EA83D953`. The archive contains 396,663 bytes and has SHA-256 `514df6cb90ba72036cd1171855702f38b72dd5669b82786c44a4f4270e30610b`. Compare the fully unpacked image as well. Archive verification confirms the format and contents. A physical boot is required to test the firmware itself.

## 10. Hardware checks and recovery

**Before flashing**, confirm the server model, the state of both ROM banks, console access, a working backup BIOS and a recovery procedure. Ensure reliable power. Record the current IPL order and RAID configuration. I verified recovery on the test server through `F9 → Advanced Options → Redundant ROM`. [DL360 G3 manual, Redundant ROM](https://www.manualslib.com/manual/441228/Hp-Dl360-Proliant-G3.html?page=63)

1. Boot from the factory backup. On the test DL360 G3, `setpci -s 00:05.0 b0.b` returned `01`. This observation applies to that machine. Check the model, version, date and contents of the active ROM together. Reading the bank selector is sufficient.
2. Verify a copy of the original from the active bank. In the test configuration, the 1 MiB at physical address `0xFFF00000` matched the factory `P31.ROM`. If the image is inaccessible, check the bank through the vendor's tools.
3. Prepare a separate working directory with the original `cpqsetup`, `CPQSFP31.CFG` and `CP005348.xml` from the HP update component. Put exactly one verified `CPQP3101.A63` there. Confirm its hash after transfer and check that no other update process is running.
4. With the owner's separate authorization, run the updater interactively in a terminal with working input. Confirm the model and revision it proposes before accepting. I used `./cpqsetup </dev/tty`. When a script redirected standard input, the updater repeatedly read end-of-file before any write began. Keep the updater running and the server powered throughout the write.
5. Record the updater result and exit code. On the test server, `cpqsetup` returned `0` and the next-bank selector read `00`. The running session still used the previous version. Reboot separately with the operator at the console.
6. Check the name and date during POST. Open `F9 → Standard Boot Order (IPL)`. An update may reset the boot order. Put `USB Storage` first, `Hard Drive C:` second and save the settings.
7. If boot fails, return to the verified backup ROM through RBSU. If even POST is unavailable, follow the recovery procedure for the DL360 G3 specifically. System switch settings vary between server generations.

### Minimum test matrix

| Conditions | Expected result |
| --- | --- |
| USB first, no drives | Continue to the next device and boot from RAID |
| Kingston alone on port 4 | `Kingston HyperX Savage`, `60032 MiB`, `0951:16B3`. Automatic boot without a key press |
| Two drives | An arrow key changes the selected row, the port and USB ID update, and the timer returns to 10 seconds |
| Two drives, no keyboard | The first drive starts when the timer expires |
| Two drives, Esc | Return to BIOS and try the next device |
| Selected drive with a GRUB menu | Arrow keys and Enter work on the USB keyboard after handoff |
| Empty CD-ROM first, USB second | Continue to USB. This is a control test for r8, which should also boot with USB first |
| Floppy, CD, RAID, PXE | Check each original boot path when the corresponding device is available |
| Linux Live | Check kernel detection of the drive, keyboard input and access to the root image separately |

## 11. Troubleshooting

### Linux clears NOCP

USB worked in the BIOS and in the loader. After Linux started, both the flash drive and keyboard disappeared. When booting Gentoo Live, dracut waited for `/dev/disk/by-label/GENTOO-X86-` and dropped into an emergency shell.

In stock Linux 6.18.68, the OHCI driver cleared `RH_A_NOCP` and set `RH_A_OCPM` while configuring the root hub. On this board, over-current messages then appeared for all four logical ports. The power supply and over-current reporting required separate checks. [OHCI initialization code](https://codebrowser.dev/linux/linux/drivers/usb/host/ohci-hcd.c.html#674)

I used a dedicated USB power meter on both external sockets. With no load I measured 5.011 V. With the keyboard connected, the reading was 5.013 V at `NOCP=0`. At `NOCP=1`, both ports measured 5.002 V and 44 mA when tested individually. The hub and keyboard appeared with NOCP enabled. These observations apply to the tested load only.

In the installed Gentoo system I added `ohci_pci.dl360g3_nocp=1` to a custom kernel. It requires the modified driver. The BIOS patch contains no Linux changes. For diagnosis, inspect the kernel log and list the disks.

```sh
dmesg | grep -iE 'ohci|over.current|unable to enumerate|usb1-port'
cat /proc/cmdline
ls /dev/sd*
```

If only the RAID volume appears, investigate why USB disappeared before changing any partition label. A standard Live image can reproduce the problem. Keep the Kingston drive intact during this test.

### The USB menu never appears

First check the active bank and IPL order. Then see whether the `USB Boot` screen appears even briefly. With a single bootable drive, the loader continues automatically. If the screen is missing but USB works with the CD-ROM first, check the IPL entry and A20. If `Scanning USB devices...` appears, the loader was already copied. Check device discovery and first-sector reads.

### FATAL ROM ERROR after Esc in Memtest

The failure also occurred with the original backup P31. In separate tests, a copy of Memtest86+ 9.20 that tried an i8042 reset first returned to normal POST. This was an independent restart experiment, outside the scope of the patch. The cause of the ROM error remains unconfirmed.

### Slow USB boot

On the four-port `1166:0220` controller, the loader compares five combinations of sector count and waiting mode. It falls back to the standard settings after a CRC32 mismatch or read error. The Kingston tests favored 64 sectors with wait mode 1. Large requests sometimes stalled on two Samsung drives under Linux. Compare reads from the same region, request sizes, controller messages and repeat results.

`src/storage.c` tests `(8, 2)`, `(16, 1)`, `(32, 1)`, `(64, 1)` and `(64, 0)`. The first value is the number of 512-byte sectors in the window. The second is the OHCI wait mode. Each trial times a read of the same 32 KiB starting at LBA 0. The regular build selects the mode once before boot. Other OHCI controllers and UHCI use a 4 KiB window. High-speed EHCI uses 32 KiB.

In Linux, a `READ(10)` request for 224 sectors at LBA 544 could stall on two Samsung `090C:1000` drives. Limiting transfers to 64 sectors allowed both drives to read the same region. The first drive also read that region on another computer. This is a separate drive and controller compatibility observation. It cannot explain the menu being skipped before USB scanning begins.

## 12. Handoff to another engineer or AI assistant

Keep the tool versions, SHA-256 digests of the inputs and outputs, loader size and linker map, list of modified ranges, emulator results and a separate record of hardware tests. If the results differ, identify the first failing step. State explicitly whether the build was tested on hardware.

**DL360 G3 results.** I confirmed booting with `USB Storage` first in r7. For r8 I verified the build, emulation, packaging and unpacking. After flashing r8 into the primary bank, I tested the new selection menu with two drives connected. The server booted from each drive on separate starts.
