# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Tabs and wiring for the Abducer demonstration.

Model output on screen is recorded. Runtime consequences are computed when the
reader asks, by the functions the evaluation used. Nothing calls a model.
"""
from __future__ import annotations

from functools import wraps
from pathlib import Path

import gradio as gr

from agentic.discovery.contracts import ContractError

import queue
import threading
import time

from . import live, plain, records, runtime, start, views
from .graph import argument_map, run_order
from .runtime import recorded_withdrawal
from .statements import MATH_DELIMITERS

APP_CSS = Path(__file__).with_name('style.css').read_text(encoding='utf-8')
# Gradio's own spacing, radii and type sizes follow the stylesheet's golden scale (13 x sqrt(phi)^k).
APP_THEME = gr.themes.Base(
    primary_hue='emerald', neutral_hue='slate',
    spacing_size=gr.themes.Size(name='golden_spacing', xxs='1px', xs='2px', sm='3px', md='5px', lg='8px',
                                xl='13px', xxl='21px'),
    radius_size=gr.themes.Size(name='golden_radius', xxs='2px', xs='3px', sm='5px', md='5px', lg='8px',
                               xl='13px', xxl='21px'),
    text_size=gr.themes.Size(name='golden_text', xxs='10.2px', xs='10.2px', sm='13px', md='13px', lg='16.5px',
                             xl='21px', xxl='34px'),
    font=['system-ui', 'sans-serif'], font_mono=['ui-monospace', 'monospace'])
# Plain white paper, in both browser color-scheme preferences.
_PALETTE = {
    'body_background_fill': '#ffffff', 'body_text_color': '#1c1b19',
    'body_text_color_subdued': '#6f6c66', 'background_fill_primary': '#ffffff',
    'background_fill_secondary': '#f6f6f4', 'border_color_primary': '#e2e2de',
    'border_color_accent': '#1c1b19', 'border_color_accent_subdued': '#e2e2de',
    'color_accent_soft': '#efefec', 'link_text_color': '#3f3d39',
    'block_background_fill': '#ffffff', 'block_border_color': '#e2e2de',
    'block_label_background_fill': '#ffffff', 'block_label_text_color': '#6f6c66',
    'block_title_text_color': '#1c1b19', 'block_info_text_color': '#6f6c66',
    'panel_background_fill': '#ffffff', 'panel_border_color': '#e2e2de',
    'input_background_fill': '#ffffff', 'input_background_fill_focus': '#ffffff',
    'input_background_fill_hover': '#f6f6f4', 'input_border_color': '#e2e2de',
    'input_border_color_focus': '#1c1b19', 'input_placeholder_color': '#9a958a',
    'button_primary_background_fill': '#1c1b19', 'button_primary_background_fill_hover': '#3f3d39',
    'button_primary_border_color': '#1c1b19', 'button_primary_text_color': '#ffffff',
    'button_primary_text_color_hover': '#ffffff',
    'button_secondary_background_fill': '#f6f6f4', 'button_secondary_background_fill_hover': '#efefec',
    'button_secondary_border_color': '#e2e2de', 'button_secondary_text_color': '#1c1b19',
    'accordion_text_color': '#1c1b19', 'table_text_color': '#1c1b19',
    'table_border_color': '#e2e2de', 'table_even_background_fill': '#ffffff',
    'table_odd_background_fill': '#ffffff', 'table_row_focus': '#efefec',
    'code_background_fill': '#f6f6f4', 'loader_color': '#1c1b19', 'slider_color': '#1c1b19',
    'checkbox_background_color': '#ffffff', 'checkbox_border_color': '#b5b0a4',
    'checkbox_background_color_selected': '#1c1b19', 'checkbox_border_color_selected': '#1c1b19',
    'checkbox_label_text_color': '#1c1b19',
}
APP_THEME.set(**{variant: value for name, value in _PALETTE.items()
                 for variant in (name, name + '_dark')}, color_accent='#1c1b19')

DEFAULT_RUN = 'thermal-walkthrough'
DEFAULT_RULE = 'statement'   # the attempt shown before the reader picks one
REPLAY_STEP_SECONDS = 0.618  # pause between the steps of a replayed round
LATTICE_RUN = 'lattice-retained-gpt62-rep0'
# (label, run, round whose final state is the starting point, observations to withdraw)
PRESETS = (
    ('Gas · withdraw Measurement 3', DEFAULT_RUN, 1, ['m03']),
    ('Springs · withdraw Measurement 4', LATTICE_RUN, 0, ['m04']),
    ('Springs · withdraw 3 and 4', LATTICE_RUN, 0, ['m03', 'm04']),
)
ABOUT = """
## What this is

