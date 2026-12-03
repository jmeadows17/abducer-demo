# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Turn records and runtime results into tables and Markdown. Display only."""
from __future__ import annotations

import json
import re

from . import plain as words
from .graph import argument_map, run_order
from .records import Run, Step
from .statements import math, plain, typeset

BADGES = {
    'input': ('recorded', 'Recorded · task input'),
    'model': ('recorded', 'Recorded model output'),
    'runtime': ('recorded', 'Recorded runtime output'),
    'arithmetic': ('recorded', 'Exact arithmetic · precomputed by the exporter'),
    'live': ('live', 'Computed now by the runtime'),
}
# Glyphs keep each status readable without colour.
STATUS = {
    'supported': ('✓', 'supported'), 'conditional': ('~', 'conditional'),
    'needs_reassessment': ('!', 'flagged'), 'rejected': ('✕', 'rejected'),
    'superseded': ('↷', 'replaced'),
    'active': ('?', 'open'), 'resolved': ('✓', 'answered'), 'retired': ('–', 'closed'),
}
CLAIM_STATUSES = ('supported', 'conditional', 'needs_reassessment', 'rejected', 'superseded')
SHORT = {'before_bootstrap': 'start', 'before_evidence_update': 'start', 'after_evidence_update': 'evidence',
         'after_reassessment': 'assess', 'after_ordinary_activity': 'activity',
         'after_response_presentation_check': 'final', 'after_unavailable_read': 'read',
         'after_answer_check_unavailable': 'check', 'after_answer_reassessment_unavailable': 'check'}
TAG = {'start': '·', 'evidence': 'E', 'assess': 'A', 'activity': 'W', 'final': 'F', 'read': 'R', 'check': 'C'}
MAX_CHANGES = 6
LAG_NOTE = 'The work state changes at the next assessment.'


def badge(kind: str) -> str:
    style, text = BADGES[kind]
    return f'<span class="badge badge-{style}">{text}</span>'


def popover(title: str, text) -> str:
    """Long recorded text, opened on demand over the page rather than lengthening it."""
    return (f'<details class="pop"><summary>{plain(title)}</summary>'
            f'<div class="pop-body">{plain(text)}</div></details>')


def short(text: str, limit: int = 110) -> str:
    first = re.split(r'(?<=[.;])\s', text, maxsplit=1)[0]
    return first if len(first) <= limit else first[:limit].rsplit(' ', 1)[0] + '…'


SHORT_STATUS = {'needs_reassessment': 'flagged'}


def chip(status: str, kind: str = 'claim', short: bool = False) -> str:
    glyph, text = STATUS.get(status, ('?', status))
    if short:
        text = SHORT_STATUS.get(status, text)
    return f'<span class="chip chip-{kind}-{status}"><span class="glyph">{glyph}</span> {plain(text)}</span>'


def panel(kind: str, title: str, body: str) -> str:
    return f'<div class="panel"><div class="panel-head"><h3>{plain(title)}</h3>{badge(kind)}</div>{body}</div>'


def note(text: str) -> str:
    return f'<p class="quiet">{plain(text)}</p>'


# --- Task ---------------------------------------------------------------------

def evidence_events(task: dict) -> str:
    """One line for the evidence event that opened this round."""
    parts = []
    for event in task['public_inputs']['observations'][-1].get('events', []):
        operation = event['operation']
        if operation == 'add':
            parts.append('adds ' + ', '.join(o['id'] for o in event['observations']))
        elif operation == 'withdraw':
            parts.append('withdraws ' + ', '.join(event['ids']))
        elif operation == 'replace':
            parts.append(f"replaces the value of {event['id']}")
        elif operation == 'none':
            parts.append('no change')
        else:
            parts.append(operation)
    adds = [p[5:] for p in parts if p.startswith('adds ')]
    rest = [p for p in parts if not p.startswith('adds ')]
    return '; '.join((['adds ' + ', '.join(adds)] if adds else []) + rest) or 'no event recorded'


def question_md(task: dict) -> str:
    contract = task['public_inputs'].get('contract', {})
    lines = [f"**{task['topic']}.** {contract.get('background', task['commitments'][0])}", '',
             f"**Question.** {contract.get('research_question', task['statement'])}", '']
    if contract.get('target'):
        lines += [f"**Fixed target.** {contract['target']}", '']
    return typeset('\n'.join(lines))


def ledger_md(task: dict) -> str:
    envelope = task['public_inputs']['observations'][-1]
    rows = ['| ID | Kind | Quantity | Value | Status | Revision |', '|---|---|---|---|---|---|']
    for row in envelope['ledger']:
        status = row['status'] if row['status'] == 'active' else f"**{row['status']}**"
        rows.append(f"| `{row['id']}` | {row['kind']} | {math(row['inputs']['symbol'])} | {row['value']} "
                    f"| {status} | {row.get('revision', 0)} |")
    return (f"Round {task['evidence_round']} ledger: {evidence_events(task)}.\n\n" + '\n'.join(rows))


