# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Run one recorded evidence round again through the inquiry loop.

The loop is ``run_ordinary_inquiry`` from ``agentic.discovery.inquiry``, the
function the evaluation ran. It receives the recorded round's task, charter,
retained work and prior context unchanged. Only the source of the model's
responses is chosen here:

- the responses recorded in the evaluation, replayed in order (no key); or
- a model behind an OpenAI-compatible chat-completions endpoint (the reader's key).

This module decides nothing about claims: the runtime validates every response
and applies it, exactly as in the recorded run.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from agentic.discovery.contracts import ContractError
from agentic.discovery.inquiry import InquiryTrace, run_ordinary_inquiry
from agentic.discovery.task_context import DiscoveryTaskSpec

from . import records


class ProviderError(RuntimeError):
    """The model endpoint could not be used. The message never contains the key."""


@dataclass(frozen=True)
class Example:
    key: str
    label: str
    run_id: str
    round: int
    withdrawn: tuple[str, ...]


def examples() -> list[Example]:
    return [Example(e['key'], e['label'], e['run'], e['round'], tuple(e['withdrawn']))
            for e in records.index().get('live', [])]


def example(key: str) -> Example:
    found = next((e for e in examples() if e.key == key), None)
    if found is None:
        raise ValueError('Choose one of the listed rounds')
    return found


@dataclass(frozen=True)
class Inputs:
    """Everything the recorded round's loop received."""
    task: dict
    prior_work: dict          # the previous round's final work
    recorded: tuple           # the recorded checkpoints of this round, in order
    package: dict             # live.json: charter, prior context, leading messages, recorded calls


def inputs(item: Example) -> Inputs:
    run = records.load_run(item.run_id)
    steps = [s for s in run.steps if s.round == item.round]
    previous = [s for s in run.steps if s.round == item.round - 1][-1]
    package = json.loads((records.DATA / item.run_id / f'round-{item.round}' / 'live.json').read_text(encoding='utf-8'))
    return Inputs(steps[0].task, previous.work, tuple(steps), package)


def messages_digest(messages: list[dict]) -> str:
    encoded = json.dumps(messages, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    # A later request quotes the digest of the previous model record, which includes the time it
    # completed. That one field is masked; everything else must match exactly.
    encoded = re.sub(r'authored_record_digest\\":\\"sha256:[0-9a-f]{64}', 'authored_record_digest\\":\\"sha256:-', encoded)
    return 'sha256:' + hashlib.sha256(encoded.encode('utf-8')).hexdigest()


# --- Where the model's responses come from --------------------------------------------

def recorded_responses(package: dict) -> Callable:
    """Replay the evaluation's model responses in order. Makes no network call."""
    calls = iter(package['calls'])

    def completion(**request):
        call = next(calls, None)
        if call is None:
            raise ProviderError('The loop asked for more responses than the recording holds.')
        return {'choices': [{'message': {'content': call['content']}, 'finish_reason': call['finish_reason']}],
                'usage': call['usage'], 'recorded': True, 'recorded_messages_digest': call['messages_digest']}
    return completion


def chat_completions(base_url: str, api_key: str, model: str, timeout: float = 300.0) -> Callable:
    """A model behind an OpenAI-compatible ``/chat/completions`` endpoint."""
    if not base_url.strip().lower().startswith(('https://', 'http://127.0.0.1', 'http://localhost')):
        raise ProviderError('Use an https:// endpoint (http:// is accepted only for this machine).')
    if not model.strip():
        raise ProviderError('Name the model to call.')
    url = base_url.strip().rstrip('/') + '/chat/completions'

    def post(body: dict) -> dict:
        request = urllib.request.Request(
            url, data=json.dumps(body).encode('utf-8'), method='POST',
            headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {api_key.strip()}'})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            detail = error.read().decode('utf-8', errors='replace')[:600]
            raise _HttpFailure(error.code, detail) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ProviderError(f'Could not reach the endpoint: {getattr(error, "reason", error)}') from None
        except ValueError:
            raise ProviderError('The endpoint did not return JSON.') from None

    def completion(**request):
        body = {'model': model.strip(), **request}
        for _ in range(3):
            try:
                answer = post(body)
                break
            except _HttpFailure as failure:
                # Some providers name the output ceiling differently or lack JSON mode.
                if failure.code == 400 and 'max_completion_tokens' in failure.detail and 'max_tokens' in body:
                    body['max_completion_tokens'] = body.pop('max_tokens')
                elif failure.code == 400 and 'response_format' in failure.detail and 'response_format' in body:
                    body.pop('response_format')
                else:
                    raise ProviderError(f'The endpoint answered HTTP {failure.code}: '
                                        f'{failure.detail.replace(api_key.strip() or chr(0), "[key]")}') from None
        else:
            raise ProviderError('The endpoint kept rejecting the request.')
        if not isinstance(answer, dict) or not isinstance(answer.get('choices'), list):
            raise ProviderError('The endpoint returned no completion.')
        return {'choices': answer['choices'][:1], 'usage': answer.get('usage') or {}}
    return completion


class _HttpFailure(Exception):
    def __init__(self, code: int, detail: str):
        super().__init__(code)
        self.code, self.detail = code, detail


# --- Running the round -------------------------------------------------------------------

@dataclass
class Event:
    kind: str                 # 'checkpoint', 'call', 'rejected', 'done', 'failed'
    title: str
    author: str = 'runtime'   # 'runtime' or 'model'
    work: dict | None = None
    detail: str = ''
    seconds: float = 0.0
    tokens: int | None = None


@dataclass
class Outcome:
    events: list = field(default_factory=list)
    result: dict | None = None      # run_ordinary_inquiry's bundle
    error: str = ''
    requests: list = field(default_factory=list)   # digest of every request the loop sent
    model_calls: int = 0
    tokens: int | None = None
    seconds: float = 0.0

    @property
    def work(self) -> dict | None:
        return self.result['work'] if self.result else None


STAGES = {'assess': 'Model writes its assessment', 'activity': 'Model carries out the activity it chose',
          'answer-check': 'Model checks the proposed answer',
          'answer-check-reassess': 'Model reassesses after the check'}


def run_round(item: Example, completion: Callable, model_id: str, on_event: Callable[[Event], None] | None = None,
              ) -> Outcome:
    """Run the recorded round's loop with ``completion`` as the model."""
    given = inputs(item)
    package = given.package
    outcome = Outcome()
    started = time.monotonic()

    def emit(event: Event) -> None:
        outcome.events.append(event)
        if on_event:
            on_event(event)

    def with_context(**request):
        # The evaluation put two system messages before every request; they are sent unchanged.
        messages = [*package['leading_messages'], *request['messages']]
        outcome.requests.append(messages_digest(messages))
        return completion(**{**request, 'messages': messages})

    trace = InquiryTrace(with_context)

    def checkpoint(boundary: str, work: dict) -> None:
        author, description = records.BOUNDARIES.get(boundary, ('runtime', boundary))
        calls = trace.snapshot()
        emit(Event('checkpoint', description, author, work=json.loads(json.dumps(work)), detail=boundary,
                   seconds=time.monotonic() - started, tokens=calls['tokens']))

    folder = Path(tempfile.mkdtemp(prefix='abducer-live-'))
    try:
        outcome.result = run_ordinary_inquiry(
            workspace=folder, root=folder / 'round', task=DiscoveryTaskSpec.from_dict(given.task),
            run_id='live-round', model_id=model_id, completion=trace, public_fetch=None,
            charter=package['charter'], prior_work=json.loads(json.dumps(given.prior_work)),
            checkpoint=checkpoint, max_activities=package['max_activities'],
            prior_context=package['prior_context'], response_delivery=package['response_delivery'])
        emit(Event('done', 'Round complete', seconds=time.monotonic() - started))
    except ContractError as error:
        outcome.error = f'The runtime did not accept the model\'s output: {error}'
        emit(Event('failed', outcome.error))
    except ProviderError as error:
        outcome.error = str(error)
        emit(Event('failed', outcome.error))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    calls = trace.snapshot()
    outcome.model_calls, outcome.tokens, outcome.seconds = calls['model_calls'], calls['tokens'], time.monotonic() - started
    return outcome


def recorded_requests(item: Example) -> list[str]:
    return [call['messages_digest'] for call in inputs(item).package['calls']]