Abducer keeps a scientific inquiry as typed records: **claims**, each with one or
more alternative **support sets** bound to exact versions of the evidence, and
**investigations** with a scope and a return condition. A small runtime owns the
bookkeeping. A language model writes the scientific content.

This app lets you inspect recorded inquiries and run that runtime yourself.

## What is recorded and what is live

| On screen | Source |
|---|---|
| Questions, evidence ledgers | Recorded task input, shown exactly as the dataset issued it |
| Claims, support arguments, investigations, activities, answers | **Recorded model output** from the paper's runs |
| Statuses after a recorded evidence step | Recorded runtime output |
| **Withdraw evidence** tab | **Computed now** by `seed_work` on your machine |
| **Runtime rules** tab | **Computed now** by `materialize_assessment` on your machine |
| **Run a round** tab | The inquiry loop `run_ordinary_inquiry`, run now; model text recorded, or from your model |
| Retained and reset tab | Recorded answers and checks; exact substitution precomputed by the exporter |

Nothing calls a language model or uses the network unless you enter a key in
*Run a round*. The live tabs import the functions the evaluation used, from
`agentic/discovery/inquiry.py` in this package.

## Limits

- The runtime **flags** claims that lost every support set and **rejects** assessments
  that break its rules. It does not judge whether a claim is true. No conclusion here
  is certified correct.
- Every scientific judgement shown was written by a model and is a record, not a result
  of this session.
- The lattice comparison is two repetitions with one model. Direct answering was also
  correct there, and retained state regressed on the optical problem. It is not evidence
  that typed records caused the difference: the design does not separate support records
  from access to the previous answer.
- Alternative support sets appear only in the lattice runs. Investigations appear only in
  the thermal walkthrough and one GPT-5.6 optical run.
- The thermal ledger records energy moments. The temperature moments quoted in the paper
  are in the model's text.

## Running a round yourself

*Run a round* re-runs a recorded evidence round through the inquiry loop: evidence update,
assessment, answer check, reassessment. With the recorded responses it needs no key and
must reproduce the record exactly; the page checks that. With your own model behind an
OpenAI-compatible endpoint, one round took 3 to 6 calls and 76,000 to 141,000 tokens in
the evaluation. The round's charter is the recorded one: the step that writes a charter,
and new questions, need the full research runtime, which this package does not include.

## Install and run

```bash
git clone --branch naacl2027-demo https://github.com/jmeadows17/abducer-demo.git abducer-demo && cd abducer-demo
uv run abducer-demo
# or, with pip only
python3 -m venv .venv && .venv/bin/pip install . && .venv/bin/abducer-demo
```

Each run's records can be downloaded from the Inquiry tab. They sit under `app/data/`,
copied from the evaluation archive; `app/export_records.py` shows how.

First-party code is MIT licensed, © 2026 Idiap Research Institute. Third-party
components keep their own licences. The interface was developed with AI coding assistants.
"""


def friendly(function):
    """Show a contract or selection problem in place, in the runtime's own words."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except (ContractError, ValueError, KeyError, IndexError) as error:
            raise gr.Error(str(error)) from error
    return wrapped


def live_label(item: live.Example) -> str:
    run = records.load_run(item.run_id)
    names = plain.measurement_names(live.inputs(item).task)
    return f'{run.meta["problem"]} · {plain.spell(item.withdrawn, names)} withdrawn'


def _step(run_id: str, position) -> tuple[records.Run, records.Step]:
    run = records.load_run(run_id)
    return run, run.steps[max(1, min(int(position or 1), len(run.steps))) - 1]


def _base(run: records.Run, step: records.Step) -> records.Step:
    """The checkpoint whose task matches the work it holds.

    A round's first checkpoint holds the previous round's work beside the new
    task, so the same work is read from the end of the previous round.
    """
    if step.boundary == 'before_evidence_update' and step.index:
        return run.steps[step.index - 1]
    return step


def _observation_choices(step: records.Step) -> list[tuple[str, str]]:
    return [(plain.measurement(row)['name'], row['id']) for row in runtime.active_observations(step.task)]


