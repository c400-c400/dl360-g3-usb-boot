"""Reproduce the two identification fields of the tested r8 image, offline."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

COMBINED = 'cd2333552479ea4d76cf704b637b5a64778cd1b84962ab34e0aab1a58d9ba4cb'
R8 = '97e838e6c1eff05d10a4a9f9e03d70939fb75d661c1cfb73adaa8c7eeb164831'


def mark(image):
    if sha256(image).hexdigest() != COMBINED:
        raise ValueError('Expected the exact unlabelled USB + NOCP build of 0.2.4')
    result = bytearray(image)
    result[0xBB788:0xBB7A3] = b'P31 USB Boot 0.2.4 r8'.ljust(27, b'\0')
    result[0xDFFCA:0xDFFD4] = b'12/25/2026'
    if sha256(result).hexdigest() != R8:
        raise ValueError('Unexpected labelled image')
    return result


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('combined', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    image = mark(args.combined.read_bytes())
    with args.output.open('xb') as f:
        f.write(image)
    print(R8, args.output)
