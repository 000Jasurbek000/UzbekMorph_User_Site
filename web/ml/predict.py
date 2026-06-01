from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from web.ml.tensor_fsm import TensorFSM


def load_model(model_path: str) -> TensorFSM:
    return TensorFSM.load(model_path)


def predict(model: TensorFSM, word: str) -> dict:
    return model.decode_argmax(word)


def evaluate_dataset(model: TensorFSM, data_path: str, fmt: str = "auto") -> dict:
    return model.evaluate(data_path, fmt=fmt)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Tensor FSM prediction or evaluation")
    parser.add_argument("--model", default="web/ml/model_admin_v2.json", help="Path to model JSON")
    parser.add_argument("--word", help="Single word to segment")
    parser.add_argument("--test-data", help="Dataset path for evaluation")
    parser.add_argument(
        "--format",
        default="auto",
        choices=["auto", "csv", "jsonl", "pipe"],
        help="Dataset format for --test-data",
    )
    args = parser.parse_args()

    model = load_model(args.model)

    if args.word:
        print(json.dumps(predict(model, args.word), ensure_ascii=False, indent=2))

    if args.test_data:
        print(json.dumps(evaluate_dataset(model, args.test_data, fmt=args.format), ensure_ascii=False, indent=2))

    if not args.word and not args.test_data:
        raise SystemExit("Kamida --word yoki --test-data berilishi kerak")


if __name__ == "__main__":
    main()
