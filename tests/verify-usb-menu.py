"""Exercise the actual 32-bit IPL menu with the two observed USB identifiers."""
from argparse import ArgumentParser
from pathlib import Path
import re
from struct import pack, unpack

from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_32, Uc
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESP

parser = ArgumentParser(description=__doc__)
parser.add_argument('folder', type=Path)
folder = parser.parse_args().folder
loader = (folder / 'loader-ipl.bin').read_bytes()
assert b'Version 0.24\0' in loader
symbols = {name: int(address, 16) for address, name in re.findall(
    r'^\s*(0x[0-9a-f]+)\s+(\w+)(?: = .)?$', (folder / 'loader-ipl.map').read_text(), re.M)}
assert symbols['image_end'] == len(loader)
assert symbols['bss_end'] < 0xc000


def run(devices, products=(), fail_at=None, invalid_sector=False, makers=()):
    cpu = Uc(UC_ARCH_X86, UC_MODE_32)
    cpu.mem_map(0, 0x100000)
    cpu.mem_write(0, loader)
    cpu.mem_write(symbols['hosts'], pack('<IIH', symbols['ohci'], 0xf5e70000, 0x7a))
    cpu.mem_write(symbols['disk_count'], bytes([len(devices)]))
    for i, (vid, pid, port) in enumerate(devices):
        endpoint = pack('<BBHIIBBH', 1 + i, 0, 64, symbols['hosts'], 0, 1, 0, 64)
        disk = endpoint * 2 + pack('<IHHB', 0, vid, pid, port)
        index = 2 + i if products[i] is not None else 0
        maker = 1 if makers and makers[i] is not None else 0
        disk = (disk + bytes([maker, index])).ljust(76, b'\0')
        cpu.mem_write(symbols['disks'] + 76 * i, disk)

    if not invalid_sector:
        cpu.mem_write(symbols['sector'] + 510, b'\x55\xaa')
    cpu.mem_write(0x46c, pack('<I', 0x1800b0 - 20))
    for name in ('controller_init', 'scan_devices', 'disk_init', 'read_boot_sector',
                 'tune_disk', 'controller_stop', 'wait_ms', 'usb_boot_key'):
        cpu.mem_write(symbols[name], b'\x31\xc0\xc3')
    cpu.mem_write(symbols['control'], b'\xc3')

    requests = []
    def check_calls(machine, address, size, data):
        if address == symbols['disk_init']:
            number = machine.mem_read(symbols['input'], 1)[0]
            capacity = (60032, 244752)[number - 1]
            machine.mem_write(symbols['blocks'], pack('<I', capacity * 2048))
        if address == symbols['read_boot_sector'] and not invalid_sector:
            # The compact loader uses the first sector for descriptor requests.
            number = machine.mem_read(symbols['input'], 1)[0]
            machine.mem_write(symbols['sector'], bytes([number]) + bytes(509) + b'\x55\xaa')
        if address == symbols['control']:
            assert not invalid_sector
            sp = machine.reg_read(UC_X86_REG_ESP)
            dev, request_type, request, value, lang, target, length = unpack(
                '<B11x6I', machine.mem_read(sp + 4, 36))
            assert (request_type, request) == (0x80, 6)
            assert value in (0x300, 0x301, 0x301 + dev)
            product = makers[dev - 1] if value == 0x301 else products[dev - 1]
            if value == 0x300:
                assert lang == 0
                descriptor = b'\x06\x03\x09\x04\x07\x04'
            else:
                assert lang == 0x0409
                assert product is not None
                if isinstance(product, bytes):
                    descriptor = product
                else:
                    encoded = product.encode('utf-16le')
                    descriptor = bytes([len(encoded) + 2, 3]) + encoded
            requests.append((dev, value, length))
            assert length in (2, len(descriptor))
            if len(requests) == fail_at:
                machine.reg_write(UC_X86_REG_EAX, 0xffffffff)
            else:
                machine.reg_write(UC_X86_REG_EAX, 0)
                machine.mem_write(target, descriptor[:length])
        if address == symbols['controller_init']:
            assert 'E820 checked. Resident:' in line(2)
            assert 'Scanning USB devices...' in line(3)
            check_header()

    cpu.hook_add(UC_HOOK_CODE, check_calls)

    def call(function, key=0, ticks=None):
        cpu.mem_write(symbols['bios_key'], pack('<H', key))
        if ticks is not None:
            cpu.mem_write(0x46c, pack('<I', ticks))
        cpu.mem_write(0xffec, pack('<I', 0x10000))
        cpu.reg_write(UC_X86_REG_ESP, 0xffec)
        cpu.emu_start(symbols[function], 0x10000, count=500000)
        return cpu.reg_read(UC_X86_REG_EAX)

    def line(y):
        return bytes(cpu.mem_read(0xb8000 + 160 * y, 160)[::2]).decode('latin-1')

    def row_color(y):
        return cpu.mem_read(0xb8000 + 160 * y + 7, 1)[0]

    def check_header():
        assert line(0).strip() == 'USB Boot'
        assert line(24).strip() == 'Version 0.24     Created by C400'
        assert row_color(0) == row_color(24) == 0x1f

    assert call('boot_main') == (1 if invalid_sector else {0: 1, 1: 0, 2: 2}[len(devices)])
    check_header()
    if not devices or invalid_sector:
        assert 'No bootable USB device' in line(17)
        assert not requests
        return
    first, second = 3, 4
    timer = 22
    active, inactive = 0x8f, 0x71
    assert row_color(first) == active
    assert '60032 MiB' in line(first)
    assert line(3)[54:].startswith('Controller   OHCI 007A')
    assert line(4)[54:].startswith('Port         4')
    assert line(5)[54:].startswith('USB ID       0951:16B3')
    assert 'Select' in line(14) and 'Enter' in line(15) and 'Return to BIOS' in line(16)
    assert all(line(y)[51] == '\xb3' for y in range(2, 23) if y != 12)
    assert line(12)[51] == '\xc3'
    assert line(3)[3:5] == '> '
    if len(devices) == 1:
        assert 'Automatic boot' not in line(timer)
        assert 'Booting selected device' in line(timer)
        assert 'USB read window:' in line(19)
        assert 'Checking E820 reservation before boot.' in line(20)
        assert cpu.mem_read(0x7dfe, 2) == b'\x55\xaa'
        if products[0] is None and not makers:
            assert not requests
        if fail_at:
            assert len(requests) == fail_at + (2 if makers and fail_at in (3, 4) else 0)
        return line(first)

    assert row_color(second) == inactive
    assert '10 s' in line(timer)
    assert call('menu_step', ticks=1) == 2 and ' 9 s' in line(timer)
    assert call('menu_step', 0x5000) == 2
    assert row_color(first) == inactive and row_color(second) == active
    assert '10 s' in line(timer)
    assert line(4)[3:5] == '> ' and line(3)[3:5] == '  '
    assert line(4)[67:69] == '3 ' and line(5)[67:76] == '090C:1000'
    assert call('menu_step', 0x4800) == 2 and row_color(first) == active
    assert call('menu_step', 0x5000) == 2
    assert call('menu_step', 0x1c0d) == 0
    assert cpu.mem_read(symbols['input'], 1) == b'\x02'
    assert cpu.mem_read(0x7dfe, 2) == b'\x55\xaa'
    assert cpu.mem_read(0x7c00, 1) == b'\x02'
    if len(devices) == 2:
        assert len(requests) == 8 + 2 * sum(maker is not None for maker in makers)
    return line(first), line(second)


