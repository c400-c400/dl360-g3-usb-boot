"""Verify the block layout expected by the HP P31 Linux flash component."""

import argparse
from pathlib import Path
import struct
import zlib


def verify(archive: Path, release_date: str) -> None:
    data = archive.read_bytes()
    offset = 0
    for block in range(1, 17):
        header = data[offset:offset + 72]
        if len(header) != 72:
            raise ValueError(f'Block {block}: incomplete header')
        image_size, checksum = struct.unpack_from('<II', header)
        if (image_size != 0x100000 or header[8:12] != bytes.fromhex('631a0101')
                or header[12:20] != b'CPQP310\0'
                or header[20:30] != release_date.encode('ascii')):
            raise ValueError(f'Block {block}: unexpected P31 image metadata')
        size = struct.unpack_from('<I', header, 63)[0]
        if header[60:63] != b'\x02\x10\x00' or not 0 < size <= 0x19000:
            raise ValueError(f'Block {block}: expected a compressed 64 KiB segment')
        offset += 72
        payload = data[offset:offset + size]
        if len(payload) != size or zlib.crc32(payload) != checksum:
            raise ValueError(f'Block {block}: invalid compressed length or CRC-32')
        offset += size
    if offset != len(data):
        raise ValueError('Data after block 16')
    print(f'{archive}: 16 blocks verified, {offset} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('release_date', help='MM/DD/YYYY')
    args = parser.parse_args()
    verify(args.archive, args.release_date)
