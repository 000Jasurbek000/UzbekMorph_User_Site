from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List

STATES = ["START", "PREFIX", "STEM", "DERIVATIONAL", "PLURAL", "POSSESSIVE", "CASE", "FINAL"]
CORE_STATES = ["PREFIX", "STEM", "DERIVATIONAL", "PLURAL", "POSSESSIVE", "CASE"]
SPECIAL_SYMBOLS = ["<UNK>", "<EOS>"]

APOSTROPHE_VARIANTS = {
    "ʻ",
    "ʼ",
    "’",
    "‘",
    "`",
    "´",
    "ʹ",
    "ˈ",
}

PL_SUFFIXES = {"lar", "ler"}

PREFIXES = {
    "no",
    "be",
    "ba",
    "bo",
    "bad",
    "bar",
    "ser",
    "xush",
    "g'ayri",
    "ham",
    "nim",
}

POSS_SUFFIXES = {
    "im",
    "ing",
    "imiz",
    "ingiz",
    "i",
    "si",
    "lari",
}

CASE_SUFFIXES = {
    "ni",
    "ning",
    "ga",
    "qa",
    "ka",
    "da",
    "ta",
    "dan",
    "tan",
    "bilan",
    "gacha",
    "kacha",
    "qacha",
    "cha",
    "dek",
    "day",
    "dagi",
    "niki",
}

NUMERAL_SUFFIXES = {
    "inchi",
    "nchi",
    "inchisi",
    "nchisi",
    "ta",
    "tacha",
    "lab",
    "larcha",
    "ov",
    "ovlon",
    "ala",
    "tadan",
}

DERIVATIONAL_SUFFIXES = {
    "lik",
    "liq",
    "chilik",
    "archilik",
    "garchilik",
    "movchilik",
    "chi",
    "bon",
    "bin",
    "boz",
    "uvchi",
    "vchi",
    "gir",
    "go'y",
    "dosh",
    "do'z",
    "kash",
    "kov",
    "navis",
    "paz",
    "soz",
    "furush",
    "xo'r",
    "shunos",
    "noma",
    "iy",
    "viy",
    "imlik",
    "xona",
    "gar",
    "kor",
    "dor",
    "zor",
    "iston",
    "goh",
    "don",
    "gich",
    "qich",
    "ma",
    "im",
    "uv",
    "ot",
    "lan",
    "lash",
    "la",
    "li",
    "bop",
    "simon",
    "namo",
    "mand",
    "nok",
    "parast",
    "siz",
    "chil",
    "vash",
    "vor",
    "zada",
    "roq",
    "cha",
    "parvar",
    "aro",
    "layin",
    "larcha",
    "ovlon",
    "dagi",
    "gina",
    # Tartib son qo'shimchalari: birinchi, ikkinchi, uchinchi...
    "inchi",
    "nchi",
    "nchisi",
    "inchisi",
}

SAFE_DERIVATIONAL_SUFFIXES = {
    "lik",
    "liq",
    "chilik",
    "archilik",
    "garchilik",
    "movchilik",
    "chi",
    "bon",
    "bin",
    "boz",
    "uvchi",
    "vchi",
    "gir",
    "go'y",
    "dosh",
    "do'z",
    "kash",
    "kov",
    "navis",
    "paz",
    "soz",
    "furush",
    "xo'r",
    "shunos",
    "noma",
    "iy",
    "viy",
    "imlik",
    "xona",
    "gar",
    "kor",
    "dor",
    "zor",
    "iston",
    "goh",
    "don",
    "gich",
    "qich",
    "uv",
    "lan",
    "lash",
    "bop",
    "simon",
    "namo",
    "mand",
    "nok",
    "parast",
    "siz",
    "chil",
    "vash",
    "vor",
    "zada",
    "roq",
    "parvar",
    "aro",
    "layin",
    "larcha",
    "ovlon",
    "gina",
    # Tartib son qo'shimchalari
    "inchi",
    "nchi",
    "nchisi",
    "inchisi",
    "dagi",
}

