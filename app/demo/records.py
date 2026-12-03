# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Load exported inquiry records. Reads files only; no inquiry rule lives here."""
from __future__ import annotations

import json
import tempfile
import zipfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data'

# What each recorded checkpoint boundary is, and who produced the state it holds.
BOUNDARIES = {
    'before_bootstrap': ('runtime', 'Round starts with no retained work'),
    'before_evidence_update': ('runtime', 'Round starts with the work retained from the previous round'),
    'after_evidence_update': ('runtime', 'Runtime applies the evidence update'),
    'after_reassessment': ('model', 'Model assessment, accepted by the runtime'),
    'after_ordinary_activity': ('model', 'Model completes the selected activity'),
    'after_unavailable_read': ('runtime', 'Selected reading was unavailable'),
    'after_answer_check_unavailable': ('runtime', 'Answer check was unavailable'),
    'after_answer_reassessment_unavailable': ('runtime', 'Reassessment after the answer check was unavailable'),
    'after_response_presentation_check': ('model', 'Model formats the final response'),
}
ACTIVITY_BOUNDARIES = ('after_ordinary_activity', 'after_unavailable_read', 'after_answer_check_unavailable')


def _load(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


@dataclass(frozen=True)
class Step:
    index: int               # position in the whole run
    round: int
    number: int              # checkpoint number within the round
    boundary: str
    author: str              # 'runtime' or 'model'
    description: str
    task: dict               # the round's task, as recorded in the checkpoint
    work: dict | None        # scientific_work; None before the first evidence update
    tokens: int | None
    model_calls: int
    activity: dict | None    # the activity completed at this step, if any
    last_in_round: bool

    @property
    def label(self) -> str:
        return f'Round {self.round} · step {self.number + 1} · {self.description}'


@dataclass(frozen=True)
class Round:
    number: int
    request: dict
    result: dict             # ordinary/result.json: activities, assessment, response
    record: dict             # the record's own result.json
    answer_check_work: dict | None
    folder: Path


@dataclass(frozen=True)
class Run:
    meta: dict
    rounds: tuple[Round, ...]
    steps: tuple[Step, ...] = field(repr=False)

    @property
    def id(self) -> str:
        return self.meta['id']

    def first_step_with_claims(self) -> int:
        return next((s.index for s in self.steps if s.work and s.work['claims']), 0)

    def has_investigations(self) -> bool:
        return any(s.work and s.work['investigations'] for s in self.steps)


@lru_cache(maxsize=1)
def index() -> dict:
    return _load(DATA / 'index.json')


def run_choices() -> list[tuple[str, str]]:
    return [(run['label'], run['id']) for run in index()['runs']]


@lru_cache(maxsize=None)
def load_run(run_id: str) -> Run:
    meta = next((run for run in index()['runs'] if run['id'] == run_id), None)
    if meta is None:
        raise ValueError('Choose one of the listed runs')
    rounds, steps = [], []
    for entry in meta['rounds']:
        folder = DATA / run_id / f"round-{entry['round']}"
        result = _load(folder / 'artifacts/ordinary/result.json')
        check = folder / 'artifacts/ordinary/work/answer-check.json'
        rounds.append(Round(entry['round'], _load(folder / 'request.json'), result,
                            _load(folder / 'result.json'), _load(check) if check.is_file() else None, folder))
        paths = sorted((folder / 'artifacts/inquiry').glob('*.json'))
        activities = iter(result['activities'])
        for number, path in enumerate(paths):
            checkpoint = _load(path)
            boundary = checkpoint['boundary']
            author, description = BOUNDARIES.get(boundary, ('runtime', boundary))
            steps.append(Step(
                index=len(steps), round=entry['round'], number=number, boundary=boundary, author=author,
                description=description, task=checkpoint['task'], work=checkpoint['scientific_work'],
                tokens=checkpoint.get('tokens'), model_calls=checkpoint.get('model_calls', 0),
                activity=next(activities, None) if boundary in ACTIVITY_BOUNDARIES else None,
                last_in_round=number == len(paths) - 1))
    return Run(meta, tuple(rounds), tuple(steps))


def lattice_comparison() -> dict:
    return _load(DATA / 'lattice-comparison.json')


@lru_cache(maxsize=None)
def bundle_zip(run_id: str) -> str:
    """Zip one run's exported records for download."""
    run = load_run(run_id)
    folder = DATA / run.id
    target = Path(tempfile.mkdtemp(prefix='abducer-demo-')) / f'{run.id}.zip'
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f'{run.id}/run.json', json.dumps(run.meta, indent=1, ensure_ascii=False))
        for path in sorted(p for p in folder.rglob('*') if p.is_file()):
            archive.write(path, f'{run.id}/{path.relative_to(folder)}')
    return str(target)