# --- Work state ---------------------------------------------------------------

def _ids(support: dict, current: set[str]) -> str:
    cells = [f'<span class="evidence{"" if key in current else " gone"}">{plain(key)}</span>'
             for key in support['evidence_ids']]
    return '<span class="set">{' + ', '.join(cells) + '}</span>' if cells else '<span class="set">{ } deduction</span>'


def support_cell(claim: dict, current: set[str], arguments: bool = True) -> str:
    if not claim['support_sets']:
        return '<span class="quiet">none</span>'
    rows = []
    for support in claim['support_sets']:
        argument = (f'<details><summary>argument</summary>{plain(support["argument"])}</details>'
                    if arguments else '')
        rows.append(f'<div class="support">{_ids(support, current)}{argument}</div>')
    return ''.join(rows)


def claims_html(work: dict | None) -> str:
    if not work or not work['claims']:
        return note('No claims are recorded at this checkpoint.')
    current = set(work['evidence'])
    rows = []
    for claim in work['claims']:
        rows.append(
            f'<tr><td class="id">{plain(claim["id"])}<div class="quiet">{plain(claim["kind"])}</div></td>'
            f'<td>{chip(claim["status"])}</td>'
            f'<td>{plain(claim["statement"])}<div class="reason">{plain(claim["reason"])}</div></td>'
            f'<td>{support_cell(claim, current)}</td></tr>')
    return ('<table class="records"><thead><tr><th>Claim</th><th>Status</th><th>Statement and latest reason</th>'
            '<th>Support sets (alternatives)</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>'
            + note('Each support set is one sufficient argument with the evidence it cites. '
                   'Struck-through IDs are no longer current evidence.'))


def investigations_html(work: dict | None) -> str:
    if not work or not work['investigations']:
        return note('No investigation is recorded at this checkpoint.')
    rows = [f'<tr><td class="id">{plain(i["id"])}</td><td>{chip(i["status"], "investigation")}</td>'
            f'<td>{plain(i["scope"])}</td><td>{plain(i["return_condition"])}</td><td>{plain(i["reason"])}</td></tr>'
            for i in work['investigations']]
    return ('<table class="records"><thead><tr><th>Investigation</th><th>Status</th><th>Scope</th>'
            '<th>Return condition</th><th>Latest reason</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>')



def differences(before: dict | None, after: dict | None, run_id: str | None = None) -> list[str]:
    """Plain statements of what differs between two recorded or returned work states."""
    if not after:
        return []
    name = lambda record: plain(words.title(run_id, record)[0]) if run_id else plain(record['id'])
    old_claims = {c['id']: c for c in (before or {}).get('claims', [])}
    old_questions = {i['id']: i for i in (before or {}).get('investigations', [])}
    lines = []
    for claim in after['claims']:
        old = old_claims.get(claim['id'])
        if old is None:
            lines.append(f'New: <b>{name(claim)}</b> {chip(claim["status"])}')
        elif old['status'] != claim['status']:
            lines.append(f'<b>{name(claim)}</b>: {chip(old["status"])} → {chip(claim["status"])}')
        elif [s['evidence_ids'] for s in old['support_sets']] != [s['evidence_ids'] for s in claim['support_sets']]:
            lines.append(f'<b>{name(claim)}</b>: its arguments changed')
    for question in after['investigations']:
        old = old_questions.get(question['id'])
        if old is None:
            lines.append(f'New open question: <b>{name(question)}</b>')
        elif old['status'] != question['status']:
            lines.append(f'Question <b>{name(question)}</b>: {chip(old["status"], "investigation")}'
                         f' → {chip(question["status"], "investigation")}')
    return lines


def _sets(sets: list[list[str]]) -> str:
    return ' or '.join('{' + ', '.join(s) + '}' for s in sets) if sets else 'none'



def changes_html(run: Run, previous: Step | None, step: Step) -> str:
    lines = differences(previous.work if previous else None, step.work, run.id)
    body = ''
    if lines:
        shown, more = lines[:MAX_CHANGES], len(lines) - MAX_CHANGES
        body += '<ul class="changes">' + ''.join(f'<li>{line}</li>' for line in shown) + '</ul>'
        if more > 0:
            body += note(f'and {more} more; see the map.')
    else:
        body += note('No conclusion changed.')
    return panel(step.author if step.author == 'model' else 'runtime', 'Changed at this step', body)



STEP_SHORT = {
    'before_bootstrap': 'empty start', 'before_evidence_update': 'carried over',
    'after_evidence_update': 'evidence', 'after_reassessment': 'model reviews',
    'after_ordinary_activity': 'model works', 'after_response_presentation_check': 'answer',
    'after_unavailable_read': 'reading unavailable', 'after_answer_check_unavailable': 'check unavailable',
    'after_answer_reassessment_unavailable': 'review unavailable',
}


