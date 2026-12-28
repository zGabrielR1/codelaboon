"""Conservative comparison of like-for-like assessment reports."""
import json
import re
from pathlib import Path


def read_report(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('Assessment report exceeds 8 MiB')
    return json.loads(raw)


def finding_rows(items):
    return [{'target': target, 'rule': rule} for target, rule in sorted(items)]


def _plain(value):
    """Report files can hold text from a target, so none of it is left to act as Markdown or HTML."""
    text = ' '.join(str(value).split())
    # Only what can change the rendering is escaped, so the file also reads well as plain text.
    # An underscore inside a word and an ampersand that starts no entity are literal.
    text = re.sub(r'[\\`*\[\]<>|~]|&(?=#?\w+;)|(?<![^\W_])_|_(?![^\W_])', r'\\\g<0>', text)
    text = re.sub(r'^(\d+)([.)])', r'\1\\\2', text)  # Would start a numbered list.
    return re.sub(r'^[#+=-]|#$', r'\\\g<0>', text)


SEVERITIES = ('high', 'medium', 'low', 'info')
# What the security profile asks to be recorded for each finding; the last three are optional.
FINDING_FIELDS = ('title', 'severity', 'component', 'observed', 'reproduction', 'fix',
                  'prerequisites', 'rationale', 'regression')
REQUIRED_FIELDS = FINDING_FIELDS[:6]


def read_notes(path):
    notes = read_report(path)
    if not isinstance(notes, dict) or notes.get('kind') != 'analyst_findings' or not isinstance(notes.get('findings'), list) \
            or any(not isinstance(row, dict) for row in notes['findings']):
        raise ValueError('This is not a findings file')
    return notes


def add_finding(path, values):
    """Append one finding made by the person or agent testing; the runner did not verify it."""
    from codelaboon.task_changes import redact

    values = {key: redact(str(value)).strip() for key, value in values.items() if key in FINDING_FIELDS and value}
    if any(not values.get(key) for key in REQUIRED_FIELDS) or values['severity'] not in SEVERITIES:
        raise ValueError('A finding needs ' + ', '.join(REQUIRED_FIELDS) + '; severity is high, medium, low or info')
    path = Path(path)
    notes = read_notes(path) if path.exists() else {'format': 1, 'kind': 'analyst_findings', 'findings': []}
    row = {'rule': values.pop('title'), 'target': values.pop('component'), 'description': values.pop('observed'),
           'remediation': values.pop('fix'), 'status': 'analyst_reported', **values}
    notes['findings'].append(row)
    _save_notes(path, notes)
    return len(notes['findings'])


OUTCOMES = ('still_present', 'not_reproduced', 'inconclusive')


def retest_finding(path, number, outcome, observed):
    """Record what the tester saw when repeating a finding's own reproduction steps."""
    from codelaboon.task_changes import redact

    notes = read_notes(path)
    if not 1 <= number <= len(notes['findings']):
        raise ValueError(f"There is no finding {number}; the file has {len(notes['findings'])}")
    observed = redact(observed).strip()
    if outcome not in OUTCOMES or not observed:
        raise ValueError('A retest needs an outcome (' + ', '.join(OUTCOMES) + ') and what was observed')
    notes['findings'][number - 1]['retest'] = f'{outcome}: {observed}'
    _save_notes(Path(path), notes)


def _save_notes(path, notes):
    import os

    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.tmp')
    with os.fdopen(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as stream:
        json.dump(notes, stream, indent=2)
    os.replace(pending, path)


def markdown(report):
    """A readable form of an assessment or local audit result, most severe first."""
    if not isinstance(report, dict) or not all(isinstance(report.get(key), list) for key in ('findings', 'checks')) \
            or any(not isinstance(row, dict) for key in ('findings', 'checks') for row in report[key]):
        raise ValueError('Report needs an assessment or local audit result')
    order = SEVERITIES
    findings = sorted(report['findings'], key=lambda row: (
        order.index(row.get('severity')) if row.get('severity') in order else len(order),
        str(row.get('target')), str(row.get('rule'))))
    lines = ['# Security assessment report', '', '## Summary', '']
    counts = [(level, sum(row.get('severity') == level for row in findings)) for level in order]
    lines += [f'- {level}: {count}' for level, count in counts if count] or ['- No findings were recorded.']
    missed = sum(row.get('status') not in (None, 'completed', 'not_applicable') for row in report['checks'])
    if missed:
        lines += ['', f'**{missed} check(s) were not completed.** See Coverage; those targets were not shown to pass.']
    lines += ['', '## Findings', '']
    for number, row in enumerate(findings, 1):
        lines += [f"### {number}. {_plain(row.get('rule', 'finding'))} ({_plain(row.get('severity', 'unrated'))})", '',
                  f"- Target: {_plain(row.get('target', 'not recorded'))}"]
        for label, key in (('Status', 'status'), ('Line', 'line'), ('Prerequisites', 'prerequisites'),
                           ('Observation', 'description'), ('Severity rationale', 'rationale'),
                           ('Remediation', 'remediation'), ('Regression check', 'regression'), ('Retest', 'retest'), ('Evidence', 'evidence'), ('Evidence', 'evidence_sha256')):
            if row.get(key) is not None:
                lines.append(f'- {label}: {_plain(row[key])}')
        if row.get('reproduction'):  # An indented block is shown as written, never as Markdown.
            lines += ['', 'Reproduction:', '']
            lines += ['    ' + line for line in str(row['reproduction']).splitlines()]
        lines.append('')
    lines += ['## Coverage', '']
    for row in report['checks']:
        what = row.get('check') or 'local file'
        where = row.get('target') or row.get('file') or 'not recorded'
        lines.append(f"- {_plain(where)}: {_plain(what)}, {_plain(row.get('status') or 'sampled')}")
    lines += ['', '## Limits', '',
              'These are bounded observations of the listed checks only. A missing finding does not show that a',
              'target is secure. Findings marked analyst_reported were written by the tester and not checked by',
              'Codelaboon. Judge severity in the deployment\'s context.', '']
    return '\n'.join(lines)


def local_evidence(report):
    from codelaboon.security_local import AUDIT_RULESET, SAMPLE_LIMIT

    if (report.get('kind') != 'local_configuration_audit' or report.get('format') != 1
            or report.get('ruleset') != AUDIT_RULESET or report.get('sample_limit') != SAMPLE_LIMIT):
        raise ValueError('Retest both versions using the same current local auditor')
    checks = report.get('checks')
    findings = report.get('findings')
    if not isinstance(checks, list) or not 1 <= len(checks) <= 100 or not isinstance(findings, list):
        raise ValueError('Invalid local audit coverage or findings')
    files = {}
    for row in checks:
        if not isinstance(row, dict):
            raise ValueError('Invalid local sample evidence')
        target = row.get('file')
        digest = row.get('sample_sha256')
        size = row.get('sample_bytes')
        truncated = row.get('truncated')
        if (not isinstance(target, str) or not target or target in files
                or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)
                or type(size) is not int or not 0 <= size <= SAMPLE_LIMIT
                or type(truncated) is not bool or (truncated and size != SAMPLE_LIMIT)
                or row.get('permission_check') not in ('completed', 'not_supported')):
            raise ValueError('Invalid or duplicate local sample evidence')
        files[target] = row
    indexed = {}
    for row in findings:
        if not isinstance(row, dict):
            raise ValueError('Invalid local audit finding')
        target, rule = row.get('target'), row.get('rule')
        if (not isinstance(target, str) or target not in files or not isinstance(rule, str) or not rule
                or row.get('evidence_sha256') != files[target]['sample_sha256']):
            raise ValueError('Local finding is missing matching sample evidence')
        severity, status = row.get('severity'), row.get('status')
        line = row.get('line')
        if (severity not in ('info', 'medium', 'high')
                or status not in ('confirmed_observation', 'suspected_credential')
                or (line is not None and (type(line) is not int or not 1 <= line <= SAMPLE_LIMIT))):
            raise ValueError('Invalid local finding classification')
        finding = {'target': target, 'rule': rule, 'severity': severity, 'status': status}
        if line is not None:
            finding['line'] = line
        if (target, rule) in indexed:
            raise ValueError('Duplicate local finding')
        indexed[target, rule] = finding
    return files, indexed


def compare_local(before, after):
    before_files, old = local_evidence(before)
    after_files, new = local_evidence(after)
    if before_files.keys() != after_files.keys() or any(
        before_files[name]['permission_check'] != after_files[name]['permission_check'] for name in before_files
    ):
        raise ValueError('Comparison requires the same files and permission-check coverage')
    missing = old.keys() - new.keys()
    inconclusive = {finding for finding in missing if after_files[finding[0]]['truncated']}
    return {
        'format': 1, 'kind': 'local_audit_comparison', 'ruleset': before['ruleset'],
        'new': [new[key] for key in sorted(new.keys() - old.keys())],
        'persisting': [new[key] for key in sorted(new.keys() & old.keys())],
        'not_observed_on_retest': [old[key] for key in sorted(missing - inconclusive)],
        'inconclusive': [old[key] for key in sorted(inconclusive)],
        'limitations': 'Bounded local comparison. Verify that reports refer to the same project and confirm remediation independently.',
    }


def compare(before, after):
    """Absence on retest is not proof of remediation or an attestation."""
    if all(isinstance(report, dict) for report in (before, after)) and any(
        report.get('kind') == 'local_configuration_audit' for report in (before, after)
    ):
        return compare_local(before, after)

    def coverage(report):
        if not isinstance(report, dict) or report.get('format') != 1 or not isinstance(report.get('scope_id'), str) or not report['scope_id']:
            raise ValueError('Compare requires network assessment reports')
        rows = report.get('checks', [])
        if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) or row.get('status') not in ('completed', 'not_applicable') or not isinstance(row.get('target'), str) or not isinstance(row.get('check'), str) for row in rows):
            raise ValueError('Cannot compare incomplete assessment coverage')
        evidence = report.get('evidence')
        if not isinstance(evidence, list) or any(not isinstance(item, dict) for item in evidence):
            raise ValueError('Comparison requires assessment evidence')
        by_id = {item.get('id'): item for item in evidence if isinstance(item.get('id'), str)}
        for row in rows:
            if row['status'] == 'not_applicable':
                continue
            item = by_id.get(row.get('evidence'), {})
            if item.get('target') != row['target'] or item.get('check') != row['check']:
                raise ValueError('Assessment check is missing matching evidence')
            if item.get('error') and not (row['check'] == 'tls' and item['error'] == 'certificate_verification_failed'):
                raise ValueError('A failed response probe cannot establish comparable coverage')
        return {(row['target'], row['check']) for row in rows}
    if coverage(before) != coverage(after):
        raise ValueError('Comparison requires the same target/check coverage')
    def indexed(report):
        findings = report.get('findings')
        if not isinstance(findings, list) or any(not isinstance(row, dict) or not isinstance(row.get('target'), str) or not isinstance(row.get('rule'), str) for row in findings):
            raise ValueError('Invalid assessment findings')
        return {(row['target'], row['rule']) for row in findings}
    old, new = indexed(before), indexed(after)
    return {'format': 1, 'before_scope_id': before['scope_id'], 'after_scope_id': after['scope_id'],
            'new': finding_rows(new - old), 'persisting': finding_rows(new & old), 'not_observed_on_retest': finding_rows(old - new),
            'limitations': 'Report comparison only; not proof of a fix. Verify deployment identity, credentials and response context independently.'}
