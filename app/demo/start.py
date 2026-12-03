# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""The Start page: one recorded state, one live withdrawal, one answer.

Display only. The consequence of a withdrawal is whatever ``seed_work``
returns; this module lays it out in plain language.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import cos, pi

from . import plain, records, runtime
from .graph import argument_map
from .statements import plain as esc
from .views import change_rows
from .views import problem_md as views_problem

PAST = ('superseded', 'rejected')

HERO = '''
<div class="hero">
  <h1>Which explanations fit — and what can they predict?</h1>
  <p class="lede">Explore a scientific problem, see how evidence distinguishes its explanations,
  then use Abducer to inspect what survives when a measurement is withdrawn.</p>
</div>'''


@dataclass(frozen=True)
class Example:
    key: str
    label: str
    run_id: str
    round: int            # the start state is the end of this round
    suggestion: str       # the measurement worth trying first
    hint: str


EXAMPLES = (
    Example('thermal', 'A gas with unknown temperatures', 'thermal-walkthrough', 1, 'm03',
            'it is the one that narrowed the answer to a single value.'),
    Example('lattice', 'A chain of springs · with a duplicate measurement', 'lattice-retained-gpt62-rep0', 0, 'm04',
            'it repeats measurement 3.'),
)
BY_KEY = {e.key: e for e in EXAMPLES}


def base(example: Example) -> records.Step:
    run = records.load_run(example.run_id)
    return [s for s in run.steps if s.round == example.round][-1]


def observation_choices(example: Example) -> list[tuple[str, str]]:
    return [(f'{plain.measurement(row)["quantity"]} · {plain.measurement(row)["name"]}', row['id'])
            for row in runtime.active_observations(base(example).task)]


# Author-selected illustrations, not extra claims in the inquiry. Exact arithmetic keeps the
# thermal examples tied to the supplied Gaussian model; only the runtime determines claim status.
THERMAL_MIXTURES = ((Fraction(1), Fraction(3), Fraction(1, 2)),
                    (Fraction(3, 2), Fraction(4), Fraction(4, 5)))
LATTICE_COUPLINGS = ((1, .5, 1), (1.5, .5, .5))


def thermal_moment(mixture: tuple, power: int) -> Fraction:
    cold, hot, weight = mixture
    multiplier = (Fraction(3, 2), Fraction(15, 4), Fraction(105, 8), Fraction(945, 16))[power - 1]
    return multiplier * (weight * cold ** power + (1 - weight) * hot ** power)


def lattice_frequency(couplings: tuple, q: float) -> float:
    return 2 * sum(k * (1 - cos(j * q)) for j, k in enumerate(couplings, 1))


def _decimal(value) -> str:
    return str(float(value)).removesuffix('.0')