DERIVATIONAL_SUBTYPES = {
    "ABSTRACT",
    "AGENT",
    "N",
    "WITH",
    "WITHOUT",
    "DOC",
    "ACTION",
    "PLACE",
    "PROF",
    "OCCUP",
    "DIM",
    "ENDEAR",
    "MAKER",
    "CARE",
    "REL",
    "LOCADJ",
    "ORDINAL",  # tartib son: birinchi, ikkinchi...
}

CASE_SUBTYPES = {"ACC", "GEN", "DAT", "LOC", "ABL", "TERM", "INS", "EQU", "SIM", "APPROX", "POSREL"}

DERIVATIONAL_CODES = {
    "SF100",
    "SF101",
    "SF102",
    "SF103",
    "SF104",
    "SF107",
    "SF108",
    "SF110",
    "SF111",
    "SF119",
    "SF120",
    "SF121",
    "SF127",
    "SF138",
    "SF141",
    "SF146",
    "SF163",
    "SF171",
    "SF178",
    "SF185",
    "SF_ORD",  # tartib son qo'shimchasi
    "SF200",
}

VERB_CODES = {"SF400", "SF401", "SF402", "SF404", "SF405", "SF406", "SF407", "SF408"}
PREFIX_CODES = {"PX000"}


@dataclass
class MorphSample:
    word: str
    segments: List[str]
    state_sequence: List[str]


@dataclass
class FallbackRecord:
    row_number: int
    word: str
    segments: str
    labels: str
    error: str
    fallback_word: str


def normalize_text(text: str) -> str:
    normalized = text.strip().lower()
    for variant in APOSTROPHE_VARIANTS:
        normalized = normalized.replace(variant, "'")
    return normalized


def split_pipe(value: str) -> List[str]:
    return [part.strip() for part in value.split("|") if part.strip()]


def strip_apostrophes(text: str) -> str:
    return text.replace("'", "")


def align_segments_to_word(word: str, segment_sizes: List[int]) -> List[str]:
    aligned: List[str] = []
    cursor = 0

    for size in segment_sizes:
        chunk: List[str] = []
        seen = 0
        while cursor < len(word) and seen < size:
            ch = word[cursor]
            chunk.append(ch)
            if ch != "'":
                seen += 1
            cursor += 1

        while cursor < len(word) and word[cursor] == "'":
            chunk.append(word[cursor])
            cursor += 1

        aligned.append("".join(chunk))

    if cursor < len(word) and aligned:
        aligned[-1] += word[cursor:]

    return aligned


def _segment_state_from_metadata(tag: str, subtype: str, code: str, segment: str, index: int) -> str:
    if index == 0:
        if normalize_text(segment) in PREFIXES or normalize_text(tag).upper() == "PREFIX":
            return "PREFIX"
        return "STEM"

    tag_u = normalize_text(tag).upper()
    subtype_u = normalize_text(subtype).upper()
    code_u = normalize_text(code).upper()

    if segment in PL_SUFFIXES:
        return "PLURAL"
    if segment in POSS_SUFFIXES:
        return "POSSESSIVE"
    if segment in CASE_SUFFIXES:
        return "CASE"
    if segment in NUMERAL_SUFFIXES or segment in DERIVATIONAL_SUFFIXES:
        return "DERIVATIONAL"

    if tag_u == "PREFIX" or code_u in PREFIX_CODES:
        return "PREFIX"
    if tag_u in {"PLURAL", "INFLECTION"} and subtype_u == "PL":
        return "PLURAL"
    if tag_u == "POSSESSIVE" or subtype_u.startswith("P"):
        return "POSSESSIVE"
    if tag_u == "CASE" or subtype_u in CASE_SUBTYPES:
        return "CASE"
    if tag_u in {"DERIVATIONAL", "ADJECTIVE", "VERB", "DIMINUTIVE", "NUMERAL", "UNKNOWN"}:
        return "DERIVATIONAL"
    if subtype_u in DERIVATIONAL_SUBTYPES:
        return "DERIVATIONAL"

    # code/new_code mapping from admin export
    if code_u in {"SF001", "1.1.1.1"}:
        return "PLURAL"
    if code_u in {"SF012", "SF020", "2.2.2.2"}:
        return "POSSESSIVE"
    if code_u in {"SF031", "SF032", "SF035", "SF037", "SF039", "3.3.3.3"}:
        return "CASE"
    if code_u in DERIVATIONAL_CODES or code_u in VERB_CODES:
        return "DERIVATIONAL"

    return "STEM"


