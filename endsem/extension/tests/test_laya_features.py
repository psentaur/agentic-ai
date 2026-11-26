"""Boundary/provenance checks; fixtures are never written to real feature caches."""
import copy
import tempfile
import unittest
from pathlib import Path

from experiment_next.core import digest, write_json
from experiment_next.jev import FeatureUnavailable
from experiment_next.laya_features import (LayaClient, MODEL, REVISION, SDK_VERSION, SETTINGS,
                                           QUESTIONS, make_protocol, request_body, validate_response)


def protocol():
    return make_protocol({'files': {'model.safetensors': {'sha256': 'fixture-only', 'bytes': 1}}},
                         {'laya': SDK_VERSION})


def response():
    return {'model': MODEL+'@'+REVISION,
            'answers': {name: {'type': 'choice', 'choice': 'b', 'probabilities': {'a': .25, 'b': .75}}
                        for name in QUESTIONS}, 'usage': {'input_tokens': 100, 'output_tokens': 0}}


class LayaFeatureTests(unittest.TestCase):
    def test_question_only_boundary_and_defensive_copies(self):
        value = request_body('question', 'bn')
        self.assertEqual(set(value['state']), {'question', 'language'})
        self.assertEqual(value['state']['language'], 'Bengali')
        value['questions']['part_whole']['criteria']['a'] = 'changed'
        self.assertNotEqual(value['questions'], QUESTIONS)
        for invalid in ['', None]:
            with self.assertRaises(ValueError):
                request_body(invalid, 'en')
        with self.assertRaises(ValueError):
            request_body('question', 'xx')

    def test_binary_probability_semantics(self):
        values = validate_response(response())
        self.assertEqual(set(values), {'laya_'+key for key in QUESTIONS})
        self.assertTrue(all(value == .25 for value in values.values()))

    def test_invalid_predictions_rejected(self):
        cases = []
        for invalid in (True, '0.1', float('nan'), float('inf'), -1, 2):
            value = response()
            value['answers']['part_whole']['probabilities']['a'] = invalid
            cases.append(value)
        value = response()
        value['answers']['part_whole']['probabilities']['b'] = .2
        cases.append(value)
        value = response()
        value['answers']['part_whole']['choice'] = 'a'
        cases.append(value)
        value = response()
        value['usage']['output_tokens'] = 1
        cases.append(value)
        value = response()
        value['model'] = 'jev-latest'
        cases.append(value)
        for value in cases:
            with self.assertRaises(FeatureUnavailable):
                validate_response(value)

    def test_sdk_four_decimal_rounding_preserves_positive_feature(self):
        value=response()
        value['answers']['comparison_relationship']['choice']='b'
        value['answers']['comparison_relationship']['probabilities']={'a':.2929,'b':.7070}
        features=validate_response(value)
        self.assertEqual(features['laya_comparison_relationship'],.2929)
        self.assertEqual(value['answers']['comparison_relationship']['probabilities']['b'],.7070)
        value['answers']['comparison_relationship']['probabilities']['b']=.7069
        with self.assertRaises(FeatureUnavailable):
            validate_response(value)

    def test_offline_missing_never_calls_model(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FeatureUnavailable):
                LayaClient(folder, protocol()).extract('question', 'en')
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_cache_validates_provenance_and_response_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            client = LayaClient(folder, protocol())
            body = request_body('question', 'en')
            key = client.request_key(body)
            saved = {'source': 'laya_local', 'request': body, 'request_key': key,
                     'protocol_sha256': client.protocol_hash, 'response': response(),
                     'response_sha256': digest(response()), 'truncation_check': {'passed': True},
                     'latency_seconds': .1, 'attempts': 1}
            path = Path(folder)/(key+'.json')
            write_json(path, saved)
            _, metadata = client.extract('question', 'en')
            self.assertTrue(metadata['cache_hit'])
            for field, invalid in [('source', 'typesafe_live'), ('response_sha256', 'bad'),
                                   ('truncation_check', {'passed': False}), ('latency_seconds', -1)]:
                changed = copy.deepcopy(saved)
                changed[field] = invalid
                write_json(path, changed)
                with self.assertRaises(FeatureUnavailable):
                    client.extract('question', 'en')

    def test_protocol_and_request_changes_cannot_reuse_features(self):
        with tempfile.TemporaryDirectory() as folder:
            original = LayaClient(folder, protocol())
            changed = protocol()
            changed['extraction_versions']['torch'] = 'another-runtime'
            other = LayaClient(folder, changed)
            self.assertNotEqual(original.request_key(request_body('q', 'en')),
                                other.request_key(request_body('q', 'en')))
            invalid = protocol()
            invalid['revision'] = 'main'
            with self.assertRaises(FeatureUnavailable):
                LayaClient(folder, invalid)


if __name__ == '__main__':
    unittest.main()