def withdraw_view(run_id: str, position, picked: list[str]) -> tuple[str, str]:
    run, step = _step(run_id, position)
    base = _base(run, step)
    if not picked:
        return ('<p class="quiet">Tick one or more observations, or use a preset.</p>', '')
    recorded = recorded_withdrawal(run, base, picked)
    if recorded:
        task = recorded[0].task
        task_note = f'Task: the recorded round-{recorded[0].round} task, as the dataset issued it.'
    else:
        task = runtime.withdrawn_task(base.task, picked)
        task_note = (f'Task: the recorded round-{base.round} task with a withdrawal envelope added here. '
                     'This withdrawal is not part of the recorded run.')
    work = base.work or {'claims': [], 'investigations': [], 'revision': 0}
    update = runtime.evidence_update(task, base.work)
    identical = update.work == recorded[0].work if recorded else None
    result = views.withdrawal_html(run.id, task, work, update.work, update.seconds, sorted(picked), task_note,
                                   identical)
    if recorded and recorded[1]:
        return result, views.recorded_reassessment_html(run.id, recorded[0], recorded[1])
    return result, views.no_recorded_reassessment_html()


def rule_view(kind: str, run_id: str, position) -> str:
    title = dict(runtime.ATTEMPTS)[kind]
    run, step = _step(run_id, position)
    response = run.rounds[step.round].result['response']
    attempt = runtime.attempt(kind, step.work, response)
    moved = ''
    if not attempt.applicable:
        fallback = records.load_run(DEFAULT_RUN)
        for candidate in fallback.steps:
            other = runtime.attempt(kind, candidate.work, fallback.rounds[candidate.round].result['response'])
            if other.applicable:
                moved = (f'{attempt.summary} Shown on a checkpoint where the attempt applies.')
                run, step, attempt = fallback, candidate, other
                break
    return views.attempt_html(title, f'{run.meta["label"]} — {step.label}', moved, attempt)


