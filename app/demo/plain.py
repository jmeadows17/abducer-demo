# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Plain language for a first-time reader.

Three levels, never mixed up: a plain title (ours), the record's code, and the
recorded text verbatim. Titles written here are summaries by the authors and are
shown as such; anything without one falls back to the model's own first sentence.
Narration is generated from what changed between two recorded or computed states,
so it works for any run, including a live one.
"""
from __future__ import annotations

import re

# --- Words ----------------------------------------------------------------------------
# Plain word -> the paper's term, shown in the key and on hover.
GLOSSARY = {
    'conclusion': 'a claim the model recorded',
    'argument': 'a support set: it needs all of its measurements; any one argument is enough',
    'flagged': 'needs reassessment: every argument for it uses a withdrawn measurement',
    'replaced': 'superseded by a newer conclusion; kept as history',
    'open question': 'an investigation: unfinished work with a scope and a condition for returning',
    'runtime': 'Abducer’s rule-checker: it records conclusions and enforces the rules; it writes no science',
}
ROLE = {'proof': 'Derivation', 'compatibility': 'What fits', 'target': 'Answer', 'uniqueness': 'Pinned down?',
        'other': 'Conclusion'}
STATUS = {'supported': 'supported', 'conditional': 'conditional', 'needs_reassessment': 'flagged',
          'rejected': 'rejected', 'superseded': 'replaced',
          'active': 'open', 'resolved': 'answered', 'retired': 'closed'}
STEP = {
    'before_bootstrap': 'The round begins with nothing recorded',
    'before_evidence_update': 'The round begins with the earlier conclusions',
    'after_evidence_update': 'The runtime applies the change in evidence',
    'after_reassessment': 'The model reviews its conclusions',
    'after_ordinary_activity': 'The model carries out the work it chose',
    'after_unavailable_read': 'The reading the model chose was unavailable',
    'after_answer_check_unavailable': 'The answer check was unavailable',
    'after_answer_reassessment_unavailable': 'The review after the answer check was unavailable',
    'after_response_presentation_check': 'The model writes up its answer',
}

# --- Measurements: named mechanically from the ledger's symbol -------------------------------
QUANTITY = {
    r'\langle E\rangle': 'average energy',
    r'\langle E^2\rangle': 'average of energy²',
    r'\langle E^4\rangle': 'average of energy⁴',
    r'\omega^2(\pi/2)': 'frequency² at wavenumber π/2',
    r'\omega^2(\pi)': 'frequency² at wavenumber π',
    r'\omega^2(\pi/3)': 'frequency² at wavenumber π/3',
    r'x\ (\ell=0)': 'crossing point for offset 0',
    r'x\ (\ell=3/2)': 'crossing point for offset 3/2',
}


def symbol(tex: str) -> str:
    """A readable plain-text form of a ledger symbol."""
    text = tex.replace('\\langle', '⟨').replace('\\rangle', '⟩').replace('\\omega', 'ω').replace('\\pi', 'π')
    text = text.replace('\\ell', 'ℓ').replace('^2', '²').replace('^3', '³').replace('^4', '⁴')
    text = text.replace('\\ ', ' ').replace('{', '').replace('}', '').replace('\\', '')
    return re.sub(r'⟨\s+', '⟨', text)


def number(value) -> str:
    return repr(value) if isinstance(value, float) else str(value)   # the recorded value, unrounded


def measurement(row: dict) -> dict:
    """Names for one ledger row: 'Measurement 3', what it measures, and its value."""
    digits = re.sub(r'\D', '', row['id'])
    name = f'Measurement {int(digits)}' if digits else row['id']
    tex = row['inputs']['symbol']
    quantity = QUANTITY.get(tex, symbol(tex))
    return {'id': row['id'], 'name': name, 'quantity': quantity, 'value': number(row['value']),
            'short': f'{name} · {quantity} = {number(row["value"])}',
            'formula': f'{symbol(tex)} = {number(row["value"])}'}


def measurement_names(task: dict) -> dict[str, dict]:
    return {row['id']: measurement(row) for row in task['public_inputs']['observations'][-1]['ledger']}


def spell(ids, names: dict[str, dict]) -> str:
    """'measurement 1 and 3' for a list of ledger IDs."""
    numbers = [names[i]['name'].replace('Measurement ', '') if i in names else i for i in ids]
    if not numbers:
        return 'no measurement'
    joined = numbers[0] if len(numbers) == 1 else ', '.join(numbers[:-1]) + ' and ' + numbers[-1]
    return ('measurement ' if len(numbers) == 1 else 'measurements ') + joined


# --- What each example is about: three sentences ----------------------------------------------
PRIMER = {
    'Thermal': ('A gas may contain one temperature population or a mixture of two.',
                'Unknown: the temperature or temperatures and the population proportions.',
                'Asked: every mixture that fits the measurements, and the value of ⟨E³⟩ (the average of energy³).'),
    'Lattice': ('A chain of masses is joined by springs to its first, second and third neighbours.',
                'Unknown: the three spring strengths K₁, K₂, K₃.',
                'Asked: every set of strengths that fits the measurements, and the frequency² at wavenumber π/6.'),
    'Optical': ('A light ray crosses from one medium into another and takes the fastest path.',
                'Unknown: the refractive index of the second medium.',
                'Asked: every index that fits the measurements, and where the ray crosses for offset 3.'),
}

# --- Titles: the authors' one-line summaries of recorded claims, keyed by run and record ---------
TITLES = {
    'thermal-walkthrough': {
        'c01': 'Energy averages are fixed multiples of temperature averages',
        'c02': 'One temperature alone cannot explain the measurements',
        'c03': 'The mixtures that fit form one family, a curve',
        'c04': 'The answer lies anywhere above 2625/16 ≈ 164',
        'c05': 'Neither the mixture nor the answer is pinned down yet',
        'c06': 'Measurements 1 and 2 alone give that family of mixtures',
        'c07': 'A mixture also fits measurement 3 only if 𝔼[T⁴] = 41',
        'c08': 'The answer lies somewhere above 2625/16 (a bound)',
        'c09': 'Knowing the answer exactly would pin down the mixture',
        'c10': 'Only one mixture fits: temperatures 1 and 3, in equal parts',
        'c11': 'The answer is exactly 735/4 ≈ 183.75',
        'c12': 'The mixture is now pinned down',
        'c13': 'The 1-and-3 mixture still fits after the withdrawal',
        'i01': 'Which mixtures satisfy measurement 3?',
    },
    'thermal-retained-gpt62-rep0': {
        'thermal-compatible-family': 'The mixtures that fit form one family, a curve',
        'thermal-third-moment-range': 'The answer lies anywhere above 2625/16 ≈ 164',
        'thermal-identification': 'Two temperatures are needed; the mixture is not pinned down',
        'thermal-first-two-moment-domain': 'Measurements 1 and 2 alone give that family of mixtures',
        'thermal-current-preparation': 'Only one mixture fits: temperatures 1 and 3, in equal parts',
        'thermal-current-third-moment': 'The answer is exactly 735/4 ≈ 183.75',
    },
    'lattice-retained-gpt62-rep0': {
        'coupling-singleton': 'Only one set of spring strengths fits: (1, ½, 1)',
        'target-singleton': 'The answer is exactly 9/2 − √3 ≈ 2.77',
    },
}


def first_sentence(text: str, limit: int = 89) -> str:
    sentence = re.split(r'(?<=[.;])\s', text.strip(), maxsplit=1)[0].rstrip('.;')
    return sentence if len(sentence) <= limit else sentence[:limit].rsplit(' ', 1)[0] + '…'


def title(run_id: str, record: dict) -> tuple[str, bool]:
    """(plain title, whether it is the authors' summary). Unknown records use the model's first sentence."""
    ours = TITLES.get(run_id, {}).get(record['id'])
    if ours:
        return ours, True
    return first_sentence(record.get('statement') or record.get('scope', '')), False


def role(record: dict) -> str:
    return 'Open question' if 'scope' in record else ROLE.get(record.get('kind'), 'Conclusion')


# --- Narration: generated from what changed -------------------------------------------------------

def _names(run_id: str, records: list[dict], ids: list[str]) -> str:
    by_id = {r['id']: r for r in records}
    parts = [f'“{title(run_id, by_id[i])[0]}”' if i in by_id else i for i in ids]
    if len(parts) > 2:
        return f'{len(parts)} conclusions'
    return ' and '.join(parts)


def evidence_change(task: dict) -> str:
    """What the round's evidence event did, in words."""
    names = measurement_names(task)
    parts = []
    for event in task['public_inputs']['observations'][-1].get('events', []):
        operation = event['operation']
        if operation == 'add':
            parts.append(('added', [o['id'] for o in event['observations']]))
        elif operation == 'withdraw':
            parts.append(('withdrawn', list(event['ids'])))
        elif operation == 'replace':
            parts.append(('corrected', [event['id']]))
    merged: dict[str, list[str]] = {}
    for verb, ids in parts:
        merged.setdefault(verb, []).extend(ids)
    if not merged:
        return 'The evidence is unchanged.'
    sentences = []
    for verb, ids in merged.items():
        text = spell(ids, names)
        sentences.append(f'{text[0].upper()}{text[1:]} {"is" if len(ids) == 1 else "are"} {verb}.')
    return ' '.join(sentences)


def narrate(run_id: str, boundary: str, task: dict, before: dict | None, after: dict | None,
            activity: dict | None = None) -> str:
    """One or two sentences saying what happened at this step, from the states themselves."""
    if after is None:
        return 'Nothing is recorded yet.'
    claims, questions = after.get('claims', []), after.get('investigations', [])
    if boundary == 'before_evidence_update':
        return f'{len(claims)} conclusions carry over from the previous round. {evidence_change(task)}'
    if boundary == 'after_evidence_update':
        flagged = after.get('evidence_update', {}).get('lost_all_support', [])
        change = evidence_change(task)
        if flagged:
            return (f'{change} The runtime flags {_names(run_id, claims, flagged)}: every argument for '
                    f'{"it" if len(flagged) == 1 else "each"} uses a withdrawn measurement.')
        if not claims:
            return f'{change} There are no conclusions yet.'
        return f'{change} The runtime flags nothing: every conclusion keeps an argument that still holds.'
    if boundary == 'after_ordinary_activity' and activity:
        action = activity['action']
        bound = action.get('investigation_ids') or []
        outcome = activity.get('value', {}).get('outcome')
        if not bound:
            return ('The model checks its proposed answer'
                    + (f' and finds it {outcome.replace("_", " ")}' if outcome else '') + '. Conclusions change at the next step.')
        return (f'The model carries out a {action["kind"]} step for its open question '
                f'{_names(run_id, questions, bound)}. Conclusions change at the next step.')
    if boundary == 'after_response_presentation_check':
        return 'The model writes up its answer. No conclusion changes.'
    old = {c['id']: c for c in (before or {}).get('claims', [])}
    old_questions = {q['id']: q for q in (before or {}).get('investigations', [])}
    new = [c['id'] for c in claims if c['id'] not in old]
    replaced = [c['id'] for c in claims if c['id'] in old and old[c['id']]['status'] != c['status']
                and c['status'] in ('superseded', 'rejected')]
    regained = [c['id'] for c in claims if c['id'] in old and old[c['id']]['status'] != c['status']
                and c['status'] == 'supported']
    still_flagged = [c['id'] for c in claims if c['status'] == 'needs_reassessment']
    parts = []
    if new:
        parts.append(f'writes {len(new)} new conclusion{"s" if len(new) != 1 else ""}')
    if regained:
        parts.append(f'supports {_names(run_id, claims, regained)} again' if before and before.get('claims')
                     else f'supports {_names(run_id, claims, regained)}')
    if replaced:
        parts.append(f'replaces {_names(run_id, claims, replaced)}')
    for question in questions:
        was = old_questions.get(question['id'], {}).get('status')
        name = f'“{title(run_id, question)[0]}”'
        if was is None and question['status'] == 'active':
            parts.append(f'opens a question: {name}')
        elif was == 'active' and question['status'] == 'resolved':
            parts.append(f'answers its open question {name}')
        elif was != question['status'] and question['status'] == 'retired':
            parts.append(f'closes the question {name}, no longer needed')
    if not parts:
        return 'The model reviews its conclusions and changes nothing.'
    sentence = 'The model ' + (parts[0] if len(parts) == 1 else ', '.join(parts[:-1]) + ' and ' + parts[-1]) + '.'
    if still_flagged:
        sentence += f' {len(still_flagged)} remain{"s" if len(still_flagged) == 1 else ""} flagged.'
    return sentence


def event_summary(task: dict) -> str:
    """The round's evidence event in a phrase: 'adds Measurement 3: ⟨E⁴⟩ = 2421.5625'."""
    envelope = task['public_inputs']['observations'][-1]
    names = {row['id']: measurement(row) for row in envelope['ledger']}
    added, parts = [], []
    for event in envelope.get('events', []):
        operation = event['operation']
        if operation == 'add':
            added += [o['id'] for o in event['observations']]
        elif operation == 'withdraw':
            parts.append('withdraws ' + spell(event['ids'], names).replace('measurement', 'Measurement'))
        elif operation == 'replace':
            parts.append(f"corrects {names[event['id']]['name']} to {names[event['id']]['formula']}")
        elif operation == 'none':
            parts.append('leaves the evidence unchanged')
    if added:
        verb = 'gives' if task['evidence_round'] == 0 else 'adds'
        label = spell(added, names).replace('measurement', 'Measurement')
        parts.insert(0, f"{verb} {label}: " + ', '.join(names[i]['formula'] for i in added))
    return '; '.join(parts) or 'leaves the evidence unchanged'
