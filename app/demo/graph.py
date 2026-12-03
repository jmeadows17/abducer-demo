# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""The argument map: measurements -> arguments -> conclusions, for one work state.

Read from the runtime's state only. An argument (a support set) is drawn as a
node where its measurements join: it needs all of them. Several arguments into
one conclusion are alternatives: any one is enough. Statuses are the runtime's;
this module colours nothing by its own rule. Positions depend only on the order
in which records first appear in the run, so nothing moves between steps.

Horizontal divisions are golden: measurements take 23.6% of the width, the
arguments sit in the next 14.6%, and conclusions take 61.8%.
"""
from __future__ import annotations

from . import plain
from .statements import plain as esc

GLYPH = {'supported': '✓', 'conditional': '~', 'needs_reassessment': '!', 'rejected': '✕', 'superseded': '↷',
         'active': '?', 'resolved': '✓', 'retired': '–'}
M_RIGHT, A_X, C_LEFT = 236, 309, 382        # per mille of the width
NODE, CARD = 21, 34                         # heights of a conclusion row and a measurement card, px


def _record_popover(run_id: str, record: dict, names: dict, ours: bool) -> str:
    """The recorded text behind a row, verbatim."""
    if 'scope' in record:
        body = (f'<p class="pop-label">Open question · recorded by the model</p><p><b>Scope.</b> {esc(record["scope"])}</p>'
                f'<p><b>It returns when:</b> {esc(record["return_condition"])}</p>'
                f'<p><b>Latest reason.</b> {esc(record["reason"])}</p>')
    else:
        arguments = ''.join(
            f'<p><b>Argument {n}</b> · needs {esc(plain.spell(s["evidence_ids"], names)) if s["evidence_ids"] else "no measurement (a derivation)"}.'
            f'<br>{esc(s["argument"])}</p>' for n, s in enumerate(record['support_sets'], 1))
        body = (f'<p class="pop-label">{esc(plain.role(record))} · the model’s words, verbatim</p>'
                f'<p>{esc(record["statement"])}</p><p><b>Latest reason.</b> {esc(record["reason"])}</p>{arguments}')
    note = 'The title on the page is our summary.' if ours else 'The title on the page is the start of this text.'
    return (f'<details class="pop code"><summary>{esc(record["id"])}</summary>'
            f'<div class="pop-body">{body}<p class="quiet">{note}</p></div></details>')


def argument_map(run_id: str, task: dict, work: dict | None, *, order: list[str] | None = None,
                 measurements: list[str] | None = None, previous: dict | None = None, row: float = 34,
                 hide: tuple[str, ...] = (), withdrawn: tuple[str, ...] = (), legend: bool = True) -> str:
    """HTML for the map at one state.

    ``order`` and ``measurements`` fix the vertical slots (all records of the run, in first-appearance
    order); records absent from ``work`` leave their slot empty. ``withdrawn`` marks ledger rows the
    reader has just withdrawn when ``task`` is still the task from before the withdrawal.
    """
    if not work or not (work.get('claims') or work.get('investigations')):
        return '<p class="quiet">No conclusions are recorded yet.</p>'
    names = plain.measurement_names(task)
    ledger = {r['id']: r for r in task['public_inputs']['observations'][-1]['ledger']}
    current = set(work.get('evidence', {}))
    records = {r['id']: r for r in work['claims'] if r['status'] not in hide}
    records.update({r['id']: r for r in work.get('investigations', []) if r['status'] not in hide})
    if order is None:
        slots = list(records)
    elif hide:
        slots = [i for i in order if i in records]      # compact: only what is shown
    else:
        slots = list(order)                             # stable: every record of the run keeps its slot
    shown_measurements = [m for m in (measurements or list(ledger)) if m in ledger]
    old = {r['id']: r for r in (previous or {}).get('claims', []) + (previous or {}).get('investigations', [])}

    height = max(len(slots) * row, len(shown_measurements) * (CARD + 8))
    row = height / max(1, len(slots))               # few conclusions: spread them over the measurements' height
    y_of = {identifier: index * row + row / 2 for index, identifier in enumerate(slots)}
    band = height / max(1, len(shown_measurements))
    m_y = {m: index * band + band / 2 for index, m in enumerate(shown_measurements)}

    html, paths = [], []
    for m in shown_measurements:
        gone = ledger[m]['status'] != 'active' or m in withdrawn or (m not in current and bool(current))
        label = names[m]
        html.append(f'<div class="g-m{" gone" if gone else ""}" style="top:{m_y[m] - CARD / 2:.1f}px" '
                    f'title="{esc(label["formula"])} · {esc(ledger[m]["source"])} · {esc(m)}">'
                    f'<b>{esc(label["name"])}</b><span>{esc(label["quantity"])} = {esc(label["value"])}</span></div>')

    for identifier in slots:
        record = records.get(identifier)
        if record is None:
            continue
        y = y_of[identifier]
        title, ours = plain.title(run_id, record)
        was = old.get(identifier)
        is_question = 'scope' in record
        changed = previous is not None and (was is None or was['status'] != record['status'] or (
            not is_question and [s['evidence_ids'] for s in was.get('support_sets', [])]
            != [s['evidence_ids'] for s in record['support_sets']]))
        kind = 'investigation' if is_question else 'claim'
        classes = ' '.join(filter(None, ['g-c', f'g-{record["status"]}', 'changed' if changed else '',
                                         'question' if is_question else '', '' if ours else 'verbatim']))
        tag = '<span class="g-new">new</span>' if previous is not None and was is None else ''
        html.append(
            f'<div class="{classes}" style="top:{y - NODE / 2:.1f}px" title="{esc(record.get("statement") or record["scope"])}">'
            f'<span class="mark mark-{kind}-{record["status"]}" title="{esc(plain.STATUS.get(record["status"], record["status"]))}">'
            f'{GLYPH.get(record["status"], "?")}</span><span class="g-role">{esc(plain.role(record))}</span>'
            f'<span class="g-title">{esc(title)}</span>{tag}{_record_popover(run_id, record, names, ours)}</div>')
        if is_question:
            continue
        sets = record['support_sets']
        for n, support in enumerate(sets):
            ay = y + (n - (len(sets) - 1) / 2) * 10
            ids = support['evidence_ids']
            broken = any(k not in current for k in ids)
            needs = plain.spell(ids, names) if ids else 'no measurement: a derivation'
            html.append(f'<div class="g-a{" broken" if broken else ""}{"" if ids else " derived"}" style="top:{ay:.1f}px" '
                        f'title="Argument: needs {esc(needs)}. {esc(support["argument"])}"></div>')
            paths.append(f'<path class="{"broken" if broken else "holds"}" d="M{A_X} {ay:.1f} L{C_LEFT} {y:.1f}"/>')
            for k in ids:
                if k not in m_y:
                    continue
                dead = k not in current
                paths.append(f'<path class="{"dead" if dead else "broken" if broken else "holds"}" '
                             f'd="M{M_RIGHT} {m_y[k]:.1f} C{M_RIGHT + 40} {m_y[k]:.1f} {A_X - 40} {ay:.1f} {A_X} {ay:.1f}"/>')
    svg = (f'<svg class="g-edges" viewBox="0 0 1000 {height:.1f}" preserveAspectRatio="none" aria-hidden="true">'
           + ''.join(paths) + '</svg>')
    show_legend = legend
    legend = ('<p class="g-legend"><span><i class="g-a"></i> an argument: it needs all the measurements joined to it</span>'
              '<span>two arguments into one conclusion: either is enough</span>'
              '<span><i class="g-a broken"></i> uses a withdrawn measurement</span>'
              '<span>click a code for the model’s exact words</span></p>')
    return f'<div class="graph" style="height:{height:.1f}px">{svg}{"".join(html)}</div>{legend if show_legend else ""}'


def run_order(run) -> tuple[list[str], list[str]]:
    """Every conclusion, question and measurement of a run, in the order they first appear."""
    order, measurements = [], []
    questions = []
    for step in run.steps:
        for record in (step.work or {}).get('claims', []):
            if record['id'] not in order:
                order.append(record['id'])
        for record in (step.work or {}).get('investigations', []):
            if record['id'] not in questions:
                questions.append(record['id'])
        for r in step.task['public_inputs']['observations'][-1]['ledger']:
            if r['id'] not in measurements:
                measurements.append(r['id'])
    return order + questions, measurements
