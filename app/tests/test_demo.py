# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""The demonstration reproduces the recorded runtime behaviour from ``app/data`` alone."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from agentic.discovery.contracts import canonical_digest
from app.demo import records, runtime, views
from app.demo.app import DEFAULT_RUN, LATTICE_RUN, PRESETS, create_app, recorded_withdrawal, rule_view, withdraw_view

ROOT = Path(__file__).resolve().parents[2]
RUN_IDS = [run['id'] for run in records.index()['runs']]


def steps(run_id: str, round_number: int) -> list[records.Step]:
    return [s for s in records.load_run(run_id).steps if s.round == round_number]


# --- Withdrawal: the live runtime equals the record ---------------------------

def test_thermal_withdrawal_equals_the_recorded_round_two_update():
    prior, recorded = steps(DEFAULT_RUN, 1)[-1], steps(DEFAULT_RUN, 2)[1]
    assert recorded.boundary == 'after_evidence_update'
    update = runtime.evidence_update(recorded.task, prior.work).work
    assert update == recorded.work
    assert update['evidence_update']['changed_ids'] == ['m03']
    assert update['evidence_update']['lost_all_support'] == ['c07', 'c10', 'c11', 'c12']


def test_lattice_withdrawal_equals_the_recorded_round_one_update():
    prior, recorded = steps(LATTICE_RUN, 0)[-1], steps(LATTICE_RUN, 1)[1]
    update = runtime.evidence_update(recorded.task, prior.work).work
    assert update == recorded.work
    assert update['evidence_update'] == {**update['evidence_update'], 'changed_ids': ['m04'], 'lost_all_support': []}
    assert all(c['status'] == 'supported' for c in update['claims'])


@pytest.mark.parametrize('run_id', [r for r in RUN_IDS if 'retained' in r or r == DEFAULT_RUN])
def test_every_recorded_evidence_update_is_reproduced(run_id):
    """Each retained round's update is seed_work applied to the previous round's final work."""
    run = records.load_run(run_id)
    for number in range(1, len(run.rounds)):
        prior, recorded = steps(run_id, number - 1)[-1], steps(run_id, number)[1]
        assert runtime.evidence_update(recorded.task, prior.work).work == recorded.work


def test_constructed_withdrawal_differs_from_the_record_only_in_the_ledger_digest():
    prior, recorded = steps(DEFAULT_RUN, 1)[-1], steps(DEFAULT_RUN, 2)[1]
    built = runtime.evidence_update(runtime.withdrawn_task(prior.task, ['m03']), prior.work).work
    assert {key for key in built if built[key] != recorded.work[key]} == {'evidence_version'}


def test_lattice_m03_and_m04_together_flags_both_claims():
    prior = steps(LATTICE_RUN, 0)[-1]
    update = runtime.evidence_update(runtime.withdrawn_task(prior.task, ['m03', 'm04']), prior.work).work
    assert update['evidence_update']['lost_all_support'] == ['coupling-singleton', 'target-singleton']
    assert {c['status'] for c in update['claims']} == {'needs_reassessment'}


def test_an_unrecorded_thermal_withdrawal_runs():
    prior = steps(DEFAULT_RUN, 1)[-1]
    update = runtime.evidence_update(runtime.withdrawn_task(prior.task, ['m01']), prior.work).work
    assert update['evidence_update']['lost_all_support'] == ['c02', 'c06', 'c08', 'c09', 'c10', 'c11', 'c12']


def test_presets_match_their_labels():
    """The first two presets repeat recorded withdrawals; the third was never run by a model."""
    assert [label for label, *_ in PRESETS] == ['Gas · withdraw Measurement 3', 'Springs · withdraw Measurement 4',
                                                'Springs · withdraw 3 and 4']
    for (label, run_id, round_number, ids), was_recorded in zip(PRESETS, (True, True, False)):
        run = records.load_run(run_id)
        base = steps(run_id, round_number)[-1]
        assert was_recorded == (recorded_withdrawal(run, base, ids) is not None)
        assert all(f'Measurement {int(i[1:])}' in label or f'{int(i[1:])}' in label for i in ids)
        result, reassessment = withdraw_view(run_id, base.index + 1, ids)
        assert 'Computed now by the runtime' in result and 'What follows' in result
        if was_recorded:
            assert 'Equal in every field' in result and 'What the model did next' in reassessment
        else:
            assert 'No model reassessment was recorded for this withdrawal.' in reassessment


def test_the_round_opening_checkpoint_uses_the_previous_rounds_state():
    opening = steps(DEFAULT_RUN, 2)[0]
    assert opening.boundary == 'before_evidence_update'
    result, _ = withdraw_view(DEFAULT_RUN, opening.index + 1, ['m03'])
    assert 'Equal in every field' in result


