"""Question-only Jev feature extraction. Importing this module never makes a request."""
from __future__ import annotations

import math
import copy
import os
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path

from .core import digest, now, read_json, write_json

ENDPOINT = "https://api.typesafe.ai/v1/systemone"
MODEL = "jev-1.14.0"
ADAPTER_VERSION = 1
LANGUAGES = {"en": "English", "bn": "Bengali", "te": "Telugu"}


def proposition(instructions, yes, no):
    return {"type": "noul", "instructions": instructions,
            "criteria": {"true": yes, "false": no}}


QUESTIONS = {
    "fraction_or_percent": proposition(
        "Does the problem use a fractional share or a percentage of a quantity? Judge the problem in its original language; do not solve it.",
        "A fraction, percentage, half, third, or another fractional share is a stated relationship.",
        "There is no fractional-share or percentage relationship. A decimal alone is insufficient."),
    "rate_or_equal_groups": proposition(
        "Does the problem use a per-unit rate or repeated groups of equal size? Judge the problem; do not solve it.",
        "A per-item price, speed, per-time production, or equal-size repeated groups is part of the stated relationship.",
        "No per-unit rate or equal-size group relationship is stated."),
    "unit_conversion": proposition(
        "Does answering the question require converting between different units for the same kind of quantity? Do not calculate the answer.",
        "For example minutes to hours, centimetres to metres, or explicitly different currency units must be converted.",
        "No unit conversion is needed. Multiplying an item count by price, or using a speed, alone is not unit conversion."),
    "comparison_relationship": proposition(
        "Does the problem state that one quantity is more, less, or a multiple of another quantity? Do not solve it.",
        "An explicit relative comparison relates two quantities, such as five more, three fewer, or twice as many.",
        "No relative comparison between quantities is stated. Merely asking for a total or remainder is insufficient."),
    "part_whole": proposition(
        "Does the problem relate parts to a total, or describe a remainder after removing some parts? Do not solve it.",
        "The problem combines parts into a total, divides a total into parts, or removes used/sold/lost parts to find a remainder.",
        "There is no part-total or remaining-quantity relationship."),
    "linked_intermediate": proposition(
        "Does the requested answer depend on an intermediate quantity that must first be obtained from other stated quantities? Judge structure without giving a solution.",
        "At least two linked arithmetic operations are needed, and a result of one operation supplies a later operation.",
        "One arithmetic operation suffices, or the answer is directly stated. Several numbers alone do not establish a linked intermediate."),
}


class FeatureUnavailable(RuntimeError):
    """A real feature could not be obtained. Never substitute invented probabilities."""


def request_body(question, language):
    # Explicit arguments and a newly constructed whitelist prevent gold/results/IDs from entering state.
    if language not in LANGUAGES or not isinstance(question, str) or not question.strip():
        raise ValueError("A nonempty question and en/bn/te language are required")
    return {"model": MODEL, "state": {"question": question, "language": LANGUAGES[language]},
            "questions": copy.deepcopy(QUESTIONS)}


def request_key(body):
    return digest({"adapter_version": ADAPTER_VERSION, "endpoint": ENDPOINT, "request": body})


def validate_response(response):
    if not isinstance(response, dict) or response.get("model") != MODEL:
        raise FeatureUnavailable("Jev returned a different or missing versioned model ID")
    answers = response.get("answers")
    if not isinstance(answers, dict) or set(answers) != set(QUESTIONS):
        raise FeatureUnavailable("Jev response has missing or unexpected features")
    features = {}
    for name, answer in answers.items():
        value = answer.get("noul") if isinstance(answer, dict) else None
        if (not isinstance(answer, dict) or answer.get("type") != "noul" or type(value) not in (int, float)
                or not math.isfinite(value) or not 0 <= value <= 1):
            raise FeatureUnavailable("Jev returned an invalid probability")
        features["jev_" + name] = float(value)
    usage = response.get("usage")
    if not isinstance(usage, dict) or any(type(usage.get(k)) is not int or usage[k] < 0
                                        for k in ("input_tokens", "output_tokens")):
        raise FeatureUnavailable("Jev token usage is missing or invalid")
    return features


