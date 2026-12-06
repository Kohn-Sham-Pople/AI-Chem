"""Run the pinned observer as a direct child of the instrumented Bash process."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import sys

pid, operand, flags, mask, point, ppid, version, present, job_script, *startup = sys.argv[1:]
if int(pid) != os.getppid():
    raise ValueError('unexpected payload PID')
status = (Path('/proc')/pid/'status').read_text().splitlines()
if [line.split()[1] for line in status if line.startswith('PPid:')] != [ppid]:
    raise ValueError('unexpected supervisor PID')
sys.argv[1:] = [pid, operand, flags, mask, point]
raw = io.StringIO()
with contextlib.redirect_stdout(raw):
    runpy.run_path(str(Path(__file__).with_name('observe_field.py')))['main']()
line = raw.getvalue()
if not line.startswith('FIELD_V1 ') or len(line.splitlines()) != 1:
    raise ValueError('unexpected sampler output')
print('FIELD_WAIT_V3 ' + json.dumps(dict(job=os.environ['JOB_ID'], token=os.environ['AI_CHEM_RUN_TOKEN'],
      manifest=os.environ['AI_CHEM_MANIFEST_SHA256'], pid=int(pid), ppid=int(ppid), bash_version=version,
      operand=operand, job_script_present=present, job_script=job_script, startup=startup,
      measurement=json.loads(line[9:])), sort_keys=True))