def create_app() -> gr.Blocks:
    first = records.load_run(DEFAULT_RUN)
    comparison = records.lattice_comparison()

    with gr.Blocks(title='Abducer demonstration') as app:
        gr.HTML('<span class="brand">ABDUCER</span><span class="tagline">Recorded inquiries · '
                'live runtime · no model calls</span>', elem_id='masthead')
        with gr.Column(elem_id='stage'), gr.Row(elem_id='checkpoint-bar'):
            run_box = gr.Dropdown(choices=records.run_choices(), value=DEFAULT_RUN, show_label=False,
                                  container=False, scale=0, min_width=377, elem_id='run-selector')
            round_buttons = [gr.Button(f'Round {number}', scale=0, min_width=89, size='sm',
                                       elem_classes='round-button') for number in range(3)]
            back = gr.Button('◀', scale=0, min_width=55, elem_id='step-back')
            forward = gr.Button('Next ▶', scale=0, min_width=89, variant='primary', elem_id='step-next')
            download = gr.DownloadButton('Records ⤓', size='sm', scale=0, min_width=89, elem_id='step-download')
        position = gr.State(first.first_step_with_claims() + 1)
        header = gr.HTML(elem_classes='demo-html', elem_id='step-header')

        with gr.Tabs(elem_id='workspace-tabs', selected='start') as tabs:
            with gr.Tab('Start', id='start', elem_id='start-tab'):
                gr.HTML(start.HERO, elem_classes='demo-html')
                with gr.Row(elem_id='start-head'):
                    example = gr.Radio([(e.label, e.key) for e in start.EXAMPLES], value='thermal',
                                       show_label=False, container=False, scale=0, min_width=0,
                                       elem_id='start-example')
                    start_steps = gr.HTML(start.stepper_html(0), elem_classes='demo-html', elem_id='start-steps')
                start_phase = gr.State(0)
                introduction = gr.HTML(start.introduction_html(start.EXAMPLES[0]),
                                       elem_classes='demo-html', elem_id='start-introduction')
                with gr.Accordion('Read the original task and mathematical assumptions', open=False,
                                  elem_id='start-original') as original:
                    start_problem = gr.Markdown(latex_delimiters=MATH_DELIMITERS, elem_classes='typeset problem')
                start_rounds = gr.HTML(elem_classes='demo-html', elem_id='start-rounds')
                with gr.Row(elem_id='start-stage', equal_height=False):
                    with gr.Column(scale=618, min_width=0, elem_id='start-left'):
                        gr.HTML('<h3 class="step">1 · Withdraw a measurement</h3>', elem_classes='demo-html')
                        evidence = gr.CheckboxGroup(
                            choices=start.observation_choices(start.EXAMPLES[0]), value=[],
                            show_label=False, container=False, elem_id='start-evidence')
                        gr.HTML('<h3 class="step">2 · The model’s conclusions, and what each rests on '
                                '<span class="tag tag-recorded">Recorded</span></h3>',
                                elem_classes='demo-html')
                        claim_list = gr.HTML(elem_classes='demo-html', elem_id='start-claims')
                    with gr.Column(scale=382, min_width=0, elem_id='start-right'):
                        gr.HTML('<h3 class="step">3 · What follows</h3>', elem_classes='demo-html')
                        outcome = gr.HTML(elem_classes='demo-html', elem_id='start-outcome')
                # One action row, always in the same place: the next step on the left, other tabs on the right.
                with gr.Row(elem_id='start-actions'):
                    start_back = gr.Button('← Back', scale=0, min_width=0, elem_id='start-back')
                    start_primary = gr.Button(start.primary_label('thermal', 0), variant='primary',
                                              scale=0, min_width=0, elem_id='start-primary')
                    start_skip = gr.Button('Skip to the support map', scale=0, min_width=0, elem_id='start-skip')
                    go_inquiry = gr.Button('Step through the inquiry  →', size='sm', scale=0, min_width=0,
                                           elem_classes='tab-link first')
                    go_rules = gr.Button('Break a rule  →', size='sm', scale=0, min_width=0, elem_classes='tab-link')
                    go_live = gr.Button('Run a round  →', size='sm', scale=0, min_width=0, elem_classes='tab-link')
                    go_compare = gr.Button('Compare methods  →', size='sm', scale=0, min_width=0,
                                           elem_classes='tab-link')

            with gr.Tab('Inquiry', id='inquiry', elem_id='inquiry-tab'):
                with gr.Row(elem_id='inquiry-row', equal_height=False):
                    with gr.Column(scale=382, min_width=0, elem_id='inquiry-left'):
                        gr.HTML('<div class="panel-head"><h3>The problem</h3>' + views.badge('input') + '</div>',
                                elem_classes='demo-html')
                        problem = gr.Markdown(latex_delimiters=MATH_DELIMITERS, elem_classes='typeset problem',
                                              elem_id='problem')
                        changes = gr.HTML(elem_classes='demo-html', elem_id='changes')
                        detail = gr.HTML(elem_classes='demo-html', elem_id='detail')
                    with gr.Column(scale=618, min_width=0, elem_id='inquiry-right'):
                        with gr.Row(elem_id='inquiry-head'):
                            gr.HTML('<div class="panel-head"><h3>Conclusions and what each rests on</h3></div>',
                                    elem_classes='demo-html', elem_id='claims-heading')
                            layout = gr.Radio([('Map', 'map'), ('Timeline', 'board')], value='map', show_label=False,
                                              container=False, scale=0, min_width=0, elem_id='map-or-board')
                        inquiry_map = gr.HTML(elem_classes='demo-html', elem_id='inquiry-map')
                        board = gr.HTML(elem_classes='demo-html', elem_id='status-grid', visible=False)

            with gr.Tab('Withdraw evidence', id='withdraw', elem_id='withdraw-tab'):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=236, min_width=0):
                        gr.Markdown('Withdraw measurements. The runtime returns the conclusions left without an argument.',
                                    elem_classes='quiet-note')
                        picked = gr.CheckboxGroup(label='Measurements', choices=[], value=[],
                                                  elem_id='withdraw-choices')
                        preset_buttons = [gr.Button(label, size='sm') for label, *_ in PRESETS]
                    with gr.Column(scale=618, min_width=0):
                        withdrawal = gr.HTML(elem_classes='demo-html', elem_id='withdrawal-result')
                    with gr.Column(scale=382, min_width=0):
                        reassessment = gr.HTML(elem_classes='demo-html', elem_id='recorded-reassessment')

            with gr.Tab('Run a round', id='live', elem_id='live-tab'):
                live_examples = live.examples()
                live_rounds = gr.HTML(elem_classes='demo-html', elem_id='live-rounds')
                with gr.Row(equal_height=False):
                    with gr.Column(scale=382, min_width=0, elem_id='live-left'):
                        gr.Markdown('Re-run one round of the inquiry: the evidence changes, the model reviews its '
                                    'conclusions, checks its answer and reviews again. The runtime validates '
                                    'every response.', elem_classes='quiet-note')
                        live_round = gr.Radio([(live_label(e), e.key) for e in live_examples], value=live_examples[0].key,
                                              label='Round', elem_id='live-round')
                        live_source = gr.Radio([('The recorded responses · no key', 'recorded'),
                                                ('Your model · API key', 'model')], value='recorded',
                                               label='Who writes the model’s part', elem_id='live-source')
                        with gr.Column(visible=False, elem_id='live-model') as live_model_box:
                            live_url = gr.Textbox('https://api.openai.com/v1', label='Endpoint (OpenAI-compatible)',
                                                  max_lines=1)
                            with gr.Row():
                                live_model = gr.Textbox('', label='Model name', max_lines=1)
                                live_key = gr.Textbox('', label='API key', type='password', max_lines=1)
                            gr.Markdown('3 to 6 calls and 76,000 to 141,000 tokens per round. The key goes only to '
                                        'this endpoint.', elem_classes='quiet-note')
                        live_run = gr.Button('Run the round', variant='primary', elem_id='live-run')
                    with gr.Column(scale=618, min_width=0):
                        live_out = gr.HTML(elem_classes='demo-html', elem_id='live-result')

            with gr.Tab('Runtime rules', id='rules', elem_id='rules-tab'):
                gr.Markdown('Try to change the record the wrong way. Read the runtime’s reply.',
                            elem_classes='quiet-note')
                with gr.Row():
                    with gr.Column(scale=382, min_width=0, elem_id='rules-list'):
                        rule_buttons = [(kind, gr.Button(title, size='sm')) for kind, title in runtime.ATTEMPTS]
                    with gr.Column(scale=618, min_width=0):
                        rule_result = gr.HTML(elem_classes='demo-html', elem_id='rule-result')

            with gr.Tab('Retained and reset', id='compare', elem_id='compare-tab'):
                with gr.Row(equal_height=True, elem_id='compare-head'):
                    with gr.Column(scale=618, min_width=0):
                        gr.HTML(f'<div class="caption">{views.plain(comparison["caption"])}</div>'
                                '<p class="quiet">Lattice, round 1: m04 withdrawn. GPT-6.2, low effort.</p>',
                                elem_classes='demo-html')
                    repetition = gr.Radio([('Repetition 0', 0), ('Repetition 1', 1)], value=0, show_label=False,
                                          scale=382, min_width=0, elem_id='repetition')
                with gr.Row():
                    columns = []
                    for weight in (236, 382, 382):  # Direct has the least to show
                        with gr.Column(scale=weight, min_width=0):
                            columns.append(gr.HTML(elem_classes='demo-html'))
                gr.HTML(views.badge('arithmetic'), elem_classes='demo-html md-badge')
                gr.Markdown(views.substitution_md(comparison), latex_delimiters=MATH_DELIMITERS,
                            elem_classes='typeset')

            with gr.Tab('About', id='about', elem_id='about-tab'):
                glossary = '## Words used here\n\n' + '\n'.join(f'- **{word}**: {meaning}.'
                                                               for word, meaning in plain.GLOSSARY.items())
                parts = ['## ' + part for part in (ABOUT + '\n' + glossary).split('\n## ') if part.strip()]
                parts[0] = parts[0].replace('## ## ', '## ')
                columns_md = ['\n\n'.join(parts[:2]), '\n\n'.join(parts[2:4]), '\n\n'.join(parts[4:])]
                with gr.Row(equal_height=False, elem_id='about-row'):
                    for index, (text, weight) in enumerate(zip(columns_md, (382, 382, 236))):
                        with gr.Column(scale=weight, min_width=0):
                            gr.Markdown(text, elem_classes='typeset about-col',
                                        elem_id='about-install' if index == 2 else None)

        view = [header, problem, changes, detail, inquiry_map, board, picked, withdrawal,
                reassessment, download,
                rule_result]

        @friendly
        def show(run_id, where):
            run, step = _step(run_id, where)
            previous = run.steps[step.index - 1] if step.index else None
            return {
                header: views.rounds_html(run, step.index), problem: views.problem_md(run, step.task),
                changes: views.changes_html(run, previous, step),
                inquiry_map: views.inquiry_map_html(run, step),
                detail: views.detail_html(run, step), board: views.board_html(run, step.index),
                picked: gr.CheckboxGroup(choices=_observation_choices(_base(run, step)), value=[]),
                withdrawal: '<p class="quiet">Tick one or more observations, or use a preset.</p>',
                reassessment: '', download: gr.DownloadButton(value=records.bundle_zip(run.id)),
                rule_result: rule_view(DEFAULT_RULE, run_id, where),
            }

        @friendly
        def open_run(run_id):
            run = records.load_run(run_id)
            start = run.first_step_with_claims() + 1
            return {position: start, **show(run_id, start)}

        @friendly
        def move(run_id, where, delta):
            run, step = _step(run_id, where)
            target = max(0, min(step.index + delta, len(run.steps) - 1)) + 1
            return {position: target, **show(run_id, target)}

        def preset(run_id, round_number, ids):
            run = records.load_run(run_id)
            target = [s for s in run.steps if s.round == round_number][-1].index + 1
            result, recorded = withdraw_view(run_id, target, ids)
            return {run_box: run_id, position: target,
                    **show(run_id, target), picked: gr.CheckboxGroup(
                        choices=_observation_choices(run.steps[target - 1]), value=ids),
                    withdrawal: result, reassessment: recorded}

        run_box.input(open_run, run_box, [position, *view])
        def jump(run_id, number):
            run = records.load_run(run_id)
            steps = [s for s in run.steps if s.round == number]
            target = (steps[1] if len(steps) > 1 else steps[0]).index + 1   # the round's evidence step
            return {position: target, **show(run_id, target)}

        for number, button in enumerate(round_buttons):
            button.click(friendly(lambda r, n=number: jump(r, n)), run_box, [position, *view])
        back.click(lambda r, w: move(r, w, -1), [run_box, position], [position, *view])
        forward.click(lambda r, w: move(r, w, 1), [run_box, position], [position, *view])
        picked.input(friendly(withdraw_view), [run_box, position, picked], [withdrawal, reassessment])
        for button, (_, run_id, round_number, ids) in zip(preset_buttons, PRESETS):
            button.click(friendly(lambda a=run_id, b=round_number, c=ids: preset(a, b, c)), None,
                         [run_box, position, *view])
        for kind, button in rule_buttons:
            button.click(friendly(lambda r, w, k=kind: rule_view(k, r, w)), [run_box, position], rule_result)
        repetition.change(lambda r: views.comparison_columns(comparison, r), repetition, columns)
        def go(tab_id):
            return gr.Tabs(selected=tab_id)

        start_outputs = [start_phase, start_steps, introduction, original, start_primary, start_back, start_skip,
                         evidence, start_problem, start_rounds, claim_list, outcome]

        def show_start(key, phase, ids):
            item = start.BY_KEY[key]
            problem_text, rounds, graph, result = start.page(key, ids)
            return {start_phase: phase, start_steps: start.stepper_html(phase),
                    # A markup marker controls the layout in CSS. Gradio 6.9 does not reliably
                    # refresh visibility on initially hidden Rows when their children update.
                    introduction: (start.introduction_html(item, added=phase > 0) if phase < 2
                                   else '<span class="start-inspecting" hidden></span>'),
                    original: gr.Accordion(open=False),
                    start_primary: gr.Button(value=start.primary_label(key, phase), visible=phase < 2),
                    start_back: gr.Button(visible=True), start_skip: gr.Button(visible=phase < 2),
                    evidence: gr.CheckboxGroup(choices=start.observation_choices(item), value=ids),
                    start_problem: problem_text, start_rounds: rounds,
                    claim_list: graph, outcome: result}

        def advance_start(key, phase):
            next_phase, ids = start.advance(key, phase)
            return show_start(key, next_phase, ids)

        start_primary.click(friendly(advance_start), [example, start_phase], start_outputs)
        start_back.click(friendly(lambda key, phase: show_start(key, max(phase - 1, 0), [])), [example, start_phase],
                         start_outputs)
        start_skip.click(friendly(lambda key: show_start(key, 2, [])), example, start_outputs)

        go_inquiry.click(lambda: go('inquiry'), None, tabs)
        go_rules.click(lambda: go('rules'), None, tabs)
        go_compare.click(lambda: go('compare'), None, tabs)
        go_live.click(lambda: go('live'), None, tabs)

        def live_start(key):
            item = live.example(key)
            given = live.inputs(item)
            return (views.live_start_html(item.run_id, live_label(item), given, len(given.package['calls'])),
                    views.rounds_html(records.load_run(item.run_id), None, only_round=item.round))

        def live_go(key, source, url, model, api_key):
            item = live.example(key)
            given = live.inputs(item)
            try:
                completion = (live.recorded_responses(given.package) if source == 'recorded'
                              else live.chat_completions(url, api_key, model))
            except live.ProviderError as error:
                yield views.panel('live', 'The round, step by step', f'<p class="rejected">{views.plain(error)}</p>')
                return
            label = given.package['model'] if source == 'recorded' else model.strip()
            events, shown, box = queue.Queue(), [], {}
            worker = threading.Thread(daemon=True, target=lambda: box.update(
                outcome=live.run_round(item, completion, label, events.put)))
            worker.start()
            waited = time.monotonic()
            if source == 'recorded':
                # The replay finishes in milliseconds; its steps are shown one at a time so it can be followed.
                worker.join()
                while not events.empty():
                    shown.append(events.get())
                for count in range(1, len(shown) + 1):
                    yield views.live_html(item.run_id, given, shown[:count], None, source, label)
                    time.sleep(REPLAY_STEP_SECONDS)
                yield views.live_html(item.run_id, given, shown, box['outcome'], source, label)
                return
            while worker.is_alive() or not events.empty():
                try:
                    shown.append(events.get(timeout=1.0))
                    waited = time.monotonic()
                except queue.Empty:
                    pass
                yield views.live_html(item.run_id, given, shown, None, source, label, waiting=time.monotonic() - waited)
            yield views.live_html(item.run_id, given, shown, box['outcome'], source, label)

        live_round.change(live_start, live_round, [live_out, live_rounds])
        live_source.change(lambda s: gr.Column(visible=s == 'model'), live_source, live_model_box)
        layout.change(lambda v: (gr.HTML(visible=v == 'map'), gr.HTML(visible=v == 'board')), layout,
                      [inquiry_map, board], show_progress='hidden')
        live_run.click(live_go, [live_round, live_source, live_url, live_model, live_key], live_out)
        app.load(lambda: live_start(live_examples[0].key), None, [live_out, live_rounds])
        example.change(friendly(lambda key: show_start(key, 0, [])), example, start_outputs)
        evidence.input(friendly(start.page), [example, evidence], [start_problem, start_rounds, claim_list, outcome])
        app.load(lambda: show_start('thermal', 0, []), None, start_outputs)
        app.load(show, [run_box, position], view)
        app.load(lambda: views.comparison_columns(comparison, 0), None, columns)
    return app