# --- Runtime rules: verbatim responses ---------------------------------------------

RULES = {
    'status': (True, ''),
    'statement': (False, 'Reference updates cannot change immutable scientific content'),
    'stale': (False, 'Current support cannot cite withdrawn or absent evidence'),
    'answer': (False, 'Answer requires a supported assessment with no unresolved required work'),
    'omit': (False, 'claim_updates must update every retained ID exactly once'),
    'reuse': (False, 'Existing claims belong in claim_updates; new records require new IDs'),
}


def test_rules_table_covers_every_attempt():
    assert [kind for kind, _ in runtime.ATTEMPTS] == list(RULES)


@pytest.mark.parametrize('kind', RULES)
def test_rule_attempt_returns_the_stated_response(kind):
    run = records.load_run(DEFAULT_RUN)
    accepted, message = RULES[kind]
    outcomes = [runtime.attempt(kind, s.work, run.rounds[s.round].result['response']) for s in run.steps]
    applicable = [o for o in outcomes if o.applicable]
    assert applicable, 'the thermal walkthrough must have a checkpoint for every attempt'
    for outcome in applicable:
        assert outcome.accepted is accepted
        assert outcome.message.startswith(message)


def test_stale_support_attempt_is_c07_citing_m03_after_the_withdrawal():
    step = steps(DEFAULT_RUN, 2)[1]
    outcome = runtime.attempt('stale', step.work, records.load_run(DEFAULT_RUN).rounds[2].result['response'])
    assert outcome.edit['id'] == 'c07'
    assert 'm03' in outcome.summary and outcome.accepted is False


def test_answer_attempt_applies_while_i01_is_active():
    run = records.load_run(DEFAULT_RUN)
    active = [s for s in run.steps if s.work and any(i['status'] == 'active' for i in s.work['investigations'])]
    assert {s.round for s in active} == {1}
    outcome = runtime.attempt('answer', active[0].work, run.rounds[1].result['response'])
    assert 'i01' in outcome.summary and outcome.accepted is False


def test_accepted_attempt_changes_nothing_on_disk_or_in_the_loaded_run():
    run = records.load_run(DEFAULT_RUN)
    step = steps(DEFAULT_RUN, 0)[-1]
    before = canonical_digest(step.work)
    outcome = runtime.attempt('status', step.work, run.rounds[0].result['response'])
    assert outcome.accepted and outcome.after['claims'][0]['status'] == 'conditional'
    assert canonical_digest(step.work) == before


@pytest.mark.parametrize('kind', RULES)
def test_rule_view_always_shows_a_runtime_response(kind):
    # The lattice run has no investigation; the view falls back to the thermal walkthrough.
    html = rule_view(kind, LATTICE_RUN, steps(LATTICE_RUN, 1)[1].index + 1)
    assert 'Runtime response' in html and ('Accepted.' in html or 'Rejected:' in html)


# --- Records: integrity and loading ---------------------------------------------------

@pytest.mark.parametrize('run_id', RUN_IDS)
def test_run_loads_and_every_checkpoint_matches_its_recorded_digest(run_id):
    run = records.load_run(run_id)
    assert len(run.rounds) == 3 and run.steps
    for round_ in run.rounds:
        recorded = round_.record['execution']['inquiry_checkpoints']
        paths = sorted((round_.folder / 'artifacts/inquiry').glob('*.json'))
        assert len(paths) == len(recorded)
        for path, entry in zip(paths, recorded):
            checkpoint = json.loads(path.read_text(encoding='utf-8'))
            assert checkpoint['boundary'] == entry['boundary']
            assert canonical_digest(checkpoint) == entry['digest']
        for name, digest in round_.record.get('artifacts', {}).items():
            path = round_.folder / name
            if path.is_file():  # evaluation records also list files that are not exported
                assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
        if round_.answer_check_work is not None:
            # The post-answer-check state is the round's last checkpoint.
            assert round_.answer_check_work == [s for s in run.steps if s.round == round_.number][-1].work


@pytest.mark.parametrize('run_id', RUN_IDS)
def test_every_step_renders(run_id):
    run = records.load_run(run_id)
    for step in run.steps:
        previous = run.steps[step.index - 1] if step.index else None
        assert views.rounds_html(run, step.index) and views.problem_md(run, step.task)
        assert views.question_md(step.task) and views.ledger_md(step.task)
        assert views.changes_html(run, previous, step) and views.inquiry_map_html(run, step)
        assert views.investigations_html(step.work) is not None and views.detail_html(run, step) is not None
        assert runtime.active_observations(step.task)
    assert views.status_grid_html(run, 0)
    assert Path(records.bundle_zip(run_id)).stat().st_size > 10_000


