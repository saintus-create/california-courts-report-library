#!/usr/bin/env python3
"""Run reference collection and optional web recovery from the repository root.

Example: python3 scripts/run_reference_expansion.py --output work/reference-expansion --recover
Outputs are reviewable research files. No changes are made to the live site.
"""
import argparse
import subprocess
import sys
from pathlib import Path

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--public', type=Path, default=Path('public'))
    p.add_argument('--recover', action='store_true')
    args = p.parse_args()
    here = Path(__file__).resolve().parent
    subprocess.run([sys.executable, str(here / 'expand_references.py'), '--public', str(args.public),
                    '--output', str(args.output), '--workers', '5'], check=True)
    if args.recover:
        subprocess.run([sys.executable, str(here / 'recover_references.py'),
                        '--output', str(args.output)], check=True)

if __name__ == '__main__':
    main()
