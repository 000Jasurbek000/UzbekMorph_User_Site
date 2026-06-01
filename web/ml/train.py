from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from web.ml.tensor_fsm import TensorFSM


def main() -> None:
    parser = argparse.ArgumentParser(description="Train Tensor FSM for Uzbek morphological segmentation")
    parser.add_argument("--data", default="data/admin_all_final.csv", help="Dataset path")
    parser.add_argument("--out", default="web/ml/model_admin_v2.json", help="Output model path")
    parser.add_argument(
        "--format",
        default="auto",
        choices=["auto", "csv", "jsonl", "pipe"],
        help="Dataset format",
    )
    parser.add_argument("--alpha", type=float, default=0.1, help="Laplace smoothing alpha")
    args = parser.parse_args()

    model = TensorFSM(alpha=args.alpha)
    payload = model.fit(args.data, fmt=args.format)
    model.save(args.out)

    print(f"✅ Tensor FSM trained: {payload['metadata']['samples']} samples")
    print(f"✅ Alphabet size: {payload['metadata']['alphabet_size']}")
    print(f"✅ Alpha: {payload['metadata']['alpha']}")
    print(f"✅ Saved: {args.out}")


if __name__ == "__main__":
    main()