def test_recorded_features_are_where_the_app_says():
    thermal = records.load_run(DEFAULT_RUN)
    assert thermal.has_investigations()
    final = [s.work for s in thermal.steps if s.round == 1][-1]
    assert [i['status'] for i in final['investigations']] == ['resolved']
    lattice = steps(LATTICE_RUN, 0)[-1].work
    assert all([s['evidence_ids'] for s in c['support_sets']] == [['m01', 'm02', 'm03'], ['m01', 'm02', 'm04']]
               for c in lattice['claims'])
    assert records.load_run('optical-retained-gpt56-rep1').has_investigations()
    assert not any(records.load_run(r).has_investigations() for r in RUN_IDS if 'gpt62-rep' in r)


def test_thermal_ledger_records_energy_moments():
    ledger = steps(DEFAULT_RUN, 1)[1].task['public_inputs']['observations'][-1]['ledger']
    assert [(r['id'], r['value']) for r in ledger] == [('m01', 3), ('m02', 18.75), ('m03', 2421.5625)]


def test_lattice_comparison_states_the_recorded_facts():
    data = records.lattice_comparison()
    columns = data['columns']
    assert columns['direct_all_rounds'] == {'answers': 6, 'target_correct_in_all': True}
    assert columns['retained_all_rounds'] == {'answers': 6, 'target_correct_in_all': True}
    assert [e['target_matches_correct'] for e in columns['reset']] == [False, False]
    assert [e['check']['outcome'] for e in columns['reset']] == ['confirmed', 'revision_needed']
    assert all(e['check']['repeats_3_4_1_6'] for e in columns['reset'])
    assert [row['values'] for row in data['substitution']] == [['8', '8', '13/2'], ['6', '8', '13/2']]
    assert data['substitution'][0]['matches'] == [False, True, True]
    for repetition in (0, 1):
        direct, reset, retained = views.comparison_columns(data, repetition)
        assert 'equals 9/2 − √3' in direct and 'equals 9/2 − √3' in retained and 'not 9/2 − √3' in reset
    assert 'Not evidence that typing caused the difference.' in data['caption']


def test_release_data_has_no_private_material():
    patterns = {'home path': r'/home/|/Users/', 'e-mail': r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',
                'credential': r'sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|glpat-|-----BEGIN [A-Z ]*PRIVATE KEY'}
    for path in records.DATA.rglob('*.json'):
        text = path.read_text(encoding='utf-8')
        for name, pattern in patterns.items():
            assert not re.search(pattern, text), f'{name} in {path.relative_to(records.DATA)}'


def test_app_builds():
    assert create_app() is not None


# --- Full research repository only -----------------------------------------------------

full_repository = pytest.mark.skipif(
    not (ROOT / 'evaluation/errors/preservation_diagnosis.py').is_file() or not (ROOT / 'evaluation/results').is_dir(),
    reason='needs the evaluation archive, which the release does not ship')


@full_repository
@pytest.mark.timeout(300)
def test_lattice_comparison_matches_the_preservation_diagnosis():
    """The exported excerpts agree with sections 2-5 of the paper's diagnosis script."""
    output = subprocess.run([sys.executable, str(ROOT / 'evaluation/errors/preservation_diagnosis.py')],
                            capture_output=True, text=True, check=True, cwd=ROOT).stdout
    data = records.lattice_comparison()
    names = {'direct': 'direct', 'reset': 'reset', 'retained': 'retained'}
    for name, short in names.items():
        study = 'retention' if name == 'retained' else 'Table 2'
        for entry in data['columns'][name]:
            line = next(l for l in output.splitlines() if re.match(
                rf"\s+GPT-6\.2 {study}\s+{short}\s+rep{entry['repetition']} r1 ", l))
            assert f"target={entry['target']['value']:.4f}" in line
            assert f"valid={entry['evaluation_valid']}" in line
    for entry in data['columns']['reset']:
        source = entry['source']
        index = output.splitlines().index(f"  rep{entry['repetition']} {source}")
        detail = output.splitlines()[index + 1]
        assert f"first call containing K2=1: {entry['first_call_with_k2_equal_1']};" in detail
        assert f"check outcome: {entry['check']['outcome']};" in detail
        assert "check repeats '3+4+1=6': True" in detail
    for row, label in zip(data['substitution'], ('slip (3/2,1,1/2)', 'correct (1,1/2,1)')):
        line = next(l for l in output.splitlines() if l.strip().startswith(label))
        assert str(row['values']) in line and f"matches={all(row['matches'])}" in line
    for entry in data['columns']['retained']:
        for when, claims in (('r0', entry['claims_before_withdrawal']), ('r1', entry['claims'])):
            start = next(i for i, l in enumerate(output.splitlines())
                         if l.startswith(f"  rep{entry['repetition']} {when} evaluation/results/naacl-retention-addendum"))
            for offset, claim in enumerate(claims, 1):
                line = output.splitlines()[start + offset]
                assert claim['id'] in line and claim['status'] in line and f"support={claim['support']}" in line