def _step_name(step: Step) -> str:
    if step.boundary == 'after_ordinary_activity' and step.activity and not step.activity['action'].get('investigation_ids'):
        return 'model checks'
    return STEP_SHORT.get(step.boundary, step.boundary)


def rounds_html(run: Run, current: int | None, narration: bool = True, only_round: int | None = None) -> str:
    """The task as it unfolds: rounds, the evidence event that opens each, and the steps inside each.

    ``current`` is the step shown; steps before it are done. Without it, ``only_round`` marks one round.
    """
    now = run.steps[current] if current is not None else None
    cards = ''
    for number in sorted({s.round for s in run.steps}):
        steps = [s for s in run.steps if s.round == number]
        active = (now is not None and now.round == number) or only_round == number
        chips = ''
        for step in steps:
            state = ('now' if now is not None and step.index == now.index else
                     'done' if now is not None and step.index < now.index else '')
            chips += (f'<span class="r-step {step.author} {state}" title="{plain(words.STEP.get(step.boundary, ""))}">'
                      f'{plain(_step_name(step))}</span>')
        cards += (f'<div class="round{" now" if active else ""}" style="flex:{len(steps)} 1 0">'
                  f'<div class="r-head"><b>Round {number}</b><span title="{plain(words.event_summary(steps[0].task))}">'
                  f'{plain(words.event_summary(steps[0].task))}</span></div><div class="r-steps">{chips}</div></div>')
    told = ''
    if narration and now is not None:
        previous = run.steps[now.index - 1] if now.index else None
        author = ('<span class="author author-runtime">runtime</span>' if now.author == 'runtime'
                  else '<span class="author author-model">model, recorded</span>')
        sentence = words.narrate(run.id, now.boundary, now.task, previous.work if previous else None, now.work, now.activity)
        cost = (f'{now.model_calls} model call{"s" if now.model_calls != 1 else ""}, {now.tokens:,} tokens this round · '
                if now.tokens else '')
        told = (f'<div class="r-now" title="{plain(cost)}checkpoint {plain(now.boundary)} · {plain(run.meta["note"])}">{author}'
                f'<span class="narration one-line">{plain(sentence)}</span>'
                f'<span class="step-count">step {now.index + 1} of {len(run.steps)}</span></div>')
    return f'<div class="rounds-box"><div class="rounds">{cards}</div>{told}</div>'


def problem_md(run: Run, task: dict, measurements: bool = True) -> str:
    """The problem, typeset: our one-line gloss, then the text and symbols the model was given."""
    contract = task['public_inputs'].get('contract', {})
    what, unknown, _ = words.PRIMER.get(run.meta['problem'], ('', '', ''))
    rows = []
    for row in task['public_inputs']['observations'][-1]['ledger']:
        label = words.measurement(row)
        number = label['name'].replace('Measurement ', '')
        equation = f"${row['inputs']['symbol']} = {label['value']}$"
        rows.append(f'({number}) {equation}' if row['status'] == 'active' else f'({number}) withdrawn')
    lines = [f'{what} **{unknown}**', '',
             f"**As given to the model.** {contract.get('background', task['commitments'][0])}", '',
             f"**Asked.** {contract.get('research_question', task['statement'])} "
             + (f"**Target:** {contract['target']}" if contract.get('target') else '')]
    if measurements:
        lines += ['', '**Measurements now.** ' + ' · '.join(rows)]
    return typeset('\n'.join(lines))


def _target(target: dict) -> str:
    if target.get('status') == 'point':
        return f"point {target['value']}"
    if target.get('status') == 'range':
        left = '[' if target.get('lower_closed') else '('
        right = ']' if target.get('upper_closed') else ')'
        low = '−∞' if target.get('lower') is None else target['lower']
        high = '∞' if target.get('upper') is None else target['upper']
        return f'range {left}{low}, {high}{right}'
    return str(target.get('status'))


def detail_html(run: Run, step: Step) -> str:
    """The recorded activity or answer that belongs to this step, if any."""
    blocks = []
    if step.activity:
        action = step.activity['action']
        value = step.activity.get('value', {})
        scope = ', '.join(action['investigation_ids']) or 'none (answer check)'
        outcome = f' Outcome: <b>{plain(value["outcome"])}</b>.' if 'outcome' in value else ''
        body = (f'<p><b>{plain(action["kind"])}</b> — {plain(action["goal"])}<br>'
                f'Bound to investigation: <b>{plain(scope)}</b>.{outcome}</p>'
                f'{popover("Recorded result", value.get("result", ""))}')
        blocks.append(panel('model', 'Activity completed at this step', body))
    if step.last_in_round:
        result = run.rounds[step.round].result
        response = result['response']
        check = result.get('answer_check') or {}
        checked = (f' Same-model answer check: <b>{plain(check.get("outcome", check.get("status")))}</b>.'
                   if check.get('status') not in (None, 'not_applicable') else '')
        body = (f'<p>Answer status: <b>{plain(result["answer_status"])}</b>. '
                f'Target: <b>{plain(_target(response.get("target", {})))}</b>.{checked}</p>'
                f'<p class="clamp">{plain(result["assessment"])}</p>'
                f'<div class="pops">{popover("Recorded reasoning", response.get("reasoning", ""))}'
                + (popover('Revision note', response['revision']) if response.get('revision') else '')
                + '</div>')
        blocks.append(panel('model', f'Answer delivered at the end of round {step.round}', body))
    return ''.join(blocks)