def infer_segment_states(
    segments: List[str],
    tags: List[str] | None = None,
    subtypes: List[str] | None = None,
    codes: List[str] | None = None,
    new_codes: List[str] | None = None,
) -> List[str]:
    tags = tags or []
    subtypes = subtypes or []
    codes = codes or []
    new_codes = new_codes or []

    inferred: List[str] = []
    for index, segment in enumerate(segments):
        inferred.append(
            _segment_state_from_metadata(
                tags[index] if index < len(tags) else "",
                subtypes[index] if index < len(subtypes) else "",
                codes[index] if index < len(codes) else (new_codes[index] if index < len(new_codes) else ""),
                segment,
                index,
            )
        )
    return inferred


def state_for_segment(segment: str, index: int) -> str:
    segment = normalize_text(segment)
    if index == 0:
        if segment in PREFIXES:
            return "PREFIX"
        return "STEM"
    if segment in NUMERAL_SUFFIXES or segment in DERIVATIONAL_SUFFIXES:
        return "DERIVATIONAL"
    if segment in PL_SUFFIXES:
        return "PLURAL"
    if segment in POSS_SUFFIXES:
        return "POSSESSIVE"
    if segment in CASE_SUFFIXES:
        return "CASE"
    return "STEM"


def segments_to_state_sequence(segments: List[str]) -> List[str]:
    states: List[str] = []
    for index, segment in enumerate(segments):
        state = state_for_segment(segment, index)
        states.extend([state] * len(segment))
    return states


def build_sample(word: str, segments: List[str], labels: List[str] | None = None) -> MorphSample:
    normalized_word = normalize_text(word)
    normalized_segments = [normalize_text(segment) for segment in segments if segment.strip()]
    rebuilt = "".join(normalized_segments)

    if normalized_word and rebuilt != normalized_word:
        # Some datasets store lexical segment forms while word stores surface form.
        # Keep boundaries and align segment text to the surface word.
        if len(rebuilt) == len(normalized_word):
            lengths = [len(part) for part in normalized_segments]
            normalized_segments = align_segments_to_word(normalized_word, lengths)
            rebuilt = "".join(normalized_segments)
        elif strip_apostrophes(rebuilt) == strip_apostrophes(normalized_word):
            lengths_wo_apostrophe = [len(strip_apostrophes(part)) for part in normalized_segments]
            normalized_segments = align_segments_to_word(normalized_word, lengths_wo_apostrophe)
            rebuilt = "".join(normalized_segments)
        else:
            raise ValueError(f"word/segment mismatch: '{normalized_word}' != '{rebuilt}'")

    if labels is None:
        state_sequence = segments_to_state_sequence(normalized_segments)
    else:
        normalized_labels = [normalize_text(label).upper() for label in labels if label.strip()]
        if len(normalized_labels) == len(rebuilt):
            state_sequence = normalized_labels
        elif len(normalized_labels) == len(normalized_segments):
            state_sequence = []
            for segment, label in zip(normalized_segments, normalized_labels):
                state_sequence.extend([label] * len(segment))
        else:
            raise ValueError(
                f"label length mismatch for '{rebuilt}': labels={len(normalized_labels)} "
                f"segments={len(normalized_segments)} chars={len(rebuilt)}"
            )

    if len(state_sequence) != len(rebuilt):
        raise ValueError(
            f"state length mismatch for '{rebuilt}': states={len(state_sequence)} chars={len(rebuilt)}"
        )

    for state in state_sequence:
        if state not in CORE_STATES:
            raise ValueError(f"unsupported state: {state}")

    return MorphSample(word=rebuilt, segments=normalized_segments, state_sequence=state_sequence)


def parse_pipe_line(line: str) -> MorphSample:
    segments = [normalize_text(part) for part in split_pipe(line)]
    if not segments:
        raise ValueError("empty pipe line")
    return build_sample("".join(segments), segments)


