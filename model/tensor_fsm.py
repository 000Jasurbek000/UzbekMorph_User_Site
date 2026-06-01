from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from utils.preprocess import (
    CASE_SUFFIXES,
    CORE_STATES,
    DERIVATIONAL_SUFFIXES,
    NUMERAL_SUFFIXES,
    PREFIXES,
    SAFE_DERIVATIONAL_SUFFIXES,
    PL_SUFFIXES,
    POSS_SUFFIXES,
    STATES,
    build_alphabet,
    load_dataset,
    state_for_segment,
)


UZBEK_VOWELS = set("aeiouoʻo‘öüáéíóú'`")
ORDINAL_BASE_STEMS = {
    "bir",
    "ikki",
    "uch",
    "to'rt",
    "besh",
    "olti",
    "yetti",
    "sakkiz",
    "to'qqiz",
    "o'n",
    "yigirma",
    "o'ttiz",
    "qirq",
    "elli",
    "oltmish",
    "yetmish",
    "sakson",
    "to'qson",
    "yuz",
    "ming",
}
NUMERAL_BASE_STEMS = ORDINAL_BASE_STEMS | {
    "bir",
    "ikki",
    "uch",
    "to'rt",
    "besh",
    "olti",
    "yetti",
    "sakkiz",
    "to'qqiz",
    "o'n",
    "yigirma",
    "o'ttiz",
    "qirq",
    "elli",
    "oltmish",
    "yetmish",
    "sakson",
    "to'qson",
    "yuz",
    "ming",
}


@dataclass
class EvaluationResult:
    total_words: int
    exact_match_words: int
    word_accuracy: float
    state_accuracy: float
    boundary_precision: float
    boundary_recall: float
    boundary_f1: float
    average_confidence: float