class JevClient:
    def __init__(self, cache, *, live=False, opener=None, sleeper=time.sleep, timeout=30, retries=2):
        self.cache = Path(cache)
        self.live = live
        self.opener = opener or urllib.request.urlopen
        self.sleeper = sleeper
        self.timeout = timeout
        self.retries = retries

    def extract(self, question, language):
        body = request_body(question, language)
        key = request_key(body)
        path = self.cache / f"{key}.json"
        if path.exists():
            try:
                saved = read_json(path)
            except (OSError, ValueError):
                raise FeatureUnavailable("Cached feature file is unreadable or invalid JSON") from None
            if not isinstance(saved, dict):
                raise FeatureUnavailable("Cached feature envelope is invalid")
            features = validate_response(saved.get("response"))
            if (saved.get("request_key") != key or saved.get("request") != body
                    or saved.get("response_sha256") != digest(saved.get("response"))
                    or saved.get("source") != "typesafe_live"):
                raise FeatureUnavailable("Cached request/response provenance does not match")
            latency, attempts = saved.get("latency_seconds"), saved.get("attempts")
            if (type(latency) not in (int, float) or not math.isfinite(latency) or latency < 0
                    or type(attempts) is not int or attempts < 1):
                raise FeatureUnavailable("Cached feature timing metadata is invalid")
            return features, {**saved, "cache_hit": True}
        if not self.live:
            raise FeatureUnavailable("Not cached; live requests are disabled")
        api_key = os.environ.get("TYPESAFE_API_KEY")
        if not api_key:
            raise FeatureUnavailable("TYPESAFE_API_KEY is not set; no request was sent")
        self.cache.mkdir(parents=True, exist_ok=True)
        lock = self.cache / (key + ".lock")
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise FeatureUnavailable("Another extraction owns this request lock; inspect stale locks after a crashed process") from None
        os.close(descriptor)
        try:
            if path.exists():
                return self.extract(question, language)
            return self._fetch(body, key, path, api_key)
        finally:
            lock.unlink(missing_ok=True)

    def _fetch(self, body, key, path, api_key):
        import json
        payload = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        request = urllib.request.Request(ENDPOINT, data=payload, method="POST",
                                         headers={"Authorization": "Bearer " + api_key,
                                                  "Content-Type": "application/json",
                                                  "User-Agent": "indic-reasoning-study/jev-extension-0.1"})
        started = time.perf_counter()
        for attempt in range(self.retries + 1):
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    raw = response.read(1_048_577)
                break
            except urllib.error.HTTPError as error:
                if error.code not in (429, 500, 502, 503, 504) or attempt == self.retries:
                    raise FeatureUnavailable(f"Jev HTTP {error.code}; no valid feature was saved") from None
                try:
                    delay = float(error.headers.get("Retry-After", 2 ** attempt))
                except (TypeError, ValueError):
                    delay = 2 ** attempt
                self.sleeper(min(30, max(0, delay)) if math.isfinite(delay) else 2 ** attempt)
            except (urllib.error.URLError, TimeoutError, socket.timeout, OSError):
                if attempt == self.retries:
                    raise FeatureUnavailable("Jev network request failed; no valid feature was saved") from None
                self.sleeper(2 ** attempt)
        if len(raw) > 1_048_576:
            raise FeatureUnavailable("Jev response exceeded the allowed size")
        try:
            parsed = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise FeatureUnavailable("Jev returned invalid JSON") from None
        features = validate_response(parsed)
        saved = {"source": "typesafe_live", "request_key": key, "request": body,
                 "response": parsed, "response_sha256": digest(parsed), "created_at": now(),
                 "latency_seconds": time.perf_counter() - started, "attempts": attempt + 1}
        # A local storage failure must not retry a successfully billed API request.
        write_json(path, saved)
        return features, {**saved, "cache_hit": False}


def route_with_fallback(policy, augmented_estimator, question, language, client):
    """Inference helper: use the trained baseline if a real Jev feature is unavailable."""
    from study.router import features, predict
    baseline = predict(policy, question, language)
    if augmented_estimator is None:
        return {"budget": baseline, "policy": "baseline_fallback", "reason": "No augmented estimator is fitted"}
    try:
        structural, metadata = client.extract(question, language)
    except FeatureUnavailable as error:
        return {"budget": baseline, "policy": "baseline_fallback", "reason": str(error)}
    budget = int(augmented_estimator.predict([{**features(question, language), **structural}])[0])
    if budget not in (0, 2, 4, 8, 16):
        raise ValueError("Augmented estimator returned an unsupported budget")
    return {"budget": budget, "policy": "jev_router", "request_key": metadata["request_key"],
            "cache_hit": metadata["cache_hit"]}


def plan_features(questions, cache):
    requests = []
    for row in questions:
        body = request_body(row["question"], row["language"])
        key = request_key(body)
        requests.append({"problem_id": row["problem_id"], "language": row["language"],
                         "request_key": key, "request": body,
                         "cache_file_exists_unvalidated": (Path(cache) / f"{key}.json").exists()})
    return {"model": MODEL, "adapter_version": ADAPTER_VERSION, "endpoint": ENDPOINT,
            "protocol_hash": digest({"model": MODEL, "questions": QUESTIONS}),
            "status": "Draft structural-feature protocol; no live multilingual validation yet",
            "state_fields": ["question", "language"], "requests": requests}