def introduction_html(example: Example, added: bool = False) -> str:
    """A didactic comparison; evidence values come from the immutable recorded task.

    Revealing a constraint here does not run an assessment or modify its ledger. The separate
    inspection stage starts at the real recorded checkpoint and calls seed_work on withdrawal.
    """
    names = plain.measurement_names(base(example).task)
    thermal = example.key == 'thermal'
    if thermal:
        title = 'Two different mixtures. The same first two measurements.'
        background = ('A gas may contain one temperature population or a mixture of two. '
                      'The temperatures and population proportions are unknown. The model is given '
                      'the equation relating temperature to particle energies.')
        measured = f'Average energy = <b>{esc(names["m01"]["value"])}</b>; average squared energy = <b>{esc(names["m02"]["value"])}</b>.'
        task = ('Find <b>every</b> permitted explanation that fits, and <b>all possible values of average cubed energy</b> (⟨E³⟩). '
                'Cube each particle’s energy, then average; this is not the cube of the average energy.')
        extra = f'Average fourth-power energy (⟨E⁴⟩) = <b>{esc(names["m03"]["value"])}</b>.'
        result = ('Mixture B no longer fits. Mixture A does. Comparing two examples alone does not establish uniqueness: '
                  'the recorded model derivation finds that <b>only temperatures 1 and 3 in equal proportions</b> fit all three measurements. '
                  'The predicted average cubed energy is <b>183.75</b>.')
        next_step = 'Withdraw the fourth-power measurement. Does the old mixture become impossible, or just cease to be unique?'
    else:
        title = 'Two different spring systems. The same first two measurements.'
        background = ('A chain of identical masses is connected to its first, second and third neighbours. '
                      'The three nonnegative spring strengths are unknown. The model is given the equation of motion.')
        measured = f'Frequency² at π/2 = <b>{esc(names["m01"]["value"])}</b>; at π = <b>{esc(names["m02"]["value"])}</b>.'
        task = ('Find <b>every</b> set of spring strengths that fits, and <b>all possible squared frequencies at wavenumber π/6</b> '
                '— a wave not measured here.')
        extra = (f'Two independent records at wavenumber π/3 both give frequency² = <b>{esc(names["m03"]["value"])}</b> '
                 '(measurements 3 and 4).')
        result = ('System B no longer fits. The recorded model derivation identifies <b>spring strengths (1, ½, 1)</b> '
                  'and predicts <b>9/2 − √3 ≈ 2.768</b> at π/6. Either of the two duplicate records supplies the final constraint.')
        next_step = 'Withdraw just the duplicate record. Does any conclusion actually lose all its support?'
    cards = ''
    for index, candidate in enumerate(THERMAL_MIXTURES if thermal else LATTICE_COUPLINGS):
        label = ('Mixture ' if thermal else 'Spring system ') + ('A' if index == 0 else 'B')
        if thermal:
            cold, hot, weight = candidate
            diagram = _temperature_axis(candidate)
            description = f'Temperatures <b>{_decimal(cold)}</b> and <b>{_decimal(hot)}</b>'
            prediction, long = _decimal(thermal_moment(candidate, 3)), False
            target = 'Predicted average cubed energy'
            check = f'Average fourth-power energy: {_decimal(thermal_moment(candidate, 4))}'
        else:
            diagram = _spring_bars(candidate)
            description = 'Spring strengths <b>(' + ', '.join(_decimal(k) for k in candidate) + ')</b>'
            exact = '9/2 − √3' if index == 0 else '9/2 − 3√3/2'
            prediction, long = f'{exact} ≈ {lattice_frequency(candidate, pi / 6):.3f}', True
            target = 'Predicted frequency² at π/6'
            check = f'Frequency² at π/3: {lattice_frequency(candidate, pi / 3):g}'
        check_html = (f'<p class="candidate-check {"excluded" if index else "compatible"}">{"✕" if index else "✓"} {esc(check)} · '
                      f'{"does not fit" if index else "fits"} the additional evidence</p>') if added else ''
        long_class = ' class="long"' if long else ''
        cards += (f'<article class="candidate{" excluded" if added and index else ""}">'
                  f'<header><h3>{label}</h3><p>{description}</p><p class="candidate-fit">Fits both initial measurements</p></header>'
                  f'{diagram}<div class="candidate-prediction"><span>{target}</span>'
                  f'<strong{long_class}>{prediction}</strong></div>{check_html}</article>')
    conclusion = (f'<div class="intro-conclusion" aria-live="polite"><span class="tag tag-recorded">Recorded model conclusion · our summary</span>'
                  f'<p>{result}</p><p><b>Your next step.</b> {next_step}</p></div>') if added else ''
    if thermal:
        example_note = ('<span class="key-mean"></span> the average temperature, 2 in both: it is what Measurement 1 fixes. '
                        'Circle area is the share of particles. These are two examples from a continuous family, not the full set; '
                        'a single temperature is also considered and ruled out by the first two measurements.')
    else:
        example_note = ('Bars are the strengths of the springs to the first, second and third neighbour. '
                        'These are two examples from a continuous family, not the full set. This comparison isolates the first two '
                        'measurements; the recorded round supplied all four together.')
    given = ''.join(f'<span class="m-chip"><b>{esc(names[m]["name"])}</b><span>{esc(names[m]["quantity"])} = {esc(names[m]["value"])}</span></span>'
                    for m in ('m01', 'm02'))
    brief = (f'<section><h3>Given to the model</h3><p>{background}</p><div class="m-chips" title="{esc(_strip(measured))}">{given}</div>'
             '<p class="fine">Exact synthetic measurements of the same physical system.</p></section>'
             f'<section><h3>The model’s task</h3><p>{task}</p></section>')
    evidence = (f'<section class="intro-evidence{" applied" if added else ""}">'
                f'<h3>{"Additional evidence applied" if added else "What could distinguish these explanations?"}</h3>'
                f'<p>{extra}</p></section>')
    if added:
        title = 'An extra measurement distinguishes the explanations.'
    text = f'<h2>{title}</h2>' + (evidence + conclusion if added else brief + evidence)
    return (f'<div class="start-introduction"><div class="intro-text">{text}</div>'
            '<div class="intro-figure"><div class="candidate-caption"><span class="tag">Illustration · calculated from the problem equations</span></div>'
            f'{cards}<p class="fine">{example_note}</p></div></div>')


