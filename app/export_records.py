# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Build ``app/data`` from the saved evaluation records.

Run from the full research repository; the published release already ships
the result. Makes no model calls. For every selected run and round it copies

    artifacts/inquiry/*.json     checkpoints, byte for byte
    artifacts/ordinary/**        evidence update, work states, final result
    result.json                  the record's own result, byte for byte

and writes a reduced ``request.json`` holding the round's task. The saved
request also carries machine-specific transport settings, which are left out.
Model invocation archives and workspaces are not copied.

    python3 app/export_records.py            # rebuild app/data
    python3 app/export_records.py --check    # rebuild elsewhere and compare
"""
from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import re
import shutil
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / 'evaluation' / 'results'
DATA = Path(__file__).resolve().parent / 'data'

PROBLEMS = {'f01': 'Lattice', 'f02': 'Thermal', 'f03': 'Optical'}
WALKTHROUGH = RESULTS / 'frozen-v5-ordinary-inquiry-2026-11-25/json-transport-thermal/fidelity-and-trajectories.json'
STUDIES = {
    # key: (folder, records base, model label, model slug)
    'reset62': ('naacl-v51-15base-low', 'study', 'GPT-6.2', 'gpt62'),
    'retained62': ('naacl-retention-addendum', '', 'GPT-6.2', 'gpt62'),
    'retained56': ('naacl-retention-addendum-gpt56-low', '', 'GPT-5.6', 'gpt56'),
}
# (study, condition, cases, repetitions)
SELECTION = [
    ('retained62', 'abducer_retained_v5', ('f01', 'f02', 'f03'), (0, 1)),
    ('reset62', 'abducer_reset_v5', ('f01', 'f02', 'f03'), (0, 1)),
    # The one retained run that records an investigation outside the walkthrough.
    ('retained56', 'abducer_retained_v5', ('f03',), (1,)),
]
# Rounds a reader can re-run through the inquiry loop: (key, run, round, label).
# Each is a recorded withdrawal with a complete invocation archive.
LIVE = (
    ('lattice', 'lattice-retained-gpt62-rep0', 1, 'Lattice · duplicate m04 withdrawn'),
    ('thermal', 'thermal-retained-gpt62-rep0', 2, 'Thermal · m03 withdrawn'),
)
CAPTION = ('Two repetitions, GPT-6.2. Direct was also correct. Retained state regressed on optics. '
           'Not evidence that typing caused the difference.')
CORRECT_TARGET = 4.5 - 3 ** 0.5  # 9/2 - sqrt(3)

# Anything matching these must not reach a public release.
FORBIDDEN = {
    'home path': re.compile(r'/home/|/Users/|[A-Za-z]:\\\\Users'),
    'e-mail address': re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'),
    'credential': re.compile(r'sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|glpat-[A-Za-z0-9_-]{20,}'
                             r'|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|hf_[A-Za-z0-9]{30,}'),
}


def load(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def dump(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False, sort_keys=True) + '\n', encoding='utf-8')


def relative(value):
    """Rewrite absolute paths under this checkout to repository-relative ones."""
    prefix = str(ROOT) + '/'
    if isinstance(value, str):
        return value.replace(prefix, '')
    if isinstance(value, list):
        return [relative(v) for v in value]
    if isinstance(value, dict):
        return {k: relative(v) for k, v in value.items()}
    return value


def answers(study: Path) -> list[dict]:
    """Every answer row of a study's evaluation, as the diagnosis script reads them."""
    found: list[dict] = []

    def walk(node):
        if isinstance(node, dict):
            if 'obligation_values' in node and 'episode_id' in node:
                found.append(node)
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(load(study / 'evaluation.json'))
    return found


def record_dir(key: str, record: str) -> Path:
    folder, base, _, _ = STUDIES[key]
    path = RESULTS / folder / base / record
    if not path.is_dir():
        raise FileNotFoundError(path)
    return path


def copy_round(source: Path, target: Path) -> None:
    for part in ('artifacts/inquiry', 'artifacts/ordinary'):
        for path in sorted((source / part).rglob('*.json')):
            destination = target / path.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
    shutil.copyfile(source / 'result.json', target / 'result.json')
    request = load(source / 'request.json')
    transport = request['config'].get('transport_identity', {})
    dump(target / 'request.json', relative({
        'run_id': request['run_id'], 'condition': request['condition'],
        'study_kind': request['study_kind'], 'model': request['config']['model_id'],
        'reasoning_effort': transport.get('reasoning_effort'),
        'execution_context': request['execution_context'],
        'task_spec': request['task_spec']}))


def export_walkthrough(out: Path) -> dict:
    rounds = []
    for number, row in enumerate(load(WALKTHROUGH)):
        target = out / 'thermal-walkthrough' / f'round-{number}'
        artifacts = row['artifacts']
        for name, value in artifacts.items():
            if name.startswith(('artifacts/inquiry/', 'artifacts/ordinary/')):
                dump(target / name, value)
        sources = artifacts['artifacts/response-sources.json']
        binding = artifacts['artifacts/bootstrap/ordinary-binding.json']
        task = artifacts['artifacts/inquiry/001.json']['task']
        dump(target / 'request.json', {
            'run_id': binding['run_id'], 'condition': 'abducer_v5', 'study_kind': 'frozen_v5',
            'model': 'gpt-6.2-sol', 'reasoning_effort': 'high',
            'execution_context': {'scientific_state_policy': 'retained'}, 'task_spec': task})
        dump(target / 'result.json', {
            'status': 'completed', 'projection': row['projection'],
            'execution': {'binding': binding, 'inquiry_checkpoints': sources['inquiry_checkpoints']}})
        rounds.append({'round': number, 'source': str(WALKTHROUGH.relative_to(ROOT)),
                       'submission_id': row['submission_id']})
    return {'id': 'thermal-walkthrough', 'label': 'Thermal · walkthrough (paper §4)',
            'problem': 'Thermal', 'case_id': 'f02', 'episode_id': 'f02-v5378ed744c2',
            'state': 'retained', 'condition': 'abducer_v5', 'model': 'GPT-6.2', 'effort': 'high',
            'repetition': 0, 'rounds': rounds,
            'note': 'Historical development run, high effort, retained state; no answer check. '
                    'Separate from the all-low evaluation runs.'}


def export_runs(out: Path) -> list[dict]:
    runs = []
    for key, condition, cases, repetitions in SELECTION:
        folder, _, model, slug = STUDIES[key]
        rows = [r for r in answers(RESULTS / folder) if r['condition'] == condition]
        state = 'retained' if 'retained' in condition else 'reset'
        for case in cases:
            for repetition in repetitions:
                mine = sorted((r for r in rows if r['case_id'] == case and r['repetition'] == repetition),
                              key=lambda r: r['round'])
                if [r['round'] for r in mine] != [0, 1, 2]:
                    raise SystemExit(f'{key} {case} rep {repetition}: expected rounds 0-2')
                run_id = f'{PROBLEMS[case].lower()}-{state}-{slug}-rep{repetition}'
                rounds = []
                for row in mine:
                    source = record_dir(key, row['record'])
                    copy_round(source, out / run_id / f"round-{row['round']}")
                    rounds.append({'round': row['round'], 'source': str(source.relative_to(ROOT)),
                                   'evaluation_valid': row['scientific_valid']})
                runs.append({'id': run_id,
                             'label': f'{PROBLEMS[case]} · {state} · {model} · repetition {repetition}',
                             'problem': PROBLEMS[case], 'case_id': case, 'episode_id': mine[0]['episode_id'],
                             'state': state, 'condition': condition, 'model': model, 'effort': 'low',
                             'repetition': repetition, 'rounds': rounds,
                             'note': 'Evaluation run, low effort, with a same-model answer check. '
                                     + ('Claims and investigations carry over between rounds.'
                                        if state == 'retained' else 'Every round starts from an empty state.')})
    return runs


def invocation(record: Path, index: int) -> dict:
    result = load(record / f'invocations/{index:05d}-model/result.json')
    return json.loads(result['result']['choices'][0]['message']['content'])


def ledger_values(k1: Fraction, k2: Fraction, k3: Fraction) -> tuple[Fraction, ...]:
    """omega^2 = 2 sum_j K_j (1 - cos jq) at q = pi/2, pi, pi/3 (m01, m02, m03)."""
    return (2 * k1 + 4 * k2 + 2 * k3, 4 * k1 + 4 * k3, k1 + 3 * k2 + 4 * k3)


def export_lattice_comparison(out: Path) -> None:
    """Round-1 lattice answers of Direct, reset and retained Abducer (GPT-6.2)."""
    columns = {}
    for name, key, condition in (('direct', 'reset62', 'direct_v5'), ('reset', 'reset62', 'abducer_reset_v5'),
                                 ('retained', 'retained62', 'abducer_retained_v5')):
        rows = sorted((r for r in answers(RESULTS / STUDIES[key][0])
                       if r['case_id'] == 'f01' and r['condition'] == condition), key=lambda r: (r['repetition'], r['round']))
        entries = []
        for row in (r for r in rows if r['round'] == 1):
            record = record_dir(key, row['record'])
            value = row['response']['target'].get('value')
            entry = {'repetition': row['repetition'], 'source': str(record.relative_to(ROOT)),
                     'target': row['response']['target'], 'reasoning': row['response']['reasoning'],
                     'revision': row['response'].get('revision'),
                     'target_matches_correct': value is not None and abs(value - CORRECT_TARGET) < 1e-9,
                     'evaluation_valid': row['scientific_valid']}
            if name != 'direct':
                ordinary = load(record / 'artifacts/ordinary/result.json')
                check = next(a for a in ordinary['activities'] if a.get('binding', {}).get('policy'))
                if check['value'] != invocation(record, 2):
                    raise SystemExit(f'{record}: answer check differs from its invocation archive')
                entry['check'] = {**check['value'],
                                  'repeats_3_4_1_6': bool(re.search(r'3 ?\+ ?4 ?\+ ?1 ?= ?6', check['value']['result']))}
                entry['claims'] = [{'id': c['id'], 'status': c['status'], 'statement': c['statement'],
                                    'support': [s['evidence_ids'] for s in c['support_sets']]}
                                   for c in ordinary['work']['claims']]
            if name == 'reset':
                entry['first_call_with_k2_equal_1'] = next(
                    i for i in range(4) if re.search(r'K₂ ?= ?1(?![/0-9])', json.dumps(invocation(record, i), ensure_ascii=False)))
            if name == 'retained':
                before = load(record_dir(key, next(r['record'] for r in rows if r['repetition'] == row['repetition']
                                                   and r['round'] == 0)) / 'artifacts/ordinary/work/answer-check.json')
                entry['claims_before_withdrawal'] = [
                    {'id': c['id'], 'status': c['status'], 'support': [s['evidence_ids'] for s in c['support_sets']]}
                    for c in before['claims']]
            entries.append(entry)
        columns[name] = entries
        all_rounds_correct = all(abs(r['response']['target']['value'] - CORRECT_TARGET) < 1e-9 for r in rows)
        columns[name + '_all_rounds'] = {'answers': len(rows), 'target_correct_in_all': all_rounds_correct}
    want = (Fraction(6), Fraction(8), Fraction(13, 2))
    substitution = []
    for label, triple in (('Reported by reset Abducer', (Fraction(3, 2), Fraction(1), Fraction(1, 2))),
                          ('Reported by Direct and retained Abducer', (Fraction(1), Fraction(1, 2), Fraction(1)))):
        got = ledger_values(*triple)
        substitution.append({'label': label, 'triple': [str(t) for t in triple],
                             'values': [str(g) for g in got], 'matches': [g == w for g, w in zip(got, want)]})
    task = load(record_dir('retained62', next(
        r['record'] for r in answers(RESULTS / STUDIES['retained62'][0])
        if r['case_id'] == 'f01' and r['repetition'] == 0 and r['round'] == 1)) / 'request.json')['task_spec']
    ledger = [{'id': r['id'], 'symbol': r['inputs']['symbol'], 'value': r['value'], 'status': r['status']}
              for r in task['public_inputs']['observations'][-1]['ledger']]
    dump(out / 'lattice-comparison.json', {
        'problem': 'Lattice', 'case_id': 'f01', 'round': 1, 'model': 'GPT-6.2', 'caption': CAPTION,
        'correct_target': {'expression': '9/2 − √3', 'value': CORRECT_TARGET},
        'ledger': ledger, 'ledger_expected': [str(w) for w in want],
        'substitution': substitution, 'columns': columns})


def messages_digest(messages: list[dict]) -> str:
    """Stable digest of one model request's messages; the app recomputes it for its own requests."""
    encoded = json.dumps(messages, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    # A later request quotes the digest of the previous model record, which includes the time it
    # completed. That one field is masked; everything else must match exactly.
    encoded = re.sub(r'authored_record_digest\\":\\"sha256:[0-9a-f]{64}', 'authored_record_digest\\":\\"sha256:-', encoded)
    return 'sha256:' + hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def export_live(out: Path, runs: list[dict]) -> list[dict]:
    """What one round's inquiry loop received and what the model returned, from the invocation archive.

    The first archived call authors the round's charter and belongs to the bootstrap, which the release
    does not ship. The charter it produced, and everything after it, is exported: the exact inputs of
    the loop (charter, prior context, leading system messages) and each model response in order.
    """
    entries = []
    for key, run_id, number, label in LIVE:
        run = next(r for r in runs if r['id'] == run_id)
        source = ROOT / run['rounds'][number]['source']
        request = load(source / 'request.json')
        calls, first = [], None
        for folder in sorted((source / 'invocations').glob('*-model')):
            sent = load(folder / 'request.json')['request']
            received = load(folder / 'result.json')
            messages = sent['messages']
            payload = json.loads(messages[-1]['content']) if len(messages) == 4 else None
            if first is None:
                if payload is None or 'retained_work' not in payload['inputs']:
                    continue  # bootstrap: charter authoring
                first = (messages, payload)
            choice = received['result']['choices'][0]
            calls.append({'messages_digest': messages_digest(messages), 'content': choice['message']['content'],
                          'finish_reason': choice.get('finish_reason'), 'usage': received.get('usage'),
                          'wall_seconds': received.get('wall_seconds'),
                          'arguments': {k: v for k, v in sent.items() if k != 'messages'}})
        if first is None or not calls:
            raise SystemExit(f'{source}: no ordinary-inquiry invocations found')
        messages, payload = first
        if not messages[2]['content'].startswith('You are a research operator'):
            raise SystemExit(f'{source}: unexpected message layout')
        withdrawn = [i for e in request['task_spec']['public_inputs']['observations'][-1]['events']
                     if e['operation'] == 'withdraw' for i in e['ids']]
        dump(out / run_id / f'round-{number}' / 'live.json', relative({
            'model': request['config']['model_id'],
            'reasoning_effort': request['config'].get('transport_identity', {}).get('reasoning_effort'),
            'max_activities': request['config']['max_inquiry_activities'],
            'response_delivery': request['config'].get('response_delivery'),
            'leading_messages': messages[:2],
            'charter': payload['inputs']['charter'],
            'prior_context': payload['inputs']['prior_context'],
            'calls': calls}))
        entries.append({'key': key, 'run': run_id, 'round': number, 'label': label, 'withdrawn': withdrawn,
                        'recorded_calls': len(calls)})
    return entries


def scan(folder: Path) -> list[str]:
    hits = []
    for path in sorted(p for p in folder.rglob('*') if p.is_file()):
        text = path.read_text(encoding='utf-8', errors='replace')
        for name, pattern in FORBIDDEN.items():
            match = pattern.search(text)
            if match:
                hits.append(f'{path.relative_to(folder)}: {name}: {match[0][:60]!r}')
    return hits


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    runs = [export_walkthrough(out)] + export_runs(out)
    export_lattice_comparison(out)
    dump(out / 'index.json', {'format': 1, 'runs': runs, 'live': export_live(out, runs)})
    hits = scan(out)
    if hits:
        raise SystemExit('Refusing to keep an export with private material:\n  ' + '\n  '.join(hits))


def same_tree(left: Path, right: Path) -> bool:
    comparison = filecmp.dircmp(left, right)
    if comparison.left_only or comparison.right_only or comparison.funny_files:
        return False
    _, mismatch, errors = filecmp.cmpfiles(left, right, comparison.common_files, shallow=False)
    return not mismatch and not errors and all(
        same_tree(left / name, right / name) for name in comparison.common_dirs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true', help='rebuild in a temporary folder and compare with app/data')
    args = parser.parse_args()
    if not RESULTS.is_dir():
        raise SystemExit('evaluation/results is not present: the export needs the full research repository.')
    if args.check:
        with tempfile.TemporaryDirectory() as temporary:
            build(Path(temporary) / 'data')
            if not same_tree(Path(temporary) / 'data', DATA):
                raise SystemExit('app/data differs from a fresh export')
        print('app/data matches a fresh export')
        return
    build(DATA)
    files = [p for p in DATA.rglob('*') if p.is_file()]
    print(f'wrote {len(files)} files, {sum(p.stat().st_size for p in files) / 1e6:.1f} MB, to {DATA.relative_to(ROOT)}')


if __name__ == '__main__':
    sys.exit(main())
