"""Exercise USB Boot 0.2.4 IPL and the optional controller guard in isolated memory."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack_from

from unicorn import Uc, UC_ARCH_X86, UC_MODE_16, UC_HOOK_CODE, UC_HOOK_INSN, UC_HOOK_INTR, UC_HOOK_MEM_READ
from unicorn.x86_const import (
    UC_X86_INS_IN, UC_X86_INS_OUT, UC_X86_REG_AX, UC_X86_REG_BX,
    UC_X86_REG_CS, UC_X86_REG_DS, UC_X86_REG_EAX, UC_X86_REG_EBX,
    UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EFLAGS, UC_X86_REG_ES,
    UC_X86_REG_IP, UC_X86_REG_SS, UC_X86_REG_SP, UC_X86_REG_DI,
)

rom = b''


def new_cpu(code_segment, ip):
    cpu = Uc(UC_ARCH_X86, UC_MODE_16)
    cpu.mem_map(0, 0x100000)
    cpu.reg_write(UC_X86_REG_CS, code_segment)
    cpu.reg_write(UC_X86_REG_IP, ip)
    cpu.reg_write(UC_X86_REG_SS, 0x30)
    cpu.reg_write(UC_X86_REG_SP, 0xFC00)
    cpu.reg_write(UC_X86_REG_EFLAGS, 2)
    return cpu


def run(cpu, start, end):
    cpu.emu_start(start, end, timeout=30_000_000, count=200_000_000)
    assert cpu.reg_read(UC_X86_REG_CS) * 16 + cpu.reg_read(UC_X86_REG_IP) == end


def machine(ip):
    cpu = new_cpu(0xf000, ip)
    cpu.mem_write(0xf0000, rom[0xd0000:0xe0000])
    cpu.mem_write(0x413, pack('<H', 637))
    cpu.reg_write(UC_X86_REG_DS, 0x40)
    cpu.reg_write(UC_X86_REG_ES, 0x23)
    return cpu


def register(nics, floppy):
    cpu = machine(0x6aab)
    cpu.mem_write(0xf58a4, b'\xc3')
    cpu.mem_write(0xf58ae, b'\xc3')
    cpu.mem_write(0xe1000, b'$ATA_Table')
    cpu.mem_write(0xe1014, pack('<H', 0x800))
    cpu.mem_write(0x410, bytes([floppy]))
    cpu.mem_write(0x475, b'\x01')
    cpu.mem_write(0x4851, b''.join(pack('<HHHH', 0xcc00, 0xdbf, i, 0x120)
                                  for i in range(nics)))
    cpu.mem_write(0xff00, pack('<H', 0x6a23))
    run(cpu, 0xf6aab, 0xf6a23)
    count = cpu.mem_read(0xf66b4, 1)[0]
    assert count == min(8, nics + 4)
    table = bytes(cpu.mem_read(0xfc5aa, 16 * count))
    types = [unpack_from('<H', table, 16 * i)[0] for i in range(count)]
    assert types == ([3, 1, 2] + [0x80] * nics + [4])[:8]
    assert bool(table[19] & 1) == floppy
    if types[-1] == 4:
        assert table[-13] & 1
        off, seg = unpack_from('<HH', table, len(table) - 8)
        assert cpu.mem_read(16 * seg + off, 12) == b'USB Storage\0'
    return table


def dispatch(table, slot, corrupt=None, a20=True, blocked=False, blink=False):
    cpu = machine(0x6a24)
    cpu.mem_write(0xfc5aa, table)
    cpu.mem_write(0xf66b4, bytes([len(table) // 16]))
    cpu.mem_write(0xff00, pack('<H', 0x6aab))
    cpu.mem_map(0xfffe3000, 0xd000)
    cpu.mem_map(0xffee3000, 0xd000)
    cpu.mem_map(0x130000, 0x1000)
    cpu.mem_write(0x30000, b'TEST')
    cpu.mem_write(0x130000, b'TEST')
    cpu.mem_write(0x465, bytes([0x20 if blink else 0]))
    cpu.mem_write(0xffee3000, b'\xff' * 0xd000)
    size = unpack_from('<H', rom, 0xe3004)[0]
    data = bytearray(rom[0xe3000:0xe3000 + size])
    if corrupt is not None:
        data[corrupt] ^= 1
    cpu.mem_write(0xfffe3000, bytes(data))
    cpu.reg_write(UC_X86_REG_BX, slot)
    calls = []
    initial_a20 = a20
    transitions = []
    video_calls = []
    for address in (0xff502, 0xf6e97, 0xf6ed8, 0xf6eb8, 0xf6ef4, 0xf6fa1, 0xf9b0e):
        cpu.mem_write(address, b'\xc3')

    def alias(m, access, addr, size, value, data):
        if not a20:
            m.mem_write(addr, bytes(m.mem_read(addr - 0x100000, size)))

    def keyboard_output(m, port, size, value, data):
        nonlocal a20
        if port == 0x60:
            assert value in (0xdf, 0xdd)
            transitions.append(value)
            if not blocked:
                a20 = value == 0xdf

    def hook(_cpu, address, _size, _data):
        if address in (0xf6e97, 0xf6ed8, 0xf6eb8, 0xf6ef4, 0x30010):
            calls.append(address)
        if address == 0x30010:
            assert a20
            assert cpu.mem_read(0x30000, len(data)) == data
    def interrupt(m, number, _data):
        if number == 0x10:
            assert m.reg_read(UC_X86_REG_AX) == 0x1003
            video_calls.append(m.reg_read(UC_X86_REG_BX))
            return
        assert number == 0x15 and m.reg_read(UC_X86_REG_AX) == 0xe820
        next_id = m.reg_read(UC_X86_REG_EBX)
        entry = (0, 0x9f400, 1) if not next_id else (0x9f400, 0xc00, 2)
        target = m.reg_read(UC_X86_REG_ES) * 16 + m.reg_read(UC_X86_REG_DI)
        m.mem_write(target, pack('<QQI', *entry))
        m.reg_write(UC_X86_REG_EAX, 0x534d4150)
        m.reg_write(UC_X86_REG_EBX, 0 if next_id else 20)
        m.reg_write(UC_X86_REG_EFLAGS, m.reg_read(UC_X86_REG_EFLAGS) & ~1)
    cpu.hook_add(UC_HOOK_CODE, hook)
    cpu.hook_add(UC_HOOK_MEM_READ, alias, None, 0x130000, 0x130003)
    cpu.hook_add(UC_HOOK_MEM_READ, alias, None, 0xfffe3000, 0xfffe3007)
    cpu.hook_add(UC_HOOK_INTR, interrupt)
    cpu.hook_add(UC_HOOK_INSN, lambda m, port, size, d: 0 if port == 0x64 else 0xffffffff,
                 None, 1, 0, UC_X86_INS_IN)
    cpu.hook_add(UC_HOOK_INSN, keyboard_output, None, 1, 0, UC_X86_INS_OUT)
    run(cpu, 0xf6a24, 0xf6aab)
    assert a20 == initial_a20
    assert transitions == ([] if initial_a20 else [0xdf, 0xdd])
    assert video_calls == ([0, 1] if blink and calls == [0x30010] else [])
    if blocked:
        assert cpu.mem_read(0x30000, 4) == b'TEST'
    assert cpu.reg_read(UC_X86_REG_SP) == 0xfc02
    assert cpu.reg_read(UC_X86_REG_DS) == 0x40
    assert cpu.reg_read(UC_X86_REG_ES) == 0x23
    assert cpu.mem_read(0x413, 2) == pack('<H', 637)
    if calls == [0x30010]:
        assert b'No usable USB controller' in cpu.mem_read(0xb8000, 4000)[::2]
    return calls


def guard(config, revision, rhda, expected):
    cpu = machine(0x6964)
    cpu.mem_map(0xf5e70000, 0x1000)
    cpu.mem_write(0xf5e70000, pack('<I', revision))
    cpu.mem_write(0xf5e70048, pack('<I', rhda))
    select = [0x87654320]
    def out(_cpu, port, size, value, _data):
        assert port == 0xcf8 and size == 4
        select[0] = value
    def read(_cpu, port, size, _data):
        if port == 0xcf8:
            return select[0]
        assert port == 0xcfc and size == 4
        return config[select[0] - 0x80007a00]
    cpu.hook_add(UC_HOOK_INSN, read, None, 1, 0, UC_X86_INS_IN)
    cpu.hook_add(UC_HOOK_INSN, out, None, 1, 0, UC_X86_INS_OUT)
    run(cpu, 0xf6964, 0xf7030)
    assert select[0] == 0x87654320
    assert cpu.reg_read(UC_X86_REG_SP) == 0xfbfe
    assert cpu.mem_read(0xf5e70048, 4) == pack('<I', expected)


def main():
    global rom
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('stock', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    stock = args.stock.read_bytes()
    rom = args.candidate.read_bytes()
    assert len(rom) == len(stock) == 0x100000
    assert sha256(stock).hexdigest() == 'f6c72a160a423976a85f36cae7879b0e8e9a9803f1a3f699a6ad7c7023c8bc8b'
    digest = sha256(rom).hexdigest()
    usb_only = '53fcbfbcee7d832717119a3538ee4b80ecd20b8c60072e99fe7a661e07bb1544'
    combined = 'cd2333552479ea4d76cf704b637b5a64778cd1b84962ab34e0aab1a58d9ba4cb'
    labelled = '97e838e6c1eff05d10a4a9f9e03d70939fb75d661c1cfb73adaa8c7eeb164831'
    assert digest in (usb_only, combined, labelled), 'Expected USB Boot 0.2.4 r8'
    nocp = digest != usb_only
    size = unpack_from('<H', rom, 0xe3004)[0]
    assert size == 14612
    payload = rom[0xe3000:0xe3000 + size]
    assert payload[:4] == b'UB31'
    assert sum(unpack_from('<H', payload, i)[0] for i in range(0, size, 2)) & 0xffff == 0
    assert b'Version 0.24\0' in payload and b'Created by C400\0' in payload
    regions = [(0xd13c0, 0xd14c7), (0xd6a83, 0xd6a88), (0xd6b52, 0xd6b55),
               (0xe3000, 0xe3000 + size)]
    if nocp:
        regions += [(0xd14e0, 0xd1586), (0xd6964, 0xd6967)]
    if digest == labelled:
        regions += [(0xbb788, 0xbb7a3), (0xdffca, 0xdffd4)]
    end = 0
    for start, stop in sorted(regions):
        assert stock[end:start] == rom[end:start], f'Unexpected change before {start:#x}'
        end = stop
    assert stock[end:] == rom[end:]
    print('ROM, USB payload, factory video code, PXE and unchanged ranges OK')
    table = register(1, True)
    register(0, False)
    register(4, True)
    register(5, True)
    for slot, service in enumerate((0xf6eb8, 0xf6e97, 0xf6ed8, 0xf6ef4, 0x30010)):
        assert dispatch(table, slot) == [service]
    # The physical server can put USB first or second in the boot order.
    for slot in (0, 1):
        pos = slot * 16
        reordered = table[:pos] + table[-16:] + table[pos:-16]
        assert dispatch(reordered, slot) == [0x30010]
    for offset in (0, 4, 16, size - 1):
        assert not dispatch(table, 4, offset)
    for slot in (0, 1):
        pos = slot * 16
        reordered = table[:pos] + table[-16:] + table[pos:-16]
        assert dispatch(reordered, slot, a20=False) == [0x30010]
        assert dispatch(reordered, slot, a20=False, blink=True) == [0x30010]
        assert dispatch(reordered, slot, blink=True) == [0x30010]
        assert not dispatch(reordered, slot, a20=False, blocked=True)
        for offset in (0, 4, 16, size - 1):
            assert not dispatch(reordered, slot, offset, a20=False)
    print('A20: initial states, blocked enable, corrupt payload, and BIOS return OK')
    print('IPL: CD, floppy, disk, PXE, USB, full table, missing controller, damaged payload OK')
    if not nocp:
        return
    config = {0: 0x02201166, 4: 6, 8: 0x0c031005, 16: 0xf5e70000}
    for value in (0x01000204, 0x01000a04, 0x01001204):
        guard(config, 0x110, value, value | 0x1000)
    for reg in config:
        guard({**config, reg: 0}, 0x110, 0x01000204, 0x01000204)
    guard(config, 0, 0x01000204, 0x01000204)
    guard(config, 0x110, 0x01000203, 0x01000203)
    print('NOCP: two descriptor modes, idempotence and six mismatches OK')


if __name__ == '__main__':
    main()
