# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Thin calls into the evaluated runtime, ``agentic.discovery.inquiry``.

This module builds inputs (a task with observations withdrawn, an assessment
that attempts an edit) and hands them to the runtime. It never decides what
follows from them: every consequence and every rejection shown in the app is
the return value or the error of a runtime function.
"""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass

from agentic.discovery.contracts import ContractError
from agentic.discovery.inquiry import current_evidence, materialize_assessment, seed_work, update_work
from agentic.discovery.task_context import DiscoveryTaskSpec


def active_observations(task: dict) -> list[dict]:
    """The ledger rows the runtime treats as current evidence."""
    return list(current_evidence(DiscoveryTaskSpec.from_dict(task)).values())


def withdrawn_task(task: dict, ids: list[str]) -> dict:
    """The next evidence round of ``task`` with ``ids`` withdrawn.

    Follows the dataset's own form for a withdrawal: a new observation envelope
    whose ledger marks the rows withdrawn; earlier envelopes stay as history.
    """
    successor = copy.deepcopy(task)
    public = successor['public_inputs']
    envelope = copy.deepcopy(public['observations'][-1])
    for row in envelope['ledger']:
        if row['id'] in ids:
            row['status'] = 'withdrawn'
            row['revision'] = row.get('revision', 0) + 1
    envelope['events'] = [{'ids': sorted(ids), 'operation': 'withdraw',
                           'reason': 'Withdrawn by the reader in the demonstration.'}]
    envelope['question'] = 'Evidence update issued in the demonstration: ' + ', '.join(sorted(ids)) + ' withdrawn.'
    envelope['round'] = successor['evidence_round'] + 1
    public['observations'].append(envelope)
    if 'round' in public:
        public['round'] = successor['evidence_round'] + 1
    successor['evidence_round'] += 1
    DiscoveryTaskSpec.from_dict(successor).validate_successor(DiscoveryTaskSpec.from_dict(task))
    return successor


def recorded_withdrawal(run, base, picked: list[str]):
    """The recorded next-round steps, if the run itself withdrew exactly ``picked`` from ``base``.

    Returns (the runtime's recorded evidence-update step, the model's following
    assessment step or None), or None when the run never made this withdrawal.
    """
    following = [s for s in run.steps if s.round == base.round + 1]
    if len(following) < 2 or following[0].boundary != 'before_evidence_update' or following[0].work != base.work:
        return None
    before = {row['id']: row for row in active_observations(base.task)}
    after = {row['id']: row for row in active_observations(following[1].task)}
    if set(before) - set(after) != set(picked) or any(before.get(key) != row for key, row in after.items()):
        return None
    reassessed = next((s for s in following[2:] if s.boundary == 'after_reassessment'), None)
    return following[1], reassessed


@dataclass(frozen=True)
class Update:
    work: dict          # what seed_work returned
    seconds: float


def evidence_update(task: dict, work: dict | None) -> Update:
    """Run the runtime's evidence update on a task and the retained work."""
    spec = DiscoveryTaskSpec.from_dict(task)
    started = time.perf_counter()
    result = seed_work(spec, copy.deepcopy(work))
    return Update(result, time.perf_counter() - started)


# --- Assessment attempts ----------------------------------------------------

ATTEMPTS = (
    ('status', "Change a claim's status, with a reason"),
    ('statement', "Edit a claim's statement under its existing ID"),
    ('stale', 'Keep a claim supported while it cites withdrawn evidence'),
    ('answer', 'Answer while an investigation is active'),
    ('omit', 'Leave a retained claim out of the update'),
    ('reuse', 'Reuse an existing ID for a new claim'),
)


@dataclass(frozen=True)
class Attempt:
    applicable: bool
    summary: str                 # what was submitted, or why nothing was
    edit: dict | None = None     # the part of the assessment that differs from "keep everything"
    accepted: bool | None = None
    message: str = ''            # the runtime's error text, verbatim
    before: dict | None = None
    after: dict | None = None    # work after update_work, when accepted


def _stale(claim: dict, work: dict) -> bool:
    return any(key not in work['evidence'] for s in claim['support_sets'] for key in s['evidence_ids'])