# (fill, edge) of the coldest, the middle and the hottest population: blue, orchid, terracotta.
HEAT = (((211, 226, 243), (95, 143, 196)), ((234, 220, 238), (150, 116, 178)), ((248, 217, 198), (204, 111, 60)))


def _strip(html: str) -> str:
    return html.replace('<b>', '').replace('</b>', '')


def _temperature_axis(mixture: tuple) -> str:
    """One mixture on a temperature axis: a circle per population (area = its share), and the average."""
    temperatures = [t for m in THERMAL_MIXTURES for t in m[:2]]
    low, high = min(temperatures), max(temperatures)
    start, end = low - Fraction(1, 2), high + Fraction(1, 2)        # half a unit of margin at each end
    cold, hot, weight = mixture
    at = lambda t: f'{float((t - start) / (end - start)) * 100:.2f}%'

    def colour(t, part):
        share = float((t - low) / (high - low)) * 2
        first, second = (HEAT[0], HEAT[1]) if share <= 1 else (HEAT[1], HEAT[2])
        share -= share > 1
        return '#' + ''.join(f'{round(c + (w - c) * share):02x}' for c, w in zip(first[part], second[part]))
    marks = ''.join(f'<i class="t-tick" style="--x:{at(n)}"><span>{n}</span></i>' for n in range(int(low), int(high) + 1))
    mean = weight * cold + (1 - weight) * hot
    circles = ''.join(
        f'<span class="t-pop" style="--x:{at(t)};--d:{89 * float(share) ** .5:.1f}px;--fill:{colour(t, 0)};--edge:{colour(t, 1)}">'
        f'{_decimal(share * 100)}%</span>' for t, share in ((cold, weight), (hot, 1 - weight)))
    told = (f'{_decimal(weight * 100)} percent of particles at temperature {_decimal(cold)}, '
            f'{_decimal((1 - weight) * 100)} percent at temperature {_decimal(hot)}; average temperature {_decimal(mean)}')
    return (f'<div class="t-axis" role="img" aria-label="{told}"><i class="t-line"></i>{marks}'
            f'<i class="t-mean" style="--x:{at(mean)}"></i>{circles}<em>temperature</em></div>')


def _spring_bars(couplings: tuple) -> str:
    """Three spring strengths as bars on one scale."""
    top = max(k for c in LATTICE_COUPLINGS for k in c)
    rows = ''.join(
        f'<div class="k-row"><span>{name} neighbour</span><span class="k-track"><i style="flex:{k}"></i>'
        f'<u style="flex:{top - k}"></u></span><b>{_decimal(k)}</b></div>'
        for name, k in zip(('1st', '2nd', '3rd'), couplings))
    told = 'Spring strengths to the first, second and third neighbour: ' + ', '.join(_decimal(k) for k in couplings)
    return f'<div class="k-bars" role="img" aria-label="{told}">{rows}</div>'


STEPS = ('The problem', 'Add the evidence', 'Withdraw it: live check')


def stepper_html(phase: int) -> str:
    """Where the reader is in the three-step introduction; the last step is the live runtime check."""
    items = ''
    for index, name in enumerate(STEPS):
        state = 'now' if index == phase else 'done' if index < phase else ''
        mark = '✓' if index < phase else str(index + 1)
        current = ' aria-current="step"' if index == phase else ''
        items += f'<li class="{state}"{current}><span class="n">{mark}</span>{esc(name)}</li>'
    return f'<ol class="stepper" aria-label="Progress">{items}</ol>'


def advance(key: str, phase: int) -> tuple[int, list[str]]:
    """Reveal the recorded conclusion, then perform the example's actual withdrawal."""
    next_phase = min(phase + 1, 2)
    return next_phase, [BY_KEY[key].suggestion] if next_phase == 2 else []


def primary_label(key: str, phase: int) -> str:
    if phase == 0:
        return 'Apply the fourth-power measurement →' if key == 'thermal' else 'Apply the remaining measurements →'
    return 'Withdraw it and inspect support →' if key == 'thermal' else 'Withdraw the duplicate and inspect support →'


def problem_md(example: Example) -> str:
    return views_problem(records.load_run(example.run_id), base(example).task, measurements=False)