def status_grid_html(run: Run, current: int) -> str:
    """Claims and investigations by checkpoint, read from the records."""
    claims, investigations = [], []
    for step in run.steps:
        for collection, seen in ((step.work or {}).get('claims', []), claims), \
                                ((step.work or {}).get('investigations', []), investigations):
            for record in collection:
                if record['id'] not in seen:
                    seen.append(record['id'])
    if not claims:
        return note('This run records no claims.')
    head_rounds, head_steps = '', ''
    for number in sorted({s.round for s in run.steps}):
        steps = [s for s in run.steps if s.round == number]
        head_rounds += (f'<th colspan="{len(steps)}" class="round">Round {number}'
                        f'<div class="quiet">{plain(evidence_events(steps[0].task))}</div></th>')
    for step in run.steps:
        classes = 'col' + (' now' if step.index == current else '') + (' first' if step.number == 0 else '')
        head_steps += (f'<th class="{classes}" title="{plain(step.label)}">'
                       f'<span class="who who-{step.author}">{plain(SHORT.get(step.boundary, step.boundary))}</span></th>')

    def row(identifier: str, kind: str) -> str:
        cells = ''
        for step in run.steps:
            records = (step.work or {}).get('claims' if kind == 'claim' else 'investigations', [])
            record = next((r for r in records if r['id'] == identifier), None)
            classes = 'cell' + (' now' if step.index == current else '') + (' first' if step.number == 0 else '')
            if record is None:
                cells += f'<td class="{classes}"></td>'
                continue
            glyph, text = STATUS.get(record['status'], ('?', record['status']))
            cells += (f'<td class="{classes}"><span class="mark mark-{kind}-{record["status"]}" '
                      f'title="{plain(identifier)} · {plain(text)} · {plain(step.label)}">{glyph}</span></td>')
        return f'<tr><th class="row">{plain(identifier)}</th>{cells}</tr>'

    body = ''.join(row(c, 'claim') for c in claims)
    if investigations:
        body += f'<tr class="divider"><th colspan="{len(run.steps) + 1}">Investigations</th></tr>'
        body += ''.join(row(i, 'investigation') for i in investigations)
    used = {r['status'] for s in run.steps for r in (s.work or {}).get('claims', [])}
    legend = ''.join(f'<span class="key"><span class="mark mark-claim-{s}">{STATUS[s][0]}</span> {STATUS[s][1]}</span>'
                     for s in CLAIM_STATUSES if s in used)
    if investigations:
        used = {r['status'] for s in run.steps for r in (s.work or {}).get('investigations', [])}
        legend += ''.join(f'<span class="key"><span class="mark mark-investigation-{s}">{STATUS[s][0]}</span> '
                          f'investigation {STATUS[s][1]}</span>' for s in ('active', 'resolved', 'retired') if s in used)
    legend += ('<span class="key"><span class="who who-runtime">evidence</span> runtime step</span>'
               '<span class="key"><span class="who who-model">assess</span> model step</span>')
    return panel('model', 'Status of every claim at every checkpoint',
                 f'<div class="grid-scroll"><table class="grid"><thead><tr><th></th>{head_rounds}</tr>'
                 f'<tr><th></th>{head_steps}</tr></thead><tbody>{body}</tbody></table></div>'
                 f'<div class="legend">{legend}</div>'
                 + note('Statuses after an evidence step are set by the runtime; all others are the model\'s '
                        'recorded assessments. The shaded column is the current checkpoint.'))


# --- Withdraw evidence ----------------------------------------------------------