# The app is laid out on one 1600 x 900 (16:9) canvas and scaled to the window, so no tab scrolls.
# --reserve-bottom lets the video recorder keep room for captions.
FIT_SCRIPT = '''<script>
(() => {
  const W = 1600, H = 900;
  function fit() {
    const c = document.querySelector('.gradio-container');
    if (!c) return requestAnimationFrame(fit);
    const reserve = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--reserve-bottom')) || 0;
    const s = Math.min(window.innerWidth / W, (window.innerHeight - reserve) / H);
    // Set on the root, not the container: Gradio rewrites the container's inline style.
    document.documentElement.style.setProperty('--fit', s);
    document.documentElement.style.setProperty('--fit-left', Math.max(0, (window.innerWidth / s - W) / 2) + 'px');
  }
  // Reading panels close on a click outside them or on Esc; opening one closes any other.
  function closePanels(except) {
    document.querySelectorAll('details.pop[open]').forEach(d => { if (d !== except) d.removeAttribute('open'); });
  }
  document.addEventListener('click', (event) => {
    if (event.target.closest('.pop-body')) return;
    const summary = event.target.closest('details.pop > summary');
    closePanels(summary ? summary.parentElement : null);
  });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closePanels(null); });
  window.addEventListener('resize', fit);
  window.addEventListener('load', fit);
  window.abducerFit = fit;
  fit();
})();
</script>'''


def launch(port: int = 7860, open_browser: bool = True) -> None:
    create_app().queue(default_concurrency_limit=4).launch(
        server_name='127.0.0.1', server_port=port, share=False, inbrowser=open_browser,
        theme=APP_THEME, css=APP_CSS, head=FIT_SCRIPT, footer_links=[])
