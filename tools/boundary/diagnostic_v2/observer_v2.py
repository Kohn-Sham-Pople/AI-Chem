"""Sample the invoking payload Bash through the unchanged, pinned procfs observer."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import sys

implementation = runpy.run_path(str(Path(__file__).with_name('observe_field.py')))
output = io.StringIO()
with contextlib.redirect_stdout(output):
    implementation['main']()
line = output.getvalue()
if not line.startswith('FIELD_V1 ') or len(line.splitlines()) != 1:
    raise ValueError('unexpected observer protocol')
pid = sys.argv[1]
status = (Path('/proc') / pid / 'status').read_text().splitlines()
credentials = {line.split(':')[0]: line.split()[1:] for line in status
               if line.startswith(('Uid:', 'Gid:', 'PPid:'))}
print('\t'.join(('FIELD_D2', 'OBSERVER', os.environ['JOB_ID'], os.environ['AI_CHEM_RUN_TOKEN'],
                 os.environ['AI_CHEM_MANIFEST_SHA256'], pid, json.dumps(
                     dict(measurement=json.loads(line[9:]), credentials=credentials), sort_keys=True))))