@full_repository
def test_data_matches_a_fresh_export():
    subprocess.run([sys.executable, str(ROOT / 'app/export_records.py'), '--check'], check=True, cwd=ROOT)


# --- Start page -------------------------------------------------------------------------

def _start(key, picked):
    from app.demo import start
    example = start.BY_KEY[key]
    _, _, after, _, _ = start.compute(example, picked)
    return start, example, after


def test_start_page_thermal_m03_flags_four_of_nine_and_matches_the_record():
    start, example, update = _start('thermal', ['m03'])
    assert update['evidence_update']['lost_all_support'] == ['c07', 'c10', 'c11', 'c12']
    html = start.result_html(example, ['m03'])
    assert 'of 9 conclusions flagged' in html and 'Identical to the recorded step' in html
    assert 'Every argument for each uses a withdrawn measurement' in html
    assert 'Replaced' in html and 'Supported again' in html and 'Question closed' in html and 'New' in html


def test_start_page_lattice_shows_the_surviving_second_argument():
    start, example, update = _start('lattice', ['m04'])
    assert update['evidence_update']['lost_all_support'] == []
    html = start.result_html(example, ['m04'])
    assert 'Each has another argument that still holds' in html and 'Identical to the recorded step' in html
    start, example, update = _start('lattice', ['m03', 'm04'])
    html = start.result_html(example, ['m03', 'm04'])
    assert update['evidence_update']['lost_all_support'] == ['coupling-singleton', 'target-singleton']
    assert 'Not in the recorded run' in html


def test_start_page_shows_recorded_values_unrounded():
    from app.demo import start
    labels = [label for label, _ in start.observation_choices(start.BY_KEY['thermal'])]
    assert labels == ['average energy · Measurement 1', 'average of energy² · Measurement 2',
                      'average of energy⁴ · Measurement 3']
    ledger = steps(DEFAULT_RUN, 1)[1].task['public_inputs']['observations'][-1]['ledger']
    assert plain.measurement(ledger[2])['short'] == 'Measurement 3 · average of energy⁴ = 2421.5625'


def test_intro_mixtures_fit_the_initial_ledger_but_predict_different_targets():
    from app.demo import start
    from fractions import Fraction
    ledger = {r['id']: Fraction(str(r['value'])) for r in runtime.active_observations(
        start.base(start.BY_KEY['thermal']).task)}
    a, b = start.THERMAL_MIXTURES
    for mixture in (a, b):
        assert start.thermal_moment(mixture, 1) == ledger['m01']
        assert start.thermal_moment(mixture, 2) == ledger['m02']
    assert start.thermal_moment(a, 3) == Fraction(735, 4)
    assert start.thermal_moment(a, 3) != start.thermal_moment(b, 3)
    assert start.thermal_moment(a, 4) == ledger['m03']
    assert start.thermal_moment(b, 4) != ledger['m03']


def test_intro_springs_fit_two_measurements_and_only_one_fits_the_duplicates():
    from app.demo import start
    from math import pi
    ledger = {r['id']: r['value'] for r in runtime.active_observations(start.base(start.BY_KEY['lattice']).task)}
    a, b = start.LATTICE_COUPLINGS
    for candidate in (a, b):
        assert min(candidate) >= 0
        assert start.lattice_frequency(candidate, pi / 2) == pytest.approx(ledger['m01'])
        assert start.lattice_frequency(candidate, pi) == pytest.approx(ledger['m02'])
    assert start.lattice_frequency(a, pi / 3) == pytest.approx(ledger['m03'])
    assert ledger['m03'] == ledger['m04']
    assert start.lattice_frequency(b, pi / 3) != pytest.approx(ledger['m03'])
    assert start.lattice_frequency(a, pi / 6) != pytest.approx(start.lattice_frequency(b, pi / 6))


@pytest.mark.parametrize('key,flagged', [('thermal', 4), ('lattice', 0)])
def test_intro_reveals_the_example_then_executes_the_real_recorded_withdrawal(key, flagged):
    from app.demo import start
    phase, picked = start.advance(key, 0)
    assert (phase, picked) == (1, [])
    phase, picked = start.advance(key, phase)
    assert phase == 2 and picked == [start.BY_KEY[key].suggestion]
    _, _, after, _, recorded = start.compute(start.BY_KEY[key], picked)
    assert len(after['evidence_update']['lost_all_support']) == flagged
    assert after == recorded[0].work


# --- Run a round: the shipped inquiry loop, end to end -------------------------------------

