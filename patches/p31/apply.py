# SPDX-License-Identifier: MIT
"""Build a local P31 image from a verified base and independent source patches."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from struct import iter_unpack, pack
from subprocess import run
from tempfile import TemporaryDirectory

STOCK = 'f6c72a160a423976a85f36cae7879b0e8e9a9803f1a3f699a6ad7c7023c8bc8b'
USB = 0xD13C0
NOCP = 0xD14E0
FLASH = 0xE3000
SLOT = 0xC620


def assemble(name, offset, define):
    source = Path(__file__).with_name(name + '.S')
    with TemporaryDirectory() as work:
        obj, elf, out = (Path(work) / x for x in ('patch.o', 'patch.elf', 'patch.bin'))
        run(['gcc', '-m32', '-c', '-D' + define, source, '-o', obj], check=True)
        run(['ld', '-m', 'elf_i386', '-Ttext', hex(offset), '-e', hex(offset),
             '-o', elf, obj], check=True)
        run(['objcopy', '-j', '.text', '-O', 'binary', elf, out], check=True)
        return out.read_bytes()


def checked(rom, offset, original, changed):
    if len(original) != len(changed) or rom[offset:offset + len(original)] != original:
        raise ValueError(f'Unexpected bytes at {offset:#x}')
    rom[offset:offset + len(original)] = changed


def redirect(rom, offset, original, target, jump=False):
    opcode = 0xe9 if jump else 0xe8
    code = pack('<BH', opcode, (target - offset - 3) & 0xffff)
    before = bytes.fromhex(original)
    checked(rom, offset, before, code.ljust(len(before), b'\x90'))


def usb_payload(loader):
    if not loader or len(loader) + 16 > SLOT:
        raise ValueError('Invalid loader size')
    if not loader.startswith(bytes.fromhex('9cfa66601e060fa00fa8')):
        raise ValueError('Expected the OHCI IPL entry build')
    length = (len(loader) + 19) & ~3
    data = bytearray(pack('<4sHH8x', b'UB31', length, 0) + loader)
    data.extend(bytes(length - len(data)))
    checksum = sum(word for word, in iter_unpack('<H', data))
    data[6:8] = pack('<H', -checksum & 0xffff)
    return data


def add_usb(rom, loader, entry):
    data = usb_payload(loader)
    if not entry or len(entry) > NOCP - USB:
        raise ValueError('IPL code exceeds its slot')
    checked(rom, USB, bytes(len(entry)), entry)
    checked(rom, FLASH, b'\xff' * len(data), data)
    redirect(rom, 0xd6b52, 'e83600', USB)
    redirect(rom, 0xd6a83, '3d80007518', USB + 0x40, jump=True)


def add_nocp(rom, entry):
    if not entry or len(entry) > 0xD1598 - NOCP:
        raise ValueError('NOCP code exceeds its slot')
    checked(rom, NOCP, bytes(len(entry)), entry)
    redirect(rom, 0xd6964, 'e8c906', NOCP)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('stock', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--usb', type=Path, help='build/loader-ipl.bin')
    parser.add_argument('--nocp', action='store_true', help='disable OHCI over-current reporting')
    args = parser.parse_args()
    if not (args.usb or args.nocp):
        parser.error('Choose --usb, --nocp or both')
    rom = bytearray(args.stock.read_bytes())
    if sha256(rom).hexdigest() != STOCK:
        parser.error('Expected original P31 03/03/2005')
    if args.usb:
        loader = args.usb.read_bytes()
        length = len(usb_payload(loader))
        add_usb(rom, loader, assemble('usb', USB & 0xffff, f'PAYLOAD_SIZE={length}'))
    if args.nocp:
        add_nocp(rom, assemble('nocp', NOCP & 0xffff, 'NEXT_ENTRY=0x7030'))
    with args.output.open('xb') as f:
        f.write(rom)
    print(sha256(rom).hexdigest(), args.output)


if __name__ == '__main__':
    main()