def withdrawal_html(run_id: str, task: dict, before: dict, after: dict, seconds: float, ids: list[str],
                    task_note: str, identical: bool | None) -> str:
    update = after['evidence_update']
    names = words.measurement_names(task)
    flagged = update['lost_all_support']
    used = [c for c in before['claims'] if any(k in ids for s in c['support_sets'] for k in s['evidence_ids'])]
    if flagged:
        verdict = (f'<b>{len(flagged)} conclusion{"s" if len(flagged) != 1 else ""} flagged.</b> Every argument for '
                   f'{"it" if len(flagged) == 1 else "each"} uses a withdrawn measurement.')
    elif used:
        verdict = '<b>Nothing flagged.</b> Every conclusion that used it has another argument that still holds.'
    else:
        verdict = '<b>Nothing flagged.</b> No conclusion uses it.'
    match = ''
    if identical is not None:
        match = ('<p class="match">✓ Equal in every field to the recorded checkpoint.</p>' if identical else
                 '<p class="mismatch">Differs from the recorded checkpoint for this withdrawal.</p>')
    withdrawn = words.spell(ids, names)
    body = (f'<p title="{plain(task_note)}">{plain(withdrawn[0].upper() + withdrawn[1:])} withdrawn. {verdict}</p>'
            f'<p class="fine" title="seed_work returned lost_all_support = {plain(json.dumps(flagged))}">'
            f'Abducer’s runtime · {seconds * 1000:.2f} ms · no model call</p>{match}'
            + argument_map(run_id, task, after, previous=before, row=26.7, hide=('superseded', 'rejected')))
    return panel('live', 'What follows', body)



def recorded_reassessment_html(run_id: str, update: Step, reassessed: Step) -> str:
    rows = change_rows(run_id, update.work, reassessed.work)
    body = f'<ul class="next">{rows}</ul>' if rows else note('The model changed nothing.')
    return panel('model', f'What the model did next (round {reassessed.round})', body)



def model_changes(before: dict, after: dict) -> list[tuple[str, dict]]:
    """The model's changes after a runtime step, in reading order: (what happened, the record)."""
    old = {c['id']: c for c in before['claims']}
    changes = []
    for claim in after['claims']:
        was = old.get(claim['id'])
        if was is None:
            changes.append(('New', claim))
        elif was['status'] != claim['status'] and claim['status'] == 'superseded':
            changes.append(('Replaced', claim))
        elif was['status'] != claim['status'] and claim['status'] == 'rejected':
            changes.append(('Rejected', claim))
        elif was['status'] != claim['status'] and claim['status'] == 'supported':
            # "Again" only when the record shows it had lost its standing.
            changes.append(('Supported again' if was['status'] in ('superseded', 'needs_reassessment', 'rejected')
                            else 'Now supported', claim))
        elif was['status'] != claim['status']:
            changes.append((f'Now {STATUS.get(claim["status"], ("", claim["status"]))[1]}', claim))
        elif [s['evidence_ids'] for s in was['support_sets']] != [s['evidence_ids'] for s in claim['support_sets']]:
            changes.append(('Arguments revised', claim))
    old_questions = {i['id']: i['status'] for i in before['investigations']}
    for question in after['investigations']:
        if old_questions.get(question['id']) != question['status']:
            changes.append((f'Question {STATUS.get(question["status"], ("", question["status"]))[1]}', question))
    return changes


def change_rows(run_id: str, before: dict, after: dict) -> str:
    """One line per kind of change: a single record by its title, several as a count (titles on hover)."""
    groups: dict[str, list[dict]] = {}
    for what, record in model_changes(before, after):
        groups.setdefault(what, []).append(record)
    rows = ''
    for what, records in groups.items():
        titles = [words.title(run_id, r)[0] for r in records]
        shown = titles[0] if len(titles) == 1 else f'{len(titles)} conclusions'
        rows += (f'<li title="{plain(" · ".join(titles))}"><span class="k">{plain(what)}</span>'
                 f'<span class="v">{plain(shown)}</span></li>')
    return rows


def no_recorded_reassessment_html() -> str:
    return panel('model', 'What the model did next',
                 note('No model reassessment was recorded for this withdrawal.'))


# --- Runtime rules ---------------------------------------------------------------

def _trim(value, limit: int = 72):
    """The submitted edit with long texts shortened for display; the runtime received them in full."""
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + '…'
    if isinstance(value, list):
        return [_trim(v, limit) for v in value]
    if isinstance(value, dict):
        return {k: _trim(v, limit) for k, v in value.items()}
    return value


def attempt_html(title: str, where: str, moved: str, attempt) -> str:
    if not attempt.applicable:
        return panel('live', title, f'<p>{plain(attempt.summary)}</p>')
    edit = f'<pre class="edit">{plain(json.dumps(_trim(attempt.edit), indent=1, ensure_ascii=False))}</pre>'
    if attempt.accepted:
        lines = differences(attempt.before, attempt.after)
        response = ('<p class="accepted">Accepted.</p><ul class="changes">'
                    + ''.join(f'<li>{line}</li>' for line in lines) + '</ul>')
    else:
        response = f'<p class="rejected">Rejected: “{plain(attempt.message)}”</p>'
    moved = f'<p class="quiet">{plain(moved)}</p>' if moved else ''
    return panel('live', title,
                 f'{moved}<p class="quiet one-line">At: {plain(where)}</p><p>{plain(attempt.summary)}</p>{edit}'
                 f'<p><b>Runtime response</b> · <code>materialize_assessment</code></p>{response}'
                 + note('Nothing is saved.'))


