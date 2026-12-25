"""Opt-in pytest evidence writer. Used only with private synthetic test directories."""
import hashlib
import json
import inspect
import os
from pathlib import Path
import platform
import sqlite3
import sys
import tempfile

import pytest


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'), default=str).encode()
    return hashlib.sha256(raw).hexdigest()


def pytest_configure(config):
    sha = os.environ['M3_TEST_SHA']
    if len(sha) != 40 or not config.getini('enable_assertion_pass_hook'):
        raise pytest.UsageError('Set M3_TEST_SHA and enable_assertion_pass_hook')
    config.m3_env = dict(code_sha=sha, python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                         os=platform.system(), libc=platform.libc_ver(), pytest=pytest.__version__)
    config.m3_log = (Path(tempfile.gettempdir()) / 'm3-tests.jsonl').open('x', encoding='utf-8')


def pytest_unconfigure(config):
    if hasattr(config, 'm3_log'):
        config.m3_log.close()


def pytest_assertion_pass(item, lineno, orig, expl):
    item.m3['checks'].append(dict(line=lineno, expected=orig, observed=expl[:1024]))


def pytest_runtest_setup(item):
    item.m3 = dict(test=item.nodeid, environment=item.config.m3_env,
                   test_source_sha256=hashlib.sha256(item.path.read_bytes()).hexdigest(),
                   evidence=item.config.m3_log.name, checks=[], inputs=[], replay_clocks=[],
                   expectations=[line.strip() for line in inspect.getsource(item.function).splitlines()
                                 if 'assert ' in line or 'pytest.raises' in line],
                   profile_sha256=[], fake_calls={}, cited_summaries=[], synthetic=True)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    record = item.m3

    def observe(frame, event, arg):
        if event != 'call':
            return
        name = frame.f_code.co_name
        if name not in ('preview', 'replay', 'register', 'evaluate', 'snapshot', 'check_admission',
                        '_run', 'encode_query', 'parse_qstat', 'parse_detail', 'parse_accounting'):
            return
        values = frame.f_locals
        module = frame.f_globals['__name__']
        if module == 'ai_chem_input.monitoring.capture' and name == 'encode_query':
            calls = record['fake_calls']
            key = 'monitor_' + values['spec'].kind
            calls[key] = calls.get(key, 0) + 1
        if module == 'submission_support' and name == '_run':
            calls = record['fake_calls']
            key = values['spec'].kind
            calls[key] = calls.get(key, 0) + 1
        if not module.startswith('ai_chem_input.'):
            return
        payload = values.get('case', values.get('batch', values.get('data')))
        profile = values.get('profile')
        at = values.get('as_of', values.get('now'))
        if name == 'evaluate' and module.endswith('.monitoring.assessment'):
            payload = values['c']
            if isinstance(payload, dict):
                profile, at = payload.get('profile'), payload.get('as_of')
        if name == 'register' and module.endswith('.queue.registry'):
            profile = values['self']._profile
        if name == 'evaluate' and module.endswith('.queue.dependencies'):
            payload = [values[k] for k in ('entry', 'reports', 'validations', 'artifacts')]
        if name in ('preview', 'replay') and isinstance(payload, dict):
            profile, at = payload.get('profile'), payload.get('as_of')
            summary = payload.get('summary')
            if payload.get('source') == 'synthetic_summary' and isinstance(summary, dict):
                ref = summary.get('reference')
                if isinstance(ref, str) and ref not in record['cited_summaries']:
                    record['cited_summaries'].append(ref)
        if name == 'check_admission':
            payload = [values['snapshot'], values['reservations']]
        if payload is not None:
            value = hashlib.sha256(payload).hexdigest() if isinstance(payload, bytes) else digest(payload)
            if value not in record['inputs']:
                record['inputs'].append(value)
        if profile is not None:
            value = digest(profile)
            if value not in record['profile_sha256']:
                record['profile_sha256'].append(value)
        if at is not None and at not in record['replay_clocks']:
            record['replay_clocks'].append(at)

    previous = sys.getprofile()
    sys.setprofile(observe)
    try:
        yield
    finally:
        sys.setprofile(previous)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == 'call' or report.failed or report.skipped:
        record = item.m3
        record['status'] = 'FAIL' if report.failed else 'NOT_RUN' if report.skipped else 'PASS'
        if not record['inputs']:
            record['test_case_sha256'] = digest([record['test_source_sha256'], item.nodeid])
        item.config.m3_log.write(json.dumps(record, sort_keys=True) + '\n')
        item.config.m3_log.flush()
