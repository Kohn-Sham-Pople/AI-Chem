"""Qualify one reviewed CPython extension on the controller. No submission or on-disk DB."""
import argparse
import hashlib
from importlib.machinery import EXTENSION_SUFFIXES
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys


def probe(extension, expected_sha256):
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise ValueError('run the reviewed interpreter with -I -S -B')
    if sys.version_info[:3] != (3, 9, 19):
        raise ValueError('requires Python 3.9.19')
    if extension != extension.resolve(strict=True) or extension.name not in {
            '_sqlite3' + suffix for suffix in EXTENSION_SUFFIXES}:
        raise ValueError('expected the canonical absolute path of a _sqlite3 extension')
    if hashlib.sha256(extension.read_bytes()).hexdigest() != expected_sha256:
        raise ValueError('extension SHA256 mismatch')
    if 'sqlite3' in sys.modules or '_sqlite3' in sys.modules:
        raise ValueError('SQLite already imported')
    # Import exactly one reviewed file. Its parent never becomes a Python search directory.
    spec = spec_from_file_location('_sqlite3', str(extension))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules['_sqlite3'] = module
    import sqlite3
    with sqlite3.connect(':memory:') as db:
        version, source_id = db.execute('SELECT sqlite_version(), sqlite_source_id()').fetchone()
    if version != '3.46.1':
        raise ValueError('unexpected linked SQLite version ' + version)
    return dict(extension=str(extension), sha256=expected_sha256, sqlite_version=version,
                sqlite_source_id=source_id)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extension', required=True, type=Path)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(probe(args.extension, args.sha256), sort_keys=True))
    except (ImportError, OSError, ValueError) as error:
        sys.exit(str(error))