# --- Retained and reset -------------------------------------------------------------

def _mark_slip(text: str) -> str:
    return re.sub(r'3 ?\+ ?4 ?\+ ?1 ?= ?6', lambda m: f'<mark>{m[0]}</mark>', plain(text))


def _answer(entry: dict, correct: dict) -> str:
    value = entry['target'].get('value')
    verdict = (f'<span class="accepted">equals {plain(correct["expression"])}</span>' if entry['target_matches_correct']
               else f'<span class="rejected">not {plain(correct["expression"])} ≈ {correct["value"]:.4f}</span>')
    judged = {True: 'valid', False: 'not valid', None: 'unresolved'}[entry['evaluation_valid']]
    return (f'<p>Target reported: <b>{value:.4f}</b>, {verdict}.<br>'
            f'<span class="quiet">Evaluation verdict (two model critics): {judged}.</span></p>')


def _claims(claims: list[dict], title: str) -> str:
    rows = ''.join(f'<tr><td class="id">{plain(c["id"])}</td><td>{chip(c["status"])}</td>'
                   f'<td>{plain(_sets(c["support"]))}</td></tr>' for c in claims)
    return (f'<p class="quiet">{plain(title)}</p><table class="records compact"><thead><tr><th>Conclusion</th>'
            f'<th>Status</th><th>Arguments</th></tr></thead><tbody>{rows}</tbody></table>')


def comparison_columns(data: dict, repetition: int) -> tuple[str, str, str]:
    correct = data['correct_target']
    pick = lambda name: next(e for e in data['columns'][name] if e['repetition'] == repetition)
    direct, reset, retained = pick('direct'), pick('reset'), pick('retained')
    reasoning = lambda e: (f'<details class="pop"><summary>Recorded answer</summary>'
                           f'<div class="pop-body">{_mark_slip(e["reasoning"])}</div></details>')
    total = lambda name: data['columns'][name + '_all_rounds']
    direct_html = panel('model', 'Direct', _answer(direct, correct) + reasoning(direct) + note(
        f'One model call, nothing recorded. Answer correct in '
        f'{"all " if total("direct")["target_correct_in_all"] else "not all "}{total("direct")["answers"]} '
        'GPT-6.2 lattice answers.'))
    check = reset['check']
    repeats = ('It repeats the false line <mark>3 + 4 + 1 = 6</mark>.' if check['repeats_3_4_1_6'] else '')
    reset_html = panel('model', 'Reset Abducer', _answer(reset, correct)
                       + f'<p>The answer check returned <b>{plain(check["outcome"])}</b>. {repeats}</p>'
                       + reasoning(reset)
                       + f'<details class="pop"><summary>Recorded answer check</summary>'
                         f'<div class="pop-body">{_mark_slip(check["result"])}</div></details>'
                       + _claims(reset['claims'], 'Conclusions at the end of the round')
                       + note('Starts every round from nothing and derives the spring strengths again.'))
    retained_html = panel('model', 'Retained Abducer', _answer(retained, correct)
                          + f'<p>The answer check returned <b>{plain(retained["check"]["outcome"])}</b>.</p>'
                          + reasoning(retained)
                          + _claims(retained['claims_before_withdrawal'], 'Conclusions before measurement 4 was withdrawn')
                          + _claims(retained['claims'], 'Conclusions at the end of the round')
                          + note('Carries its conclusions forward. The argument that does not use measurement 4 still holds.'))
    return direct_html, reset_html, retained_html


def substitution_md(data: dict) -> str:
    symbols = [math(row['symbol']) for row in data['ledger'] if row['status'] == 'active']
    head = '| Coupling triple $(K_1, K_2, K_3)$ | ' + ' | '.join(
        f'{s} $= {v}$' for s, v in zip(symbols, data['ledger_expected'])) + ' |'
    rows = [head, '|---|' + '---|' * len(symbols)]
    for row in data['substitution']:
        cells = ' | '.join(f"{v} {'✓' if ok else '✗ **wrong**'}" for v, ok in zip(row['values'], row['matches']))
        rows.append(f"| ({', '.join(row['triple'])}) — {row['label']} | {cells} |")
    return ('Exact substitution of both triples into the active round-1 ledger, using '
            '$\\omega^2(q)=2\\sum_j K_j(1-\\cos jq)$:\n\n' + '\n'.join(rows))


# --- Compact forms for the single-screen layout ------------------------------------------

def _compact_sets(claim: dict, current: set[str]) -> str:
    """Support sets as small chips: alternatives separated by 'or', withdrawn IDs struck through."""
    groups = []
    for support in claim['support_sets']:
        ids = support['evidence_ids']
        inner = ' '.join(f'<span class="ev{"" if k in current else " ev-gone"}">{plain(k)}</span>' for k in ids)
        dead = any(k not in current for k in ids)
        groups.append(f'<span class="set{" set-dead" if dead else ""}" title="{plain(support["argument"])}">'
                      f'{inner or "deduction"}</span>')
    return '<span class="or">or</span>'.join(groups) or '<span class="quiet">—</span>'