from app.demo import live  # noqa: E402

LIVE_KEYS = [item.key for item in live.examples()]


@pytest.mark.parametrize('key', LIVE_KEYS)
def test_replaying_recorded_responses_reproduces_the_recorded_round(key):
    item = live.example(key)
    given = live.inputs(item)
    outcome = live.run_round(item, live.recorded_responses(given.package), 'recorded')
    assert not outcome.error
    checkpoints = [e for e in outcome.events if e.kind == 'checkpoint']
    assert [e.detail for e in checkpoints] == [s.boundary for s in given.recorded[1:]]
    assert [e.work for e in checkpoints] == [s.work for s in given.recorded[1:]]
    assert outcome.work == given.recorded[-1].work
    recorded = records.load_run(item.run_id).rounds[item.round].result
    assert outcome.result['response'] == recorded['response']
    assert outcome.result['answer_status'] == recorded['answer_status']
    assert outcome.model_calls == len(given.package['calls'])


@pytest.mark.parametrize('key', LIVE_KEYS)
def test_the_loop_sends_the_model_what_the_evaluation_sent(key):
    item = live.example(key)
    outcome = live.run_round(item, live.recorded_responses(live.inputs(item).package), 'recorded')
    assert outcome.requests == live.recorded_requests(item)


def test_live_rounds_are_the_recorded_withdrawals():
    assert {(i.key, i.withdrawn) for i in live.examples()} == {('lattice', ('m04',)), ('thermal', ('m03',))}
    for item in live.examples():
        given = live.inputs(item)
        assert recorded_withdrawal(records.load_run(item.run_id),
                                   steps(item.run_id, item.round - 1)[-1], list(item.withdrawn)) is not None
        assert given.prior_work == steps(item.run_id, item.round - 1)[-1].work


def test_a_response_that_breaks_a_rule_is_rejected_by_the_runtime():
    item = live.example('lattice')
    given = live.inputs(item)
    broken = json.loads(given.package['calls'][0]['content'])
    broken['work']['claim_updates'] = broken['work']['claim_updates'][1:]   # leaves a retained claim out

    def completion(**request):
        return {'choices': [{'message': {'content': json.dumps(broken)}, 'finish_reason': 'stop'}], 'usage': {}}
    outcome = live.run_round(item, completion, 'stub')
    assert outcome.result is None and outcome.model_calls == 3   # three attempts, then the loop stops
    assert 'claim_updates must update every retained ID exactly once' in outcome.error
    assert [e.detail for e in outcome.events if e.kind == 'checkpoint'] == ['after_evidence_update']


