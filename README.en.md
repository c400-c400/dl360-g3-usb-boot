# USB Boot for the HP ProLiant DL360 G3

[Русский](README.md) · **English**

**Boot from a USB drive directly from the P31 BIOS, choose a drive and use a USB keyboard.** The loader fits in unused space in the system ROM. The server can boot from USB without a separate boot disk.

I modified the P31 BIOS dated March 3, 2005 for the HP ProLiant DL360 G3. The server's boot order now has a separate `USB Storage` entry. You can put it first, ahead of the RAID volume, or after the CD-ROM drive.

**I tested USB Boot 0.2.4 on the DL360 G3 itself.** I connected two USB drives at once. On the first boot I selected one drive in the menu. On the next boot I chose the other. The server booted from the selected drive both times.

**PXE network boot is preserved.** One way to add USB boot to an older BIOS is to reuse the space occupied by the network Option ROM. I tried that in an early prototype. The final implementation uses free space in the system ROM. The boot order still has separate entries for USB, the HP NC7781 network adapter, the floppy drive, the CD-ROM drive and the hard disk.

[Reproduce the firmware from USB Boot source](docs/REPRODUCE.en.md) · [USB boot patch](patches/p31/usb.S) · [Separate OHCI patch](patches/p31/nocp.S)

## What you see at startup

1. Press **F9** during POST and open `Standard Boot Order (IPL)`. To boot from USB, put `USB Storage` first and `Hard Drive C:` second.
2. With one bootable drive, USB Boot displays it and starts it immediately. With two drives, use the arrow keys to select a drive, Enter to boot it or Esc to return to the BIOS. Moving the selection restarts the 10-second countdown.
3. With no keyboard connected, the selected drive starts when the timer expires. If there is no suitable USB drive, the BIOS tries the next IPL entry. On my server that is GRUB on the Smart Array 5i volume.

### USB Boot 0.2.4 menu

The left pane shows the manufacturer, model and capacity of each drive. The selected row has white text on a dark gray background. The right pane shows details for the selected drive and a list of keyboard shortcuts.

```text
                                    USB Boot
┌──────────────────────────────────────────────────┬───────────────────────────┐
│    Device                            Capacity    │  Device details           │
│  > Kingston HyperX Savage            60032 MiB   │  Controller   OHCI 007A   │
│    USB 090C:1000                     244752 MiB  │  Port         4           │
│                                                  │  USB ID       0951:16B3   │
│                                                  ├───────────────────────────┤
│                                                  │  Keyboard                 │
│                                                  │  ↑ ↓    Select            │
│                                                  │  Enter  Boot              │
│                                                  │  Esc    Return to BIOS    │
│              Automatic boot in 10 s              │                           │
└──────────────────────────────────────────────────┴───────────────────────────┘
                        Version 0.24     Created by C400
```

The diagram omits some blank rows. The second drive illustrates the USB ID fallback. USB Boot reads the `iManufacturer` and `iProduct` strings. The Kingston drive reported `Kingston` and `HyperX Savage`. If only one string is available, the loader displays it. If both are empty, it shows the VID:PID pair. Drives with identical names can be distinguished by port and capacity.

## Features

| Feature | How it works |
| --- | --- |
| Dedicated BIOS entry | The patch adds a type 4 entry to the IPL table. It skips registration if all eight slots are occupied. |
| PXE network boot | I compared all 63,488 bytes of the network Option ROM in r8 with the factory P31 image. They matched byte for byte. I also checked the handoff to the original network boot handler in an emulator. |
| USB boot | The loader checks the first sector for the `55 AA` signature, transfers control to `0000:7C00` and presents the selected drive as BIOS disk `80h` through `INT 13h`. |
| Disk reads | The loader supports CHS and extended EDD requests. It reads sectors over USB Mass Storage Bulk-Only Transport. The disk interface is read-only. |
| Keyboard | USB HID input works in the menu and through `INT 16h` after the handoff to the next loader. PS/2 input takes priority. I tested an A4Tech USB keyboard connected through a four-port hub. |
| Adaptive reads | On the DL360 G3's onboard OHCI controller, USB Boot compares five combinations of block size and wait mode, checks CRC32 and selects the fastest reliable setting for the chosen drive. |
| Reserved memory | The E820 check and the `INT 15h` handler keep the resident code and buffers out of the memory available to the next program. |
| Return to BIOS | If there is no suitable drive, the user cancels or an error occurs before handoff, the loader shuts down the controller and returns to the IPL sequence. |