def _unchanged(work: dict) -> dict:
    """An assessment's work edits that keep every record as it stands.

    Support sets citing evidence that is no longer current are left out, as the
    runtime requires of any assessment.
    """
    updates = []
    for claim in work['claims']:
        sets = [copy.deepcopy(s) for s in claim['support_sets']
                if all(key in work['evidence'] for key in s['evidence_ids'])]
        updates.append({'id': claim['id'], 'status': claim['status'], 'support_sets': sets,
                        'reason': claim['reason']})
    return {'claims': [], 'investigations': [], 'claim_updates': updates,
            'investigation_updates': [{'id': i['id'], 'status': i['status'], 'reason': i['reason']}
                                      for i in work['investigations']]}


def _assessment(work: dict, edits: dict, response: dict, answer: bool | None = None) -> dict:
    active = [i['id'] for i in work['investigations'] if i['status'] == 'active']
    supported = any(u['status'] == 'supported' for u in edits['claim_updates'] + edits['claims'])
    if answer is None:
        answer = supported and not active
    if answer:
        return {'work': edits, 'answer_status': 'supported', 'response': copy.deepcopy(response),
                'assessment': 'Demonstration attempt: deliver the answer.',
                'next_action': {'kind': 'answer', 'goal': 'Deliver the answer.', 'investigation_ids': []}}
    action = ({'kind': 'derive', 'goal': 'Continue the active investigation.', 'investigation_ids': active}
              if active else {'kind': 'stop', 'goal': 'Stop with the limitations stated.', 'investigation_ids': []})
    return {'work': edits, 'answer_status': 'unresolved',
            'response': {**copy.deepcopy(response), 'target': {'status': 'unknown'}},
            'assessment': 'Demonstration attempt: no answer yet.', 'next_action': action}


def attempt(kind: str, work: dict | None, response: dict) -> Attempt:
    """Submit one edit to the runtime's assessment validation and report what it said."""
    if not work or not work['claims']:
        return Attempt(False, 'There are no claims at this checkpoint.')
    edits = _unchanged(work)
    first = edits['claim_updates'][0]
    answer = None
    if kind == 'status':
        new = 'rejected' if first['status'] == 'conditional' else 'conditional'
        edit = {'id': first['id'], 'status': new, 'reason': 'Demonstration: the reader downgraded this claim.'}
        first.update(edit)
        summary = f"Set claim {first['id']} from {work['claims'][0]['status']} to {new}, giving a reason."
    elif kind == 'statement':
        edit = {'id': first['id'], 'statement': work['claims'][0]['statement'] + ' (edited)'}
        first['statement'] = edit['statement']
        summary = f"Rewrote the statement of claim {first['id']} while keeping its ID."
    elif kind == 'stale':
        claim = next((c for c in work['claims'] if _stale(c, work)), None)
        if claim is None:
            return Attempt(False, 'No claim at this checkpoint cites withdrawn evidence.')
        missing = sorted({k for s in claim['support_sets'] for k in s['evidence_ids'] if k not in work['evidence']})
        edit = {'id': claim['id'], 'status': 'supported', 'support_sets': copy.deepcopy(claim['support_sets'])}
        next(u for u in edits['claim_updates'] if u['id'] == claim['id']).update(edit)
        summary = f"Kept claim {claim['id']} supported with its old support, which cites withdrawn {', '.join(missing)}."
    elif kind == 'answer':
        active = [i['id'] for i in work['investigations'] if i['status'] == 'active']
        if not active:
            return Attempt(False, 'No investigation is active at this checkpoint.')
        answer = True
        edit = {'next_action': {'kind': 'answer'}, 'answer_status': 'supported'}
        summary = f"Chose to answer while investigation {', '.join(active)} is still active."
    elif kind == 'omit':
        edit = {'omitted': first['id']}
        edits['claim_updates'] = edits['claim_updates'][1:]
        summary = f"Left claim {first['id']} out of the update."
    elif kind == 'reuse':
        edit = {'id': first['id'], 'statement': 'A different proposition under an existing ID.', 'kind': 'other',
                'status': 'conditional', 'support_sets': [], 'reason': 'Demonstration: reused ID.'}
        edits['claims'] = [copy.deepcopy(edit)]
        summary = f"Added a new claim that reuses the ID {first['id']}."
    else:
        raise ValueError('Unknown attempt')
    try:
        accepted = materialize_assessment(_assessment(work, edits, response, answer), work)
    except ContractError as error:
        return Attempt(True, summary, edit, False, str(error), work)
    return Attempt(True, summary, edit, True, '', work, update_work(work, accepted['work']))
