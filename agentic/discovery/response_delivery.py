"""Versioned, public-only answer delivery; never repair scientific content."""
from copy import deepcopy

from jsonschema import Draft202012Validator

POLICY = 'scientific_response_v1'


def check_policy(policy):
    if policy not in (None, POLICY):
        raise ValueError('Unknown response delivery policy')


def delivery_schema(schema, policy=None):
    """Keep readable field types and target variants, discard cosmetic limits.

    No truncation, deduplication, numerical coercion or answer selection occurs.
    The original public contract remains available for formatting diagnostics.
    Transport byte/time ceilings still apply to both methods.
    """
    check_policy(policy)
    if policy is None:
        return schema
    def relax(value):
        if isinstance(value, list):
            return [relax(v) for v in value]
        if not isinstance(value, dict):
            return value
        return {k: True if k == 'additionalProperties' else relax(v) for k, v in value.items()
                if k not in ('minLength', 'maxLength', 'minimum', 'maximum',
                             'minItems', 'maxItems', 'uniqueItems')}
    return relax(deepcopy(schema))


def diagnostics(response, original_schema):
    errors = sorted(Draft202012Validator(original_schema).iter_errors(response),
                    key=lambda e: str(list(e.path)))
    return {'policy': POLICY, 'original_schema_valid': not errors,
            'format_issues': [{'path': list(e.path), 'rule': e.validator} for e in errors],
            'scientific_truth_verified': False,
            'content_policy': 'Original scientific content retained; no model presentation or repair.'}