**The P31 build** uses OHCI for the onboard USB 1.1 controller. The loader occupies 14,595 bytes. The added blocks total 15,041 bytes with the header, IPL entry code and separate NOCP routine. The loader reserves 64 KiB of conventional memory.

**The universal build** supports OHCI, UHCI and EHCI, detects PCI controllers automatically and reserves 128 KiB. Its code occupies 18,099 bytes in version 0.2.4. This build runs independently. The hardware tests on the DL360 G3 used its onboard OHCI controller.

## How I developed USB Boot

### Plop booted the drive, but the keyboard stopped responding

Plop Boot Manager 5.0.15 gave me the first working USB boot. I ran it from memory, then tried it inside the BIOS. It could read the kernel and initramfs from the flash drive. Once the drive's boot menu appeared, the USB keyboard stopped responding. I had to use a PS/2 keyboard to make a selection. This version of Plop has its own USB storage driver. Once it takes control of the USB controller, it provides no keyboard support. [Plop Boot Manager FAQ](https://www.plop.at/en/bootmanager/faq.html)

Memtest86+ repeatedly reported errors at `0x9BE80` when started from USB. A full pass from RAID completed without errors. I traced the address to the frame counter in the OHCI data structures. The driver was using the memory while the E820 map still marked it as available. My loader checks and updates both adjacent entries in the memory map.

### Getting GRUB to read USB drives

I modified the OHCI driver in GRUB 2.16 for i386-pc. The first attempts timed out. On the fifth test, after adding a wait for controller reset, adjusting timing and checking the registers again, GRUB detected the flash drive and keyboard. I read the `55 AA` signature from the first sector, tested Esc on the A4Tech USB keyboard and launched Memtest86+ 9.20 directly from the Kingston drive.

The next loader in the chain needed access to the drive through `INT 13h`. GRUB's driver could read files within GRUB, but that access ended at handoff. Even a compact GRUB build with USB support and a menu occupied 175,892 bytes. The largest available contiguous region in the ROM was 50,720 bytes. Trimming GRUB also led to `prefix` errors, missing script commands and loss of the `usb_keyboard0` terminal.

I wrote a loader in C and assembly. The first version provided disk access through `INT 13h`. In version 0.1.2 I added `INT 16h` support. The arrow keys on the A4Tech USB keyboard then worked in the flash drive's menu.

Exiting Memtest86+ with Esc sometimes stopped the server with `FATAL ROM ERROR`. The same failure occurred with the factory backup BIOS. In a separate diagnostic copy of Memtest, I changed the reset sequence to try the i8042 controller first. In the follow-up tests, the server completed POST and booted Gentoo after Esc. The exact cause of the failure remains unknown.

### Why Linux lost the drive and keyboard

On this DL360 G3, the OHCI controller reported over-current on all four logical ports even with both external sockets empty. I checked **both physical ports with a dedicated USB power meter**, then connected the A4Tech USB keyboard through the meter without an external power supply.

| Test conditions | Voltage | Current | Observation |
| --- | ---: | ---: | --- |
| Meter only, both ports, `NOCP=0` | 5.011 V | — | Controller reported over-current |
| Meter and keyboard, `NOCP=0` | 5.013 V | — | Keyboard was missing |
| Meter and keyboard, port 3, `NOCP=1` | 5.002 V | 44 mA | Hub and keyboard detected |
| Meter and keyboard, port 4, `NOCP=1` | 5.002 V | 44 mA | Hub and keyboard detected |

The supply voltage was stable under the tested load. I then checked how the controller reports over-current. The `NOCP` bit in `HcRhDescriptorA` controls reporting. A separate `POCI` flag reflects the state of the over-current input on each port.