class TensorFSM:
    def __init__(self, alpha: float = 0.1) -> None:
        self.alpha = alpha
        self.states = list(STATES)
        self.core_states = list(CORE_STATES)
        self.state_to_idx = {state: idx for idx, state in enumerate(self.states)}
        self.alphabet: List[str] = []
        self.symbol_to_idx: Dict[str, int] = {}
        self.tensor: List[List[List[float]]] = []
        self.pi0: List[float] = [1.0 if state == "START" else 0.0 for state in self.states]
        self.final_states = ["FINAL"]
        self.metadata: Dict[str, object] = {}

    def _init_tensor(self, alphabet: List[str]) -> None:
        self.alphabet = alphabet
        self.symbol_to_idx = {symbol: idx for idx, symbol in enumerate(alphabet)}
        state_count = len(self.states)
        symbol_count = len(alphabet)
        self.tensor = [
            [[0.0 for _ in range(state_count)] for _ in range(symbol_count)]
            for _ in range(state_count)
        ]

    def _symbol_index(self, symbol: str) -> int:
        return self.symbol_to_idx.get(symbol, self.symbol_to_idx["<UNK>"])

    def fit(
        self,
        dataset_path: str,
        fmt: str = "auto",
        report: dict | None = None,
        fallback_log_path: str | Path | None = None,
    ) -> dict:
        samples = load_dataset(dataset_path, fmt=fmt, report=report, fallback_log_path=fallback_log_path)
        if not samples:
            raise ValueError("Dataset bo‘sh")

        alphabet = build_alphabet(samples)
        self._init_tensor(alphabet)

        state_count = len(self.states)
        symbol_count = len(self.alphabet)
        counts = [
            [[0 for _ in range(state_count)] for _ in range(symbol_count)]
            for _ in range(state_count)
        ]

        for sample in samples:
            prev_state = "START"
            for char, next_state in zip(sample.word, sample.state_sequence):
                counts[self.state_to_idx[prev_state]][self._symbol_index(char)][self.state_to_idx[next_state]] += 1
                prev_state = next_state
            counts[self.state_to_idx[prev_state]][self._symbol_index("<EOS>")][self.state_to_idx["FINAL"]] += 1

        for q_idx in range(state_count):
            for a_idx in range(symbol_count):
                total = sum(counts[q_idx][a_idx]) + self.alpha * state_count
                self.tensor[q_idx][a_idx] = [
                    (counts[q_idx][a_idx][q_next] + self.alpha) / total
                    for q_next in range(state_count)
                ]

        self.metadata = {
            "alpha": self.alpha,
            "samples": len(samples),
            "alphabet_size": len(self.alphabet),
            "formula": "T[q,a,q_next] = P(q_next | q, a)",
            "decoder": "viterbi",
        }
        if report:
            self.metadata["data_report"] = report
        return self.to_dict()

    def step_distribution(self, previous_pi: List[float], symbol: str) -> List[float]:
        symbol_idx = self._symbol_index(symbol)
        next_pi = [0.0 for _ in self.states]
        for q_prev in range(len(self.states)):
            if previous_pi[q_prev] == 0.0:
                continue
            transition_vector = self.tensor[q_prev][symbol_idx]
            for q_next in range(len(self.states)):
                next_pi[q_next] += previous_pi[q_prev] * transition_vector[q_next]

        total = sum(next_pi)
        if total > 0.0:
            next_pi = [value / total for value in next_pi]
        return next_pi

    def decode_argmax(self, word: str) -> dict:
        normalized = word.strip().lower()
        if not normalized:
            return {
                "word": "",
                "segments": [],
                "states": [],
                "confidence": 0.0,
                "coverage": 0.0,
                "final_confidence": 0.0,
                "distributions": [],
            }

        core_indices = [self.state_to_idx[state] for state in self.core_states]
        start_idx = self.state_to_idx["START"]
        final_idx = self.state_to_idx["FINAL"]
        neg_inf = float("-inf")

        dp: List[List[float]] = [[neg_inf for _ in self.states] for _ in normalized]
        backpointer: List[List[int]] = [[-1 for _ in self.states] for _ in normalized]
        pi = list(self.pi0)
        distributions: List[Dict[str, float]] = []
        max_probs: List[float] = []

        for step, char in enumerate(normalized):
            pi = self.step_distribution(pi, char)
            visible = {state: pi[self.state_to_idx[state]] for state in self.core_states}
            max_probs.append(max(visible.values()) if visible else 0.0)
            distributions.append(visible)

            symbol_idx = self._symbol_index(char)
            previous_candidates = [start_idx] if step == 0 else core_indices
            for q_next in core_indices:
                best_score = neg_inf
                best_prev = -1
                for q_prev in previous_candidates:
                    prev_score = 0.0 if step == 0 and q_prev == start_idx else dp[step - 1][q_prev]
                    if prev_score == neg_inf:
                        continue
                    transition_prob = self.tensor[q_prev][symbol_idx][q_next]
                    if transition_prob <= 0.0:
                        continue
                    score = prev_score + math.log(transition_prob)
                    if score > best_score:
                        best_score = score
                        best_prev = q_prev
                dp[step][q_next] = best_score
                backpointer[step][q_next] = best_prev

        eos_idx = self._symbol_index("<EOS>")
        best_last_idx = core_indices[0]
        best_last_score = neg_inf
        for q_idx in core_indices:
            score = dp[-1][q_idx]
            final_prob = self.tensor[q_idx][eos_idx][final_idx]
            if score == neg_inf or final_prob <= 0.0:
                continue
            score += math.log(final_prob)
            if score > best_last_score:
                best_last_score = score
                best_last_idx = q_idx

        predicted_indices = [best_last_idx]
        for step in range(len(normalized) - 1, 0, -1):
            predicted_indices.append(backpointer[step][predicted_indices[-1]])
        predicted_indices.reverse()
        predicted_states = [self.states[idx] if idx >= 0 else "STEM" for idx in predicted_indices]

        predicted_states = stabilize_state_sequence(predicted_states)
        segments = states_to_segments(normalized, predicted_states)
        segments = refine_suffix_segments(segments)
        predicted_states = segments_to_states(segments)
        confidence = sum(max_probs) / max(len(max_probs), 1)
        known_chars = sum(1 for char in normalized if char in self.symbol_to_idx and char not in {"<UNK>", "<EOS>"})
        coverage = known_chars / len(normalized)
        final_confidence = confidence * coverage

        return {
            "word": normalized,
            "segments": segments,
            "states": predicted_states,
            "confidence": confidence,
            "coverage": coverage,
            "final_confidence": final_confidence,
            "distributions": distributions,
        }

    def evaluate(self, dataset_path: str, fmt: str = "auto") -> dict:
        samples = load_dataset(dataset_path, fmt=fmt)
        total_words = len(samples)
        if total_words == 0:
            raise ValueError("Dataset bo‘sh")

        exact_match_words = 0
        correct_states = 0
        total_states = 0
        total_tp = 0
        total_fp = 0
        total_fn = 0
        confidence_sum = 0.0

        for sample in samples:
            pred = self.decode_argmax(sample.word)
            pred_states = pred["states"]
            pred_segments = pred["segments"]
            confidence_sum += pred["final_confidence"]

            if pred_segments == sample.segments:
                exact_match_words += 1

            for gold_state, pred_state in zip(sample.state_sequence, pred_states):
                total_states += 1
                if gold_state == pred_state:
                    correct_states += 1

            gold_boundaries = segment_boundaries(sample.segments)
            pred_boundaries = segment_boundaries(pred_segments)
            total_tp += len(gold_boundaries & pred_boundaries)
            total_fp += len(pred_boundaries - gold_boundaries)
            total_fn += len(gold_boundaries - pred_boundaries)

        precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) else 0.0
        recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

        result = EvaluationResult(
            total_words=total_words,
            exact_match_words=exact_match_words,
            word_accuracy=exact_match_words / total_words,
            state_accuracy=correct_states / max(total_states, 1),
            boundary_precision=precision,
            boundary_recall=recall,
            boundary_f1=f1,
            average_confidence=confidence_sum / total_words,
        )
        return result.__dict__

    def to_dict(self) -> dict:
        return {
            "states": self.states,
            "core_states": self.core_states,
            "alphabet": self.alphabet,
            "tensor": self.tensor,
            "pi0": self.pi0,
            "final_states": self.final_states,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "TensorFSM":
        alpha = float(payload.get("metadata", {}).get("alpha", 0.1))
        model = cls(alpha=alpha)
        model.states = payload["states"]
        model.core_states = payload.get("core_states", CORE_STATES)
        model.state_to_idx = {state: idx for idx, state in enumerate(model.states)}
        model.alphabet = payload["alphabet"]
        model.symbol_to_idx = {symbol: idx for idx, symbol in enumerate(model.alphabet)}
        model.tensor = payload["tensor"]
        model.pi0 = payload.get("pi0", model.pi0)
        model.final_states = payload.get("final_states", ["FINAL"])
        model.metadata = payload.get("metadata", {})
        return model

    def save(self, path: str) -> None:
        output = Path(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8") as handle:
            json.dump(self.to_dict(), handle, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: str) -> "TensorFSM":
        with Path(path).open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return cls.from_dict(payload)


def states_to_segments(word: str, states: List[str]) -> List[str]:
    if not word:
        return []
    if len(word) != len(states):
        raise ValueError("word/state length mismatch")

    segments = [word[0]]
    for idx in range(1, len(word)):
        if states[idx] == states[idx - 1]:
            segments[-1] += word[idx]
        else:
            segments.append(word[idx])
    return segments


def stabilize_state_sequence(states: List[str]) -> List[str]:
    if not states:
        return []

    order = {"PREFIX": 0, "STEM": 1, "DERIVATIONAL": 2, "PLURAL": 3, "POSSESSIVE": 4, "CASE": 5}
    stabilized: List[str] = []
    current_level = 0

    for state in states:
        level = order.get(state, current_level)
        if level < current_level:
            level = current_level
        current_level = level
        stabilized.append(CORE_STATES[current_level])

    return stabilized


def refine_suffix_segments(segments: List[str]) -> List[str]:
    if not segments:
        return []

    word = "".join(segments)

    known_suffixes = [
        (suffix, "CASE") for suffix in sorted(CASE_SUFFIXES, key=len, reverse=True)
    ] + [
        (suffix, "POSSESSIVE") for suffix in sorted(POSS_SUFFIXES, key=len, reverse=True)
    ] + [
        (suffix, "PLURAL") for suffix in sorted(PL_SUFFIXES, key=len, reverse=True)
    ] + [
        (suffix, "DERIVATIONAL")
        for suffix in sorted(
            [suffix for suffix in SAFE_DERIVATIONAL_SUFFIXES if suffix not in NUMERAL_SUFFIXES],
            key=len,
            reverse=True,
        )
    ]

    remaining = word
    suffix_parts: List[str] = []
    used_types: List[str] = []
    repeatable_types = {"DERIVATIONAL"}

    while remaining:
        if split_prefixed_lexical_stem(remaining):
            break
        if split_ordinal_suffix(remaining) or split_numeral_suffix(remaining):
            break
        matched = False
        for suffix, suffix_type in known_suffixes:
            if suffix_type in used_types and suffix_type not in repeatable_types:
                continue
            if remaining.endswith(suffix) and len(remaining) > len(suffix):
                remaining = remaining[: -len(suffix)]
                suffix_parts.insert(0, suffix)
                if suffix_type not in repeatable_types:
                    used_types.append(suffix_type)
                matched = True
                break
        if not matched:
            break

    core_parts = split_core_word(remaining)

    if not suffix_parts and core_parts == [word]:
        return segments

    if len(suffix_parts) >= 2 and suffix_parts[0] == "lari" and suffix_parts[1] in CASE_SUFFIXES:
        suffix_parts = ["lar", "i"] + suffix_parts[1:]

    result: List[str] = list(core_parts)
    result.extend(suffix_parts)
    return result if result else segments


def split_known_prefix(word: str) -> List[str] | None:
    for prefix in sorted(PREFIXES, key=len, reverse=True):
        if not word.startswith(prefix):
            continue
        rest = word[len(prefix):]
        if len(rest) < 3:
            continue
        if not any(ch in UZBEK_VOWELS for ch in rest):
            continue
        return [prefix, rest]
    return None


def split_prefixed_lexical_stem(word: str) -> List[str] | None:
    prefix_parts = split_known_prefix(word)
    if not prefix_parts:
        return None
    prefix, rest = prefix_parts
    if split_ordinal_suffix(rest) or split_numeral_suffix(rest):
        return None
    if len(rest) >= 5 and (rest.endswith("iy") or rest.endswith("viy")):
        return [prefix, rest]
    return None


def split_ordinal_suffix(word: str) -> List[str] | None:
    ordinal_patterns = [
        ("inchisi", False),
        ("nchisi", True),
        ("inchi", False),
        ("nchi", True),
    ]
    candidates: List[tuple[str, str, bool]] = []
    for suffix, requires_vowel_before in ordinal_patterns:
        if not word.endswith(suffix) or len(word) <= len(suffix):
            continue
        stem = word[: -len(suffix)]
        if not stem:
            continue
        candidates.append((stem, suffix, requires_vowel_before))

    for stem, suffix, _requires_vowel_before in candidates:
        if stem in ORDINAL_BASE_STEMS:
            return [stem, suffix]

    for stem, suffix, requires_vowel_before in candidates:
        stem_last = stem[-1]
        if requires_vowel_before and stem_last not in UZBEK_VOWELS:
            continue
        if not requires_vowel_before and stem_last in UZBEK_VOWELS:
            continue
        return [stem, suffix]
    return None


def split_numeral_suffix(word: str) -> List[str] | None:
    patterns = ["tadan", "tacha", "larcha", "ovlon", "lab", "ov", "ala", "ta"]
    for suffix in patterns:
        if not word.endswith(suffix) or len(word) <= len(suffix):
            continue
        stem = word[: -len(suffix)]
        if stem in NUMERAL_BASE_STEMS:
            return [stem, suffix]
    return None


def split_core_word(word: str) -> List[str]:
    prefixed_lexical = split_prefixed_lexical_stem(word)
    if prefixed_lexical:
        return prefixed_lexical

    prefix_parts = split_known_prefix(word)
    if prefix_parts:
        prefix, rest = prefix_parts
        special = split_ordinal_suffix(rest) or split_numeral_suffix(rest)
        return [prefix, *special] if special else [prefix, rest]

    special = split_ordinal_suffix(word) or split_numeral_suffix(word)
    if special:
        return special
    return [word]


def segments_to_states(segments: List[str]) -> List[str]:
    states: List[str] = []
    for index, segment in enumerate(segments):
        state = state_for_segment(segment, index)
        if state == "STEM" and index > 0:
            state = states[-1] if states else "STEM"
        states.extend([state] * len(segment))
    return states


def segment_boundaries(segments: List[str]) -> set[int]:
    boundaries: set[int] = set()
    cursor = 0
    for segment in segments[:-1]:
        cursor += len(segment)
        boundaries.add(cursor)
    return boundaries