def parse_jsonl_line(line: str) -> MorphSample:
    obj = json.loads(line)
    word = str(obj["word"])
    segments = [str(item) for item in obj["segments"]]
    labels = [str(item) for item in obj.get("labels", [])] or None
    return build_sample(word, segments, labels)


def _write_fallback_log(path: Path, records: List[FallbackRecord]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["row_number", "word", "segments", "labels", "error", "fallback_word"],
        )
        writer.writeheader()
        for record in records:
            writer.writerow(record.__dict__)


def _parse_csv_rows(
    path: Path,
    report: dict | None = None,
    fallback_log_path: str | Path | None = None,
) -> Iterable[MorphSample]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"word", "segments"}
        if not reader.fieldnames or not required.issubset({name.strip().lower() for name in reader.fieldnames}):
            raise ValueError("CSV must contain at least: word, segments")

        fallback_records: List[FallbackRecord] = []
        total_rows = 0
        parsed_rows = 0

        for row_number, row in enumerate(reader, start=2):
            total_rows += 1
            lowered = {key.strip().lower(): (value or "") for key, value in row.items()}
            word = lowered.get("word", "")
            segments = split_pipe(lowered.get("segments", ""))
            if not segments and word.strip():
                segments = [word]

            labels_text = lowered.get("labels", "")
            labels = split_pipe(labels_text) or None

            if labels is None:
                tags = split_pipe(lowered.get("tags", ""))
                subtypes = split_pipe(lowered.get("subtypes", ""))
                codes = split_pipe(lowered.get("codes", ""))
                new_codes = split_pipe(lowered.get("new_codes", ""))
                inferred_segment_labels = infer_segment_states(segments, tags, subtypes, codes, new_codes)
                labels = inferred_segment_labels if inferred_segment_labels else None

            try:
                sample = build_sample(word, segments, labels)
                parsed_rows += 1
                yield sample
            except ValueError as exc:
                # Noisy admin exports may contain mismatched lexical segments.
                # Fallback: keep the word and treat it as a single STEM segment.
                normalized_word = normalize_text(word)
                if normalized_word:
                    fallback_records.append(
                        FallbackRecord(
                            row_number=row_number,
                            word=word,
                            segments=lowered.get("segments", ""),
                            labels=lowered.get("labels", ""),
                            error=str(exc),
                            fallback_word=normalized_word,
                        )
                    )
                    parsed_rows += 1
                    yield build_sample(normalized_word, [normalized_word], None)

        if report is not None:
            report.update({
                "total_rows": total_rows,
                "parsed_rows": parsed_rows,
                "fallback_rows": len(fallback_records),
                "fallback_examples": [record.__dict__ for record in fallback_records[:10]],
            })

        if fallback_records and fallback_log_path:
            _write_fallback_log(Path(fallback_log_path), fallback_records)


def detect_format(path: Path, fmt: str) -> str:
    if fmt != "auto":
        return fmt
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return "csv"
    if suffix == ".jsonl":
        return "jsonl"
    return "pipe"


def load_dataset(
    path: str | Path,
    fmt: str = "auto",
    report: dict | None = None,
    fallback_log_path: str | Path | None = None,
) -> List[MorphSample]:
    dataset_path = Path(path)
    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset topilmadi: {dataset_path}")

    detected = detect_format(dataset_path, fmt)
    samples: List[MorphSample] = []

    if detected == "csv":
        samples.extend(_parse_csv_rows(dataset_path, report=report, fallback_log_path=fallback_log_path))
        return samples

    with dataset_path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            raw = line.strip()
            if not raw:
                continue
            try:
                if detected == "jsonl":
                    sample = parse_jsonl_line(raw)
                elif detected == "pipe":
                    sample = parse_pipe_line(raw)
                else:
                    raise ValueError(f"unsupported format: {detected}")
            except Exception as exc:
                raise ValueError(f"parse error at line {line_no}: {exc}") from exc
            samples.append(sample)

    return samples


def build_alphabet(samples: List[MorphSample]) -> List[str]:
    chars = sorted({char for sample in samples for char in sample.word})
    return chars + SPECIAL_SYMBOLS