Before Linux started, I read `0x01001204` with `NOCP` set. During initialization, the stock OHCI driver cleared `NOCP` and enabled per-port reporting with `OCPM`. The register changed to `0x01000A04`. The kernel then logged `over-current condition`, tried to restart the port and lost the devices. [Linux OHCI driver source](https://codebrowser.dev/linux/linux/drivers/usb/host/ohci-hcd.c.html#674)

On Gentoo Live x86 this looked like a missing root filesystem. The loader had already read the kernel and initramfs. Dracut then lost the drive labeled `GENTOO-X86-` and the USB keyboard. PS/2 input still worked. I added the `ohci_pci.dl360g3_nocp=1` parameter to the driver in the installed Gentoo system and kept a separate SSH recovery entry.

> **NOCP is a separate option.** It disables over-current reporting by the controller. Measurements under a light load cannot establish that electrical protection works under every condition. For standard hardware, use the USB patch alone. The P31 patch cannot prevent the operating system from reconfiguring the controller.

### Why putting the CD-ROM first helped

After a menu change, the server began skipping USB and going straight to GRUB on the RAID volume. I disabled device name lookup, restored the old menu and rebuilt from a clean P31 image with the factory artwork. The problem persisted.

I ran the decisive test with a single firmware build, 0.2.0 r6. With `CD-ROM` first and `USB Storage` second, USB Boot started. With USB first, the server went straight to RAID. Putting a disabled floppy drive first or canceling PXE with Esc made no difference.

I found an explanation in the P31 code. The CD-ROM path calls a routine that enables A20. Without it, a read from the upper ROM address `0xFFFE3000` can land at `0xFFEE3000`. The loader then fails to find its signature and returns to the BIOS before scanning for devices. This explains why even the first line of the menu was missing.

I reproduced both outcomes in an emulator. Starting with r7, the USB entry checks A20 itself, enables it when needed and restores its previous state on return. **On the physical server, r7 booted with USB first.** I inferred the A20 state during the original failure from the code and the model. There was no direct measurement of A20 on the board at that moment.

### How reads became faster

I measured a 192 KiB read through `INT 13h` with data verification on a Kingston HyperX Savage connected to OHCI at 12 Mbit/s. In the USB Boot 0.1.4 test, selecting the settings took 221 ms. The fastest combination used a 64-sector window and a short wait.

| DL360 G3 setting | Median of three reads | Throughput |
| --- | ---: | ---: |
| 4 KiB, standard wait | 447 ms | about 430 KiB/s |
| 32 KiB, short wait | 194 ms | about 990 KiB/s |

These timings cover the test region alone and exclude POST and application startup. All 159 reads across three test runs passed CRC32 verification. Transfer size matters on older controllers. In Linux, large requests occasionally stalled on two Samsung drives. Splitting the reads into 32 KiB blocks allowed both drives to read the same region.

## Test results

| Build | Result |
| --- | --- |
| USB Boot 0.1.2 from memory | The keyboard worked in the Kingston menu and Memtest86+ started on the DL360 G3. |
| P31 with USB Boot 0.2.0 | The menu showed two drives. Booting from Kingston and keyboard input both worked. |
| P31 with USB Boot 0.2.3 r7 | The server booted from USB with `USB Storage` first in the boot order. |
| P31 with USB Boot 0.2.4 r8 | After flashing the primary bank, I selected and booted each of two connected drives on separate starts of the DL360 G3. I tested the display of device names, A20 handling and return to the BIOS separately in an emulator. |

**Limitations.** The project targets x86 systems with legacy BIOS. The selected drive must expose 512-byte sectors on LUN 0. The loader supports up to two drives and one USB keyboard. A valid first-sector signature alone cannot guarantee that every later boot stage will work. Once the operating system takes over USB, its drivers control the devices.

## Repository contents and tools

- [USB Storage](patches/p31/usb.S) registers the IPL entry, checks A20, copies USB Boot and starts it.
- [NOCP](patches/p31/nocp.S) is a separate routine for the specific OHCI controller on the DL360 G3.
- [Patch builder](patches/p31/apply.py) verifies the original, assembles the 16-bit code and creates a new image.
- [Reproduction guide](docs/REPRODUCE.en.md) covers the inputs, ROM map, commands, checksums and hardware tests.
- [P31 verification](tests/verify-p31.py), [menu tests](tests/verify-usb-menu.py) and [ROMPaq package verification](tests/verify-online-rompaq.py).

I wrote the loader in C and x86 assembly. I used GCC, GNU Binutils, Make and Python for the build. For analysis and testing I used Capstone, Unicorn, virtual machines, ROMPaq and DOSBox-X. On the server I worked with Gentoo, GRUB, Memtest86+, Linux logs and a USB power meter. I used **EE Content** to prepare the project materials.

This repository contains the patch sources, verification scripts and documentation. Building the firmware requires a separately obtained factory P31 image and the USB Boot source tree. The final build retains the factory logo, video code and PXE network module.
