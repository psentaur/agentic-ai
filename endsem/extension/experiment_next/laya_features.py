"""Pinned, local-only Laya structural features. No API calls or solver answers."""
from __future__ import annotations

import copy
import math
import os
import time
from pathlib import Path

from .core import digest, now, read_json, sha, write_json
from .jev import LANGUAGES, QUESTIONS as DEFINITIONS, FeatureUnavailable

MODEL = 'convaiinnovations/laya-multilingual'
REVISION = '1720e3e3357cfe1e281542e223f8273b0890ca34'
SDK_VERSION = '0.3.20'
ADAPTER_VERSION = 1
# Use one multilingual checkpoint for all languages. Neutral choice labels avoid the
# documented false/true-label shortcut. This schema is fixed before inference.
QUESTIONS = {name: {'type': 'choice', 'instructions': item['instructions'],
                    'criteria': {'a': item['criteria']['true'], 'b': item['criteria']['false']}}
             for name, item in DEFINITIONS.items()}
SETTINGS = {'device': 'cpu', 'max_len': 1024, 'head_max_len': 256,
            'threads': 4, 'seed': 42, 'fast': False, 'compile': False}


def request_body(question, language):
    if language not in LANGUAGES or not isinstance(question, str) or not question.strip():
        raise ValueError('A nonempty question and en/bn/te language are required')
    return {'model': MODEL+'@'+REVISION,
            'state': {'question': question, 'language': LANGUAGES[language]},
            'questions': copy.deepcopy(QUESTIONS), 'settings': copy.deepcopy(SETTINGS)}


def validate_protocol(protocol):
    if (protocol.get('model') != MODEL or protocol.get('revision') != REVISION
            or protocol.get('sdk_version') != SDK_VERSION or protocol.get('settings') != SETTINGS
            or protocol.get('questions') != QUESTIONS or protocol.get('adapter_version') != ADAPTER_VERSION):
        raise FeatureUnavailable('Laya protocol does not match the pinned model/schema/runtime settings')
    if not isinstance(protocol.get('model_files'), dict) or 'model.safetensors' not in protocol['model_files']:
        raise FeatureUnavailable('Pinned Laya model file hashes are missing')


def validate_response(response):
    if not isinstance(response, dict) or response.get('model') != MODEL+'@'+REVISION:
        raise FeatureUnavailable('Laya model identity does not match')
    answers = response.get('answers')
    if not isinstance(answers, dict) or set(answers) != set(QUESTIONS):
        raise FeatureUnavailable('Laya response has missing or unexpected features')
    features = {}
    for name, answer in answers.items():
        if not isinstance(answer, dict) or answer.get('type') != 'choice':
            raise FeatureUnavailable('Laya feature is not a binary choice')
        probabilities = answer.get('probabilities')
        if (not isinstance(probabilities, dict) or set(probabilities) != {'a', 'b'}
                or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1
                       for v in probabilities.values())
                or abs(sum(probabilities.values())-1) > 1.00001e-4
                or answer.get('choice') not in probabilities):
            raise FeatureUnavailable('Invalid Laya probabilities')
        if probabilities[answer['choice']] < max(probabilities.values())-1e-6:
            raise FeatureUnavailable('Laya choice disagrees with its probabilities')
        features['laya_'+name] = float(probabilities['a'])
    usage = response.get('usage')
    if not isinstance(usage, dict) or any(type(usage.get(k)) is not int or usage[k] < 0
                                        for k in ('input_tokens', 'output_tokens')):
        raise FeatureUnavailable('Invalid Laya token usage')
    if usage['output_tokens'] != 0:
        raise FeatureUnavailable('Local decision extraction must not generate text')
    return features