kingston = (0x0951, 0x16b3, 4)
samsung = (0x090c, 0x1000, 3)
run([])
assert 'HyperX Savage' in run([kingston], ['HyperX Savage'])
first, second = run([kingston, samsung], ['HyperX Savage', 'USB Flash Drive'])
assert 'HyperX Savage' in first and 'USB Flash Drive' in second
for failed in range(1, 5):
    assert 'USB 0951:16B3' in run([kingston], ['HyperX Savage'], fail_at=failed)
for value in (None, '   ', '\n\t', b'\x05\x03', b'\x04\x02', b'\x02\x03'):
    assert 'USB 0951:16B3' in run([kingston], [value])
assert 'X?Y?Z' in run([kingston], [' X\nY\u2603Z '])
start = 5
assert run([kingston], ['A' * 100])[start:start + 34] == 'A' * 32 + '  '
run([kingston], ['HyperX Savage'], invalid_sector=True)
print('IPL menu: product strings, malformed and failed requests, fallback and truncation OK')
first, second = run([kingston, samsung], ['HyperX Savage', 'USB Flash Drive'],
                    makers=['Kingston', 'Example'])
assert 'Kingston HyperX Savage' in first and 'Example USB Flash Drive' in second
assert '244752 MiB' in second
assert 'Kingston Kingston' not in run([kingston], ['Kingston HyperX Savage'], makers=['Kingston'])
assert 'Kingston' in run([kingston], [None], makers=['Kingston'])
assert 'HyperX Savage' in run([kingston], ['HyperX Savage'], makers=['Kingston'], fail_at=5)
assert 'Kingston' in run([kingston], ['HyperX Savage'], makers=['Kingston'], fail_at=3)
assert run([kingston], ['Z' * 120], makers=['Kingston'])[5:37] == 'Kingston ' + 'Z' * 23
print('Split menu: manufacturer, model, attribution, gray selection and details OK')
print('IPL menu: header, selection, timer and single boot OK')
