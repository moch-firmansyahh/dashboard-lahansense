"""Script CLI untuk melatih dan mengevaluasi model ML HYDROSHIELD."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from hydroshield.config import load_settings  # noqa: E402
from hydroshield.ml.pipeline import (  # noqa: E402
    generate_baseline_demo_dataset,
    save_model_bundle,
    train_and_evaluate,
)


def main() -> None:
    """Jalankan training & evaluasi scikit-learn dari CSV atau dataset demo awal."""
    settings = load_settings()
    parser = argparse.ArgumentParser(description="Latih model klasifikasi HYDROSHIELD")
    parser.add_argument(
        "--data",
        type=Path,
        default=Path(settings.dataset_path),
        help="Path ke file CSV dataset sensor berlabel",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(settings.model_path),
        help="Path output model .joblib",
    )
    parser.add_argument(
        "--algorithm",
        choices=["random_forest", "decision_tree", "logistic_regression"],
        default="random_forest",
        help="Algoritma klasifikasi scikit-learn",
    )
    parser.add_argument(
        "--bootstrap-demo",
        action="store_true",
        help="Buat dataset simulasi awal jika belum ada dataset real (khusus pengujian awal)",
    )
    args = parser.parse_args()

    is_demo = False
    if args.bootstrap_demo or not args.data.exists():
        if not args.bootstrap_demo:
            raise FileNotFoundError(
                f"Dataset tidak ditemukan di {args.data}. "
                "Rekam dari dashboard atau jalankan dengan --bootstrap-demo untuk uji awal."
            )
        df = generate_baseline_demo_dataset()
        args.data.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(args.data, index=False)
        is_demo = True
        print(f"Dataset simulasi awal dibuat: {args.data} ({len(df)} baris)")
    else:
        df = pd.read_csv(args.data)

    bundle = train_and_evaluate(
        df,
        algorithm=args.algorithm,
        source_dataset=str(args.data),
        is_simulated_baseline=is_demo,
    )
    saved_path = save_model_bundle(bundle, args.out)
    ev = bundle.evaluation
    print(f"Model tersimpan: {saved_path}")
    print(f"Algoritma: {ev.model_name} | Total data: {ev.dataset_rows}")
    print(
        f"Accuracy: {ev.accuracy:.4f} | Precision: {ev.precision_weighted:.4f} | "
        f"Recall: {ev.recall_weighted:.4f} | F1: {ev.f1_weighted:.4f}"
    )
    print(f"Confusion Matrix ({ev.labels}): {ev.confusion_matrix}")


if __name__ == "__main__":
    main()