def rounds_html(example: Example, picked: list[str]) -> str:
    """Where this state sits in the task: the rounds so far, then the reader's own change."""
    run = records.load_run(example.run_id)
    cards = ''
    for number in range(example.round + 1):
        first = [s for s in run.steps if s.round == number][0]
        cards += (f'<div class="round" style="flex:1 1 0"><div class="r-head"><b>Round {number}</b>'
                  f'<span>{esc(plain.event_summary(first.task))}</span></div></div>')
    names = plain.measurement_names(base(example).task)
    if picked:
        recorded = runtime.recorded_withdrawal(run, base(example), picked)
        change = 'withdraws ' + plain.spell(picked, names).replace('measurement', 'Measurement')
        note = (f'this is round {example.round + 1} of the recorded run' if recorded else 'not in the recorded run')
        head = f'<b>Your change</b><span>{esc(change)} · {esc(note)}</span>'
    else:
        head = '<b>Your change</b><span>withdraw a measurement below</span>'
    cards += f'<div class="round now" style="flex:1.618 1 0"><div class="r-head">{head}</div></div>'
    return f'<div class="rounds-box"><div class="rounds">{cards}</div></div>'


def compute(example: Example, picked: list[str]):
    """(task used, state before, state after or None, seconds, recorded next steps or None)."""
    start = base(example)
    if not picked:
        return start.task, start.work, None, 0.0, None
    recorded = runtime.recorded_withdrawal(records.load_run(example.run_id), start, picked)
    task = recorded[0].task if recorded else runtime.withdrawn_task(start.task, picked)
    result = runtime.evidence_update(task, start.work)
    return task, start.work, result.work, result.seconds, recorded


def map_html(example: Example, picked: list[str]) -> str:
    task, before, after, _, _ = compute(example, picked)
    return argument_map(example.run_id, task, after or before, previous=before if after else None,
                        row=34, hide=PAST + ('resolved', 'retired'))


def result_html(example: Example, picked: list[str]) -> str:
    task, before, after, seconds, recorded = compute(example, picked)
    names = plain.measurement_names(task)
    current = [c for c in before['claims'] if c['status'] not in PAST]
    if after is None:
        suggestion = names[example.suggestion]['name']
        conclusion = ('All three measurements identify equal proportions at temperatures 1 and 3, '
                      'predicting average cubed energy 183.75.' if example.key == 'thermal' else
                      'All four measurements identify spring strengths (1, ½, 1). Measurements 3 and 4 supply alternative support.')
        return (f'<div class="result idle"><span class="tag tag-recorded">Recorded model conclusion · our summary</span>'
                f'<p class="what">{conclusion}</p>'
                f'<p class="fine">Try <b>{esc(suggestion)}</b>: {esc(example.hint)}</p></div>')
    flagged = after['evidence_update']['lost_all_support']
    used = [c for c in current if any(k in picked for s in c['support_sets'] for k in s['evidence_ids'])]
    if flagged:
        why = f'Every argument for {"it" if len(flagged) == 1 else "each"} uses a withdrawn measurement.'
    elif used:
        why = (f'{len(used)} conclusion{"s" if len(used) != 1 else ""} used it. '
               f'{"It has" if len(used) == 1 else "Each has"} another argument that still holds.')
    else:
        why = 'No conclusion uses it.'
    match = ''
    if recorded:
        match = ('<p class="match">✓ Identical to the recorded step.</p>' if after == recorded[0].work else
                 '<p class="mismatch">Differs from the recorded step.</p>')
    head = (f'<div class="result live"><span class="tag tag-live">Computed now</span>'
            f'<div class="numeral">{len(flagged)}</div>'
            f'<p class="what">of {len(current)} conclusions flagged</p><p>{esc(why)}</p>'
            f'<p class="fine" title="seed_work">Abducer’s runtime · {seconds * 1000:.1f} ms · no model call</p>'
            f'{match}</div>')
    if recorded and recorded[1]:
        rows = change_rows(example.run_id, recorded[0].work, recorded[1].work)
        meaning = ('Many mixtures are possible again. Average cubed energy can be any value above 164.0625. '
                   'The old mixture and its prediction 183.75 remain possible; they are no longer unique.'
                   if example.key == 'thermal' else
                   'The same spring strengths and prediction remain supported. The independent measurement 3 still supplies the needed constraint.')
        tail = ('<div class="result recorded"><span class="tag tag-recorded">Recorded</span>'
                f'<p class="what small">What the revised evidence establishes</p><p>{meaning}</p>'
                f'<ul class="next">{rows}</ul></div>')
    else:
        tail = ('<div class="result recorded quiet-result"><span class="tag tag-recorded">Recorded</span>'
                '<p class="fine">Not in the recorded run: no model reply to show.</p></div>')
    return head + tail


def page(key: str, picked: list[str]) -> tuple[str, str, str, str]:
    example = BY_KEY[key]
    return (problem_md(example), rounds_html(example, picked or []), map_html(example, picked or []),
            result_html(example, picked or []))