class _Endpoint:
    """A local stand-in for an OpenAI-compatible endpoint, serving the recorded responses."""

    def __init__(self, calls, key='test-key-123', modern=False):
        import http.server
        import threading
        endpoint, self.bodies = self, []
        contents = iter(calls)

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                endpoint.bodies.append((self.path, body))
                if self.headers.get('Authorization') != f'Bearer {key}':
                    return self.reply(401, {'error': {'message': f'Incorrect API key provided: {self.headers.get("Authorization")}'}})
                if modern and 'max_tokens' in body:
                    return self.reply(400, {'error': {'message': "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."}})
                call = next(contents)
                self.reply(200, {'choices': [{'index': 0, 'finish_reason': 'stop',
                                              'message': {'role': 'assistant', 'content': call['content']}}],
                                 'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}})

            def reply(self, code, value):
                data = json.dumps(value).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}/v1'

    def close(self):
        self.server.shutdown()


@pytest.mark.parametrize('modern', [False, True])
def test_a_round_runs_over_the_chat_completions_protocol(modern):
    item = live.example('lattice')
    given = live.inputs(item)
    endpoint = _Endpoint(given.package['calls'], modern=modern)
    try:
        outcome = live.run_round(item, live.chat_completions(endpoint.url, 'test-key-123', 'some-model'), 'some-model')
    finally:
        endpoint.close()
    assert not outcome.error and outcome.work == given.recorded[-1].work
    assert outcome.tokens == 15 * 3
    accepted = [body for _, body in endpoint.bodies if ('max_tokens' in body) != modern]
    assert len(accepted) == 3 and all(path == '/v1/chat/completions' for path, _ in endpoint.bodies)
    assert all(body['model'] == 'some-model' and body['response_format'] == {'type': 'json_object'}
               and len(body['messages']) == 4 for body in accepted)


def test_a_wrong_key_stops_the_round_without_echoing_the_key():
    item = live.example('lattice')
    endpoint = _Endpoint(live.inputs(item).package['calls'])
    try:
        outcome = live.run_round(item, live.chat_completions(endpoint.url, 'secret-wrong-key', 'm'), 'm')
    finally:
        endpoint.close()
    assert 'HTTP 401' in outcome.error and 'secret-wrong-key' not in outcome.error
    assert outcome.result is None


def test_the_endpoint_must_be_https_or_this_machine():
    with pytest.raises(live.ProviderError):
        live.chat_completions('http://example.org/v1', 'k', 'm')
    with pytest.raises(live.ProviderError):
        live.chat_completions('https://example.org/v1', 'k', ' ')


@pytest.mark.parametrize('key', LIVE_KEYS)
def test_live_views_render(key):
    item = live.example(key)
    given = live.inputs(item)
    assert views.live_start_html(item.run_id, item.label, given, 3)
    outcome = live.run_round(item, live.recorded_responses(given.package), 'recorded')
    html = views.live_html(item.run_id, given, outcome.events, outcome, 'recorded', 'gpt-6.2-sol')
    assert 'Every checkpoint equals the recorded round' in html
    assert 'Every request the loop built equals the request the evaluation sent' in html
    assert 'written now' in views.live_html(item.run_id, given, outcome.events, outcome, 'model', 'other-model')


# --- Design: one golden scale ---------------------------------------------------------------

PHI = (1 + 5 ** 0.5) / 2
SCALE = [13 * PHI ** (k / 2) for k in range(-8, 22)]      # 5, 8, 10.2, 13, 16.5, 21, 26.7, 34, 43.2, 55, ...
CANVAS = (1600, 900)                                       # the required 16:9 screen


def _on_scale(value: float) -> bool:
    return value in (0, 1, 2, 3) or value in CANVAS or any(abs(value - step) <= max(0.3, 0.012 * step) for step in SCALE)


def test_every_length_in_the_stylesheet_is_on_the_golden_scale():
    css = re.sub(r'/\*.*?\*/', '', (Path(records.__file__).with_name('style.css')).read_text(encoding='utf-8'), flags=re.S)
    lengths = [float(v) for v in re.findall(r'(?<![\w.#-])(\d+(?:\.\d+)?)px', css)]
    assert len(lengths) > 200
    assert sorted({v for v in lengths if not _on_scale(v)}) == []
    assert set(re.findall(r'line-height:\s*([\d.]+)\s*[;}]', css)) <= {'1', '1.272', '1.618'}
    assert set(re.findall(r'letter-spacing:\s*(-?[\d.]+)em', css)) <= {'0', '.146', '.09', '.056'}
    assert set(re.findall(r'(\d+(?:\.\d+)?)fr', css)) <= {'1', '1.618'}
    assert set(re.findall(r'(\d+(?:\.\d+)?)%', css)) <= {'100', '50', '61.8', '38.2', '23.6', '14.6'}


def test_layout_divisions_are_golden():
    folder = Path(records.__file__).parent
    app_source = (folder / 'app.py').read_text(encoding='utf-8')
    assert set(re.findall(r'scale=(\d+)', app_source)) <= {'0', '236', '382', '618'}
    assert set(re.findall(r'min_width=(\d+)', app_source)) <= {'0', '55', '89', '377'}
    assert set(re.findall(r'weight in \(([\d, ]+)\)', app_source)) <= {'236, 382, 382'} | set()
    for name in ('views.py', 'start.py'):
        shares = set(re.findall(r'width:([\d.]+)%', (folder / name).read_text(encoding='utf-8')))
        assert shares <= {'61.8', '38.2', '23.6', '14.6'}
    assert 'const W = 1600, H = 900' in app_source


# --- Plain language: titles, names and narration --------------------------------------------

from app.demo import graph, plain  # noqa: E402


def test_every_title_belongs_to_a_record_of_its_run():
    for run_id, titles in plain.TITLES.items():
        run = records.load_run(run_id)
        known = {r['id'] for s in run.steps for r in (s.work or {}).get('claims', []) + (s.work or {}).get('investigations', [])}
        assert set(titles) <= known, (run_id, set(titles) - known)
        assert known <= set(titles), f'{run_id}: no title for {sorted(known - set(titles))}'


@pytest.mark.parametrize('run_id', RUN_IDS)
def test_every_record_gets_a_title_or_falls_back_to_the_models_words(run_id):
    run = records.load_run(run_id)
    for step in run.steps:
        for record in (step.work or {}).get('claims', []) + (step.work or {}).get('investigations', []):
            title, ours = plain.title(run_id, record)
            assert title and len(title) <= 100
            if not ours:
                assert (record.get('statement') or record['scope']).startswith(title.rstrip('…'))
            assert plain.role(record) in set(plain.ROLE.values()) | {'Open question'}
        for row in step.task['public_inputs']['observations'][-1]['ledger']:
            name = plain.measurement(row)
            assert name['name'].startswith('Measurement ') and name['value'] == plain.number(row['value'])


def test_narration_says_what_the_runtime_and_the_model_did():
    run = records.load_run(DEFAULT_RUN)
    told = [plain.narrate(run.id, s.boundary, s.task, run.steps[s.index - 1].work if s.index else None, s.work, s.activity)
            for s in run.steps]
    flag = told[steps(DEFAULT_RUN, 2)[1].index]
    assert 'Measurement 3 is withdrawn.' in flag and 'The runtime flags 4 conclusions' in flag
    assert 'every argument for each uses a withdrawn measurement' in flag
    opened = told[steps(DEFAULT_RUN, 1)[2].index]
    assert 'opens a question: “Which mixtures satisfy measurement 3?”' in opened
    assert 'answers its open question' in told[steps(DEFAULT_RUN, 1)[4].index]
    assert 'closes the question' in told[steps(DEFAULT_RUN, 2)[2].index]
    lattice = records.load_run(LATTICE_RUN)
    step = steps(LATTICE_RUN, 1)[1]
    assert 'flags nothing: every conclusion keeps an argument' in plain.narrate(
        lattice.id, step.boundary, step.task, steps(LATTICE_RUN, 0)[-1].work, step.work)


def test_supported_again_only_when_the_record_shows_a_loss():
    before = {'claims': [{'id': 'x', 'status': 'conditional', 'support_sets': []}], 'investigations': []}
    after = {'claims': [{'id': 'x', 'status': 'supported', 'support_sets': [{'evidence_ids': ['m01']}]}],
             'investigations': []}
    assert [what for what, _ in views.model_changes(before, after)] == ['Now supported']
    before['claims'][0]['status'] = 'superseded'
    assert [what for what, _ in views.model_changes(before, after)] == ['Supported again']


def test_the_map_draws_arguments_as_all_of_and_alternatives_as_either():
    step = steps(LATTICE_RUN, 0)[-1]
    html = graph.argument_map(LATTICE_RUN, step.task, step.work)
    assert html.count('class="g-a"') == 4 + 1          # two conclusions x two alternative arguments, plus the legend
    assert html.count('<path class="holds"') == 4 * 3 + 4   # each argument joins three measurements, then its conclusion
    update = runtime.evidence_update(runtime.withdrawn_task(step.task, ['m04']), step.work).work
    after = graph.argument_map(LATTICE_RUN, runtime.withdrawn_task(step.task, ['m04']), update, previous=step.work)
    assert after.count('g-a broken') == 2 + 1 and 'g-needs_reassessment' not in after
    both = runtime.withdrawn_task(step.task, ['m03', 'm04'])
    flagged = graph.argument_map(LATTICE_RUN, both, runtime.evidence_update(both, step.work).work, previous=step.work)
    assert flagged.count('g-a broken') == 4 + 1 and flagged.count('g-needs_reassessment') == 2
    assert flagged.count('class="g-m gone"') == 2


def test_the_map_keeps_every_record_in_the_same_place():
    run = records.load_run(DEFAULT_RUN)
    order, measurements = graph.run_order(run)
    tops = {}
    for step in run.steps:
        html = graph.argument_map(run.id, step.task, step.work, order=order, measurements=measurements)
        for identifier, top in re.findall(r'style="top:([\d.]+)px" title="[^"]*">.*?<summary>([^<]+)</summary>', html):
            pass
        for top, code in re.findall(r'class="g-c[^"]*" style="top:([\d.]+)px".*?<summary>([^<]+)</summary>', html, flags=re.S):
            assert tops.setdefault(code, top) == top
    assert len(tops) == 14


def test_the_rounds_track_names_each_rounds_evidence_event_and_marks_the_step():
    run = records.load_run(DEFAULT_RUN)
    events = [plain.event_summary(steps(DEFAULT_RUN, n)[0].task) for n in range(3)]
    assert events == ['gives Measurements 1 and 2: ⟨E⟩ = 3, ⟨E²⟩ = 18.75', 'adds Measurement 3: ⟨E⁴⟩ = 2421.5625',
                      'withdraws Measurement 3']
    step = steps(DEFAULT_RUN, 1)[3]
    html = views.rounds_html(run, step.index)
    assert len(re.findall(r'class="round( now)?" style', html)) == 3 and html.count('class="round now"') == 1
    assert html.count('class="r-step ') == len(run.steps) and len(re.findall(r'class="r-step \w+ now"', html)) == 1
    assert 'model works' in html and 'step 8 of 14' in html and '>evidence<' in html
    optical = records.load_run('optical-retained-gpt62-rep0')
    assert 'corrects Measurement 2' in plain.event_summary([s for s in optical.steps if s.round == 2][0].task)


def test_the_problem_is_typeset_from_the_recorded_text():
    run = records.load_run(DEFAULT_RUN)
    step = steps(DEFAULT_RUN, 2)[1]
    text = views.problem_md(run, step.task)
    contract = step.task['public_inputs']['contract']
    assert '**As given to the model.**' in text and contract['research_question'] in text
    assert r'$(2\pi\Theta)^{-3/2}' in text and r'**Target:** $\langle E^3\rangle$' in text
    assert r'(1) $\langle E\rangle = 3$' in text and '(3) withdrawn' in text


# --- Accessibility: contrast of the colour pairs the stylesheet uses (WCAG 2.2 AA) -----------------

def _luminance(colour: str) -> float:
    channels = [int(colour.lstrip('#')[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(first: str, second: str) -> float:
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


TEXT_PAIRS = [('#1c1b19', '#ffffff'), ('#3f3d39', '#ffffff'), ('#6f6c66', '#ffffff'), ('#6f6c66', '#f6f6f4'),
              ('#4a4538', '#f0efeb'), ('#174a6d', '#e4eef6'), ('#174a6d', '#ffffff'), ('#1f5a41', '#e3f0e9'),
              ('#1f6b4a', '#ffffff'), ('#a3331f', '#ffffff'), ('#a3331f', '#fcefe6'), ('#a3331f', '#f9e4da'),
              ('#76716a', '#ffffff'), ('#ffffff', '#1c1b19'), ('#6b5d47', '#ffffff')]
MARK_PAIRS = [('#5f8fc4', '#ffffff'), ('#ffffff', '#2e8b62'), ('#ffffff', '#857f76'), ('#ffffff', '#d2642f'), ('#0b0b0b', '#e3aa3a'),
              ('#ffffff', '#c2413c'), ('#ffffff', '#1f5f8b'), ('#8c877e', '#ffffff')]


def test_text_and_marks_meet_wcag_contrast():
    css = Path(records.__file__).with_name('style.css').read_text(encoding='utf-8').lower()
    for foreground, background in TEXT_PAIRS:
        assert foreground in css and _contrast(foreground, background) >= 4.5, (foreground, background)
    for foreground, background in MARK_PAIRS:
        assert foreground in css and _contrast(foreground, background) >= 3, (foreground, background)
    assert 'opacity: .55' not in css      # dimming was the one way text slipped under 4.5:1


def test_the_start_sequence_shows_its_progress_and_formats_numbers_one_way():
    from app.demo import start
    assert [start.stepper_html(n).count('class="done"') for n in range(3)] == [0, 1, 2]
    assert all(start.stepper_html(n).count('aria-current="step"') == 1 for n in range(3))
    html = start.introduction_html(start.BY_KEY['lattice'], added=True)
    assert '9/2 − √3 ≈ 2.768' in html and '9/2 − 3√3/2 ≈ 1.902' in html and '2.767949' not in html


def test_a_panel_shown_after_loading_is_not_left_dimmed():
    """The Timeline is hidden while the page loads; Gradio would leave it at one-fifth opacity."""
    css = Path(records.__file__).with_name('style.css').read_text(encoding='utf-8')
    assert '.demo-html .html-container.pending { opacity: 1 !important; }' in css


def test_the_first_screen_draws_each_mixture_from_its_own_numbers():
    """Circles sit at the temperatures, their areas are the shares, and the marked average is the mixture's own."""
    from app.demo import start
    html = start.introduction_html(start.BY_KEY['thermal'])
    assert html.count('class="t-axis"') == 2 and html.count('class="t-mean"') == 2
    for cold, hot, weight in start.THERMAL_MIXTURES:
        mean = weight * cold + (1 - weight) * hot
        assert mean == 2                                    # both balance where Measurement 1 puts them
        assert f'average temperature {start._decimal(mean)}"' in html
        for share in (weight, 1 - weight):
            assert f'--d:{89 * float(share) ** .5:.1f}px' in html and f'>{start._decimal(share * 100)}%</span>' in html
    positions = re.findall(r'class="t-mean" style="--x:([\d.]+)%"', html)
    assert len(set(positions)) == 1                         # the same place on both axes
    assert 'Measurement 1' in html and 'Measurement 2' in html and 'class="m-chip"' in html
    springs = start.introduction_html(start.BY_KEY['lattice'])
    assert springs.count('class="k-row"') == 6 and 'flex:1.5' in springs


def test_back_is_one_step_and_never_depends_on_a_hidden_button():
    source = Path(records.__file__).with_name('app.py').read_text(encoding='utf-8')
    assert 'max(phase - 1, 0)' in source and "gr.Button('← Back', scale=0" in source
    css = Path(records.__file__).with_name('style.css').read_text(encoding='utf-8')
    assert '#start-tab:has(ol.stepper li.now:first-child) #start-back { display: none !important; }' in css