def board_html(run: Run, current: int) -> str:
    """Claims and investigations as one board: statement, current support, and status at every checkpoint.

    Replaces separate claim, investigation and grid views so a whole run fits one screen.
    """
    now = run.steps[current]
    claims: dict[str, dict] = {}
    investigations: dict[str, dict] = {}
    for step in run.steps:
        for record in (step.work or {}).get('claims', []):
            claims.setdefault(record['id'], record)
        for record in (step.work or {}).get('investigations', []):
            investigations.setdefault(record['id'], record)
    if not claims:
        return note('This run records no claims.')
    present = {c['id']: c for c in (now.work or {}).get('claims', [])}
    evidence = set((now.work or {}).get('evidence', {}))

    rounds, tags = '', ''
    for number in sorted({s.round for s in run.steps}):
        steps = [s for s in run.steps if s.round == number]
        rounds += (f'<th colspan="{len(steps)}" class="round" title="{plain(evidence_events(steps[0].task))}">'
                   f'R{number} <span class="quiet">{plain(evidence_events(steps[0].task))}</span></th>')
    for step in run.steps:
        cls = 'col' + (' now' if step.index == current else '') + (' first' if step.number == 0 else '')
        letter = TAG.get(SHORT.get(step.boundary, ''), '?')
        tags += (f'<th class="{cls}" title="{plain(step.label)}"><span class="who who-{step.author}">'
                 f'{plain(letter)}</span></th>')

    def cells(identifier: str, kind: str) -> str:
        out = ''
        for step in run.steps:
            records = (step.work or {}).get('claims' if kind == 'claim' else 'investigations', [])
            record = next((r for r in records if r['id'] == identifier), None)
            cls = 'cell' + (' now' if step.index == current else '') + (' first' if step.number == 0 else '')
            if record is None:
                out += f'<td class="{cls}"></td>'
                continue
            glyph, text = STATUS.get(record['status'], ('?', record['status']))
            out += (f'<td class="{cls}"><span class="mark mark-{kind}-{record["status"]}" '
                    f'title="{plain(identifier)} · {plain(text)} · {plain(step.label)}">{glyph}</span></td>')
        return out

    body = ''
    for identifier, claim in claims.items():
        live = present.get(identifier)
        cls = '' if live else ' class="absent"'
        support = _compact_sets(live, evidence) if live else ''
        body += (f'<tr{cls}><td class="bid" title="{plain(identifier)} ({plain(claim["kind"])})">{plain(identifier)}</td>'
                 f'<td class="bstmt" title="{plain(claim["statement"])}">{plain(words.title(run.id, claim)[0])}</td>'
                 f'<td class="bsup">{support}</td>{cells(identifier, "claim")}</tr>')
    for identifier, inv in investigations.items():
        body += (f'<tr class="inv"><td class="bid" title="{plain(identifier)}">{plain(identifier)}</td>'
                 f'<td class="bstmt" title="Scope: {plain(inv["scope"])}&#10;Return condition: '
                 f'{plain(inv["return_condition"])}"><i>Open question.</i> {plain(words.title(run.id, inv)[0])}</td>'
                 f'<td class="bsup"></td>{cells(identifier, "investigation")}</tr>')
    used = {r['status'] for s in run.steps for r in (s.work or {}).get('claims', [])}
    legend = ''.join(f'<span class="key"><span class="mark mark-claim-{st}">{STATUS[st][0]}</span> {STATUS[st][1]}</span>'
                     for st in CLAIM_STATUSES if st in used)
    if investigations:
        legend += '<span class="key"><span class="mark mark-investigation-active">?</span> open question</span>'
    letters = {TAG.get(SHORT.get(s.boundary, ''), '?') for s in run.steps}
    names = (('·', 'round start'), ('E', 'evidence changes'), ('A', 'model reviews'), ('W', 'model works'),
             ('F', 'answer written'), ('C', 'check'), ('R', 'reading'))
    legend += ('<span class="key steps">' + ' '.join(f'<b>{l}</b> {n}' for l, n in names if l in letters)
               + '; <span class="who who-runtime">blue</span> runtime, <span class="who who-model">tan</span> model</span>'
               '<span class="key quiet">Hover for the full text.</span>')
    return ('<table class="board"><colgroup><col class="c-id"><col class="c-stmt"><col class="c-sup">'
            + '<col class="c-cell">' * len(run.steps) + '</colgroup>'
            f'<thead><tr><th class="h" rowspan="2">Code</th><th class="h" rowspan="2">Conclusion</th>'
            f'<th class="h" rowspan="2">Arguments now</th>{rounds}</tr><tr>{tags}</tr></thead>'
            f'<tbody>{body}</tbody></table><div class="legend">{legend}</div>')