class LayaClient:
    provider_name = 'laya'

    def __init__(self, cache, protocol, agent=None):
        self.cache = Path(cache)
        self.protocol = copy.deepcopy(protocol)
        validate_protocol(self.protocol)
        self.protocol_hash = digest(self.protocol)
        self.agent = agent

    def request_key(self, body):
        return digest({'adapter_version': ADAPTER_VERSION, 'source': 'laya_local',
                       'protocol_sha256': self.protocol_hash, 'request': body})

    def extract(self, question, language):
        body = request_body(question, language)
        key = self.request_key(body)
        path = self.cache / (key+'.json')
        if path.exists():
            try:
                saved = read_json(path)
                features = validate_response(saved['response'])
                if (saved['source'] != 'laya_local' or saved['request_key'] != key
                        or saved['protocol_sha256'] != self.protocol_hash or saved['request'] != body
                        or saved['response_sha256'] != digest(saved['response'])
                        or saved['truncation_check']['passed'] is not True
                        or type(saved['latency_seconds']) not in (int, float)
                        or not math.isfinite(saved['latency_seconds']) or saved['latency_seconds'] < 0
                        or type(saved['attempts']) is not int or saved['attempts'] != 1):
                    raise FeatureUnavailable('Laya cached feature provenance does not match')
                return features, {**saved, 'cache_hit': True}
            except (OSError, ValueError, TypeError, KeyError):
                raise FeatureUnavailable('Invalid or corrupted local Laya cache') from None
        if self.agent is None:
            raise FeatureUnavailable('No genuine cached Laya feature; offline mode never invents probabilities')
        self.cache.mkdir(parents=True, exist_ok=True)
        lock = path.with_suffix('.lock')
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise FeatureUnavailable('Another process owns this Laya extraction') from None
        os.close(descriptor)
        try:
            if path.exists():
                return self.extract(question, language)
            import torch
            started = time.perf_counter()
            truncation = check_no_truncation(self.agent, body)
            with torch.inference_mode():
                raw = self.agent.predict(body['state'], body['questions'],
                                         max_len=SETTINGS['max_len'], head_max_len=SETTINGS['head_max_len'])
            response = {**raw, 'model': MODEL+'@'+REVISION}
            values = validate_response(response)
            saved = {'source': 'laya_local', 'created_at': now(), 'request': body, 'request_key': key,
                     'protocol_sha256': self.protocol_hash, 'response': response,
                     'response_sha256': digest(response), 'truncation_check': truncation,
                     'latency_seconds': time.perf_counter()-started, 'attempts': 1,
                     'device_after': str(self.agent.device), 'api_charge_usd': 0}
            if saved['device_after'] != SETTINGS['device']:
                raise FeatureUnavailable('Laya device changed unexpectedly')
            write_json(path, saved)
            return values, {**saved, 'cache_hit': False}
        finally:
            lock.unlink(missing_ok=True)


def check_no_truncation(agent, body):
    """Reject dropped question/option/state tokens rather than silently scoring them."""
    from laya.common import build_sequence, render_options, serialize_state
    tok = agent.tok
    state_ids = tok(serialize_state(body['state']).replace(tok.mask_token, ' '),
                    add_special_tokens=False)['input_ids']
    longest = 0
    for name, definition in body['questions'].items():
        internal = agent._to_internal(definition)
        head = tok('%s question: %s' % (internal['t'], internal['ins'].replace(tok.mask_token, ' ')),
                   add_special_tokens=False)['input_ids']
        options = [tok(' '+s.replace(tok.mask_token, ' '), add_special_tokens=False)['input_ids']
                   for s in render_options(internal)]
        option_tokens = sum(1+len(o) for o in options)
        expected = 4+len(head)+option_tokens+len(state_ids)
        if (any(len(o) > 48 for o in options) or option_tokens > SETTINGS['head_max_len']-16
                or len(head) > max(8, SETTINGS['head_max_len']-option_tokens)
                or expected > SETTINGS['max_len']):
            raise FeatureUnavailable('Laya would truncate question, criterion or state: '+name)
        sequence, markers = build_sequence(tok, body['state'], internal, SETTINGS['max_len'],
                                            SETTINGS['head_max_len'], state_ids=state_ids)
        if len(sequence) != expected or len(markers) != 2:
            raise FeatureUnavailable('Laya sequence construction differs from audited format')
        longest = max(longest, len(sequence))
    return {'passed': True, 'state_tokens': len(state_ids), 'longest_sequence_tokens': longest}


def make_protocol(download, versions):
    return {'adapter_version': ADAPTER_VERSION, 'model': MODEL, 'revision': REVISION,
            'sdk_version': SDK_VERSION, 'model_files': download['files'],
            'settings': copy.deepcopy(SETTINGS), 'questions': copy.deepcopy(QUESTIONS),
            'extraction_versions': versions, 'adapter_sha256': sha(Path(__file__)),
            'question_definitions_sha256': sha(Path(__file__).with_name('jev.py')),
            'scope': 'development only; question and language only; no reference or solver outputs',
            'probability_limit': 'Scores are proposed structural features, not validated calibration or solver correctness probabilities.'}
