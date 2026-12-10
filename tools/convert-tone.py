#!/usr/bin/env python3
"""Convert an original binary .tone file to NNDD text on standard output."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('file', type=Path)
data = parser.parse_args().file.read_bytes()
if not data or len(data) % 2 or len(data) > 8192:
    parser.error('expected 1 to 4096 binary note pairs')
notes = list(zip(data[::2], data[1::2]))
if any((note and not 24 <= note <= 96) or not ticks for note, ticks in notes):
    parser.error('invalid binary pitch or duration')
print(' '.join(f'{note:02X}{ticks:02X}' for note, ticks in notes))