# --- Run a round ------------------------------------------------------------------------------





def live_start_html(run_id: str, label: str, given, recorded_calls: int) -> str:
    body = (f'<p class="narration">{plain(words.evidence_change(given.task))} These are the conclusions carried over.</p>'
            + argument_map(run_id, given.task, given.prior_work, row=26.7, hide=('superseded', 'rejected'))
            + note(f'{recorded_calls} model calls in the evaluation.'))
    return panel('model', label, body)



def live_html(run_id: str, given, events: list, outcome, source: str, model_label: str,
              waiting: float | None = None) -> str:
    """Progress and result of one round run through the inquiry loop."""
    tag = ('<span class="badge badge-recorded">Model’s words: recorded, replayed</span>' if source == 'recorded' else
           f'<span class="badge badge-model-live">Model’s words: written now by {plain(model_label)}</span>')
    rows, previous, latest, checks = '', given.prior_work, given.prior_work, 0
    for event in events:
        if event.kind != 'checkpoint':
            continue
        who = f'<span class="who who-{event.author}">{event.author}</span>'
        activity = None
        if event.detail == 'after_ordinary_activity':
            done = (outcome.result or {}).get('activities', []) if outcome is not None else []
            activity = done[checks] if checks < len(done) else {'action': {'kind': 'work', 'investigation_ids': []}}
            checks += 1
        told = words.narrate(run_id, event.detail, given.task, previous, event.work, activity)
        tokens = f' · {event.tokens:,} tokens' if event.tokens else ''
        rows += (f'<li>{who}<span class="w">{plain(told)}</span>'
                 f'<span class="c">{event.seconds:.1f} s{tokens}</span></li>')
        previous = latest = event.work
    if waiting is not None:
        rows += ('<li class="waiting"><span class="who who-model">model</span><span class="w">Waiting for the model…</span>'
                 f'<span class="c">{waiting:.0f} s</span></li>')
    body = f'<p class="tags">{tag}</p><ol class="timeline">{rows}</ol>'
    state = argument_map(run_id, given.task, latest, previous=given.prior_work, row=26.7, hide=('superseded', 'rejected'))
    if outcome is None:
        return panel('live', 'The round, step by step', body + state)
    if outcome.error:
        body += (f'<p class="rejected">Stopped: {plain(outcome.error)}</p>'
                 + note('Nothing was accepted past the last step shown.'))
        return panel('live', 'The round, step by step', body + state)
    result = outcome.result
    check = (result.get('answer_check') or {}).get('outcome')
    recorded_final = given.recorded[-1].work
    same = ({c['id']: c['status'] for c in outcome.work['claims']}
            == {c['id']: c['status'] for c in recorded_final['claims']})
    if source == 'recorded':
        checkpoints = [e.work for e in events if e.kind == 'checkpoint']
        equal = checkpoints == [s.work for s in given.recorded[1:]]
        requests_equal = outcome.requests == [c['messages_digest'] for c in given.package['calls']]
        verdict = (('<p class="match">✓ Every checkpoint equals the recorded round, field by field.</p>' if equal else
                    '<p class="mismatch">Checkpoints differ from the recorded round.</p>')
                   + ('<p class="match">✓ Every request the loop built equals the request the evaluation sent.</p>'
                      if requests_equal else '<p class="mismatch">Requests differ from the archived ones.</p>'))
    else:
        verdict = ('<p class="match">Same final statuses as the recorded run.</p>' if same else
                   '<p>The final conclusions differ from the recorded run, as a different model may.</p>')
    cost = (f'{outcome.model_calls} model call{"s" if outcome.model_calls != 1 else ""}'
            + (f', {outcome.tokens:,} tokens' if outcome.tokens else '') + f', {outcome.seconds:.1f} s')
    work_done = ''.join(popover(f'Work {n}: {a["action"]["kind"]}',
                                a.get('value', {}).get('result', 'No result was recorded.'))
                        for n, a in enumerate(result.get('activities', []), 1))
    body += (f'<p>Answer <b>{plain(result["answer_status"])}</b>: {plain(_target(result["response"].get("target", {})))}'
             + (f'; the model’s own check: <b>{plain(check.replace("_", " "))}</b>' if check else '')
             + f'. <span class="quiet">{cost}.</span></p>' + verdict + state
             + f'<div class="pops">{popover("Reasoning of this run", result["response"].get("reasoning", ""))}'
             + popover('Assessment', result['assessment']) + work_done + '</div>')
    return panel('live', 'The round, step by step', body)




# --- Inquiry: primer, measurements and the map ---------------------------------------------------

def inquiry_map_html(run: Run, step: Step) -> str:
    order, measurements = run_order(run)
    previous = run.steps[step.index - 1] if step.index else None
    return argument_map(run.id, step.task, step.work, order=order, measurements=measurements,
                        previous=previous.work if previous else None, row=34)
