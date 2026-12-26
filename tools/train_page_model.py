#!/usr/bin/env python3
"""Fine-tune CyberPatrol's local page model from pinned PhreshPhish Parquet shards.

HTML is analyzed as text and is never executed. Shards are read in bounded Arrow batches;
the full dataset is not downloaded. A candidate is always saved, but the live model is
replaced only when the independent held-out checks pass.
"""
from __future__ import annotations

import argparse
from array import array
import gc
import json
import math
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import pagecheck  # noqa: E402

DATASET = "phreshphish/phreshphish"
DEFAULT_REVISION = "eca603e"


def sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def predict_ids(features, weights, bias):
    return sigmoid(bias + math.fsum(weights[i] for i in features))


def measures(labels, scores, threshold):
    tp = fp = fn = tn = 0
    for y, p in zip(labels, scores):
        if p >= threshold:
            tp += bool(y)
            fp += not bool(y)
        elif y:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, 4), "recall": round(recall, 4),
            "fpr": round(fp / (fp + tn), 6) if fp + tn else 0.0}


def average_precision(labels, scores):
    from sklearn.metrics import average_precision_score
    return float(average_precision_score(labels, scores))


def threshold_candidates(labels, scores):
    """Metrics at each distinct score without repeatedly scanning the examples."""
    npos, nneg = sum(labels), len(labels) - sum(labels)
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    out, tp, fp, at = [], 0, 0, 0
    while at < len(order):
        threshold = scores[order[at]]
        end = at
        while end < len(order) and scores[order[end]] == threshold:
            if labels[order[end]]:
                tp += 1
            else:
                fp += 1
            end += 1
        out.append((threshold, tp / npos if npos else 0.0,
                    tp / (tp + fp) if tp + fp else 0.0,
                    fp / nneg if nneg else 0.0))
        at = end
    return out


def choose_threshold(labels, scores, fallback, *, recall_floor, precision_floor, fpr_ceiling):
    eligible = [x for x in threshold_candidates(labels, scores)
                if x[1] >= recall_floor and x[2] >= precision_floor and x[3] <= fpr_ceiling]
    if not eligible:
        return fallback
    return max(eligible, key=lambda x: (x[1], x[2], x[0]))[0]


def dataset_rows(split, revision, limit, first_shard):
    """Read a fixed number of examples without retaining a whole Parquet row group."""
    import fsspec
    import pyarrow as pa
    import pyarrow.parquet as pq

    seen = 0
    columns = ("url", "label", "date", "html")
    for shard in range(first_shard, first_shard + 8):
        url = "https://huggingface.co/datasets/%s/resolve/%s/data/%s-%03d.parquet" % (
            DATASET, revision, split, shard)
        with fsspec.open(url, "rb", block_size=256 * 1024, cache_type="readahead") as source:
            parquet = pq.ParquetFile(source)
            for batch in parquet.iter_batches(batch_size=16, columns=columns, use_threads=False):
                values = batch.to_pydict()
                for page_url, raw_label, date, html in zip(*(values[name] for name in columns)):
                    seen += 1
                    label = 1 if raw_label == "phish" else 0 if raw_label == "benign" else None
                    if label is not None and page_url and html:
                        digest = pagecheck.digest(page_url, html)
                        yield {"date": date}, label, pagecheck.features(digest)
                    if seen >= limit:
                        return
                del values, batch
        gc.collect()
        pa.default_memory_pool().release_unused()
    raise RuntimeError("Not enough rows in the pinned %s shards." % split)


def fine_tune(args):
    old = pagecheck.model()
    if not old:
        raise RuntimeError("The existing page model is missing.")
    feature_names = sorted(old["weights"])
    feature_index = {name: i for i, name in enumerate(feature_names)}
    old_weights = [float(old["weights"][name]) for name in feature_names]
    weights = list(old_weights)
    bias = float(old["bias"])
    validation_rows = []
    labels_train, train_dates = [], []

    print("Reading bounded training shards", flush=True)
    for row, label, features in dataset_rows("train", args.revision,
                                              args.train_rows + args.validation_rows,
                                              args.first_train_shard):
        if len(labels_train) < args.train_rows:
            step = len(labels_train)
            rate = args.rate / math.sqrt(1.0 + step / max(1.0, args.decay))
            active = sorted(feature_index[f] for f in features if f in feature_index)
            p = predict_ids(active, weights, bias)
            error = p - label
            shrink = 1.0 - rate * args.l2
            for i in active:
                weights[i] = max(-8.0, min(8.0, weights[i] * shrink - rate * error))
            bias = max(-8.0, min(8.0, bias - rate * error))
            labels_train.append(label)
            if row.get("date"):
                train_dates.append(str(row["date"]))
            if len(labels_train) % 2000 == 0:
                print("trained", len(labels_train), "pages", flush=True)
            continue
        active = array("I", sorted(feature_index[f] for f in features if f in feature_index))
        validation_rows.append((label, active))

    if len(labels_train) < 1000 or len(validation_rows) < 500:
        raise RuntimeError("The streamed training sample was too small.")

    candidate_weights = weights

    validation_labels, baseline_validation, candidate_validation = [], [], []
    for label, features in validation_rows:
        validation_labels.append(label)
        baseline_validation.append(predict_ids(features, old_weights, old["bias"]))
        candidate_validation.append(predict_ids(features, candidate_weights, bias))

    validation_old_ap = average_precision(validation_labels, baseline_validation)
    validation_new_ap = average_precision(validation_labels, candidate_validation)
    use_candidate = validation_new_ap >= validation_old_ap + args.min_ap_gain
    chosen_validation = candidate_validation if use_candidate else baseline_validation
    unclear = choose_threshold(validation_labels, chosen_validation, old["unclear"],
                               recall_floor=args.unclear_recall, precision_floor=args.unclear_precision,
                               fpr_ceiling=args.unclear_fpr)
    likely = choose_threshold(validation_labels, chosen_validation, old["likely"],
                              recall_floor=args.likely_recall, precision_floor=args.likely_precision,
                              fpr_ceiling=args.likely_fpr)

    print("Reading bounded held-out test shard", flush=True)
    test_labels, baseline_test, candidate_test = [], [], []
    test_seen = 0
    for row, label, features in dataset_rows("test", args.revision, args.test_rows,
                                              args.first_test_shard):
        test_seen += 1
        test_labels.append(label)
        active = sorted(feature_index[f] for f in features if f in feature_index)
        baseline_test.append(predict_ids(active, old_weights, old["bias"]))
        candidate_test.append(predict_ids(active, candidate_weights, bias))
        if test_seen % 2000 == 0:
            print("evaluated", test_seen, "held-out pages", flush=True)

    if len(test_labels) < 500:
        raise RuntimeError("The streamed test sample was too small.")
    old_ap = average_precision(test_labels, baseline_test)
    new_ap = average_precision(test_labels, candidate_test)
    likely_result = measures(test_labels, candidate_test, likely)
    unclear_result = measures(test_labels, candidate_test, unclear)
    old_likely = measures(test_labels, baseline_test, old["likely"])
    old_unclear = measures(test_labels, baseline_test, old["unclear"])

    accepted = bool(use_candidate and new_ap >= old_ap - args.max_test_ap_drop
                    and likely_result["precision"] >= args.test_likely_precision
                    and unclear_result["precision"] >= args.test_unclear_precision
                    and unclear_result["recall"] >= args.test_unclear_recall)
    now = datetime.now(timezone.utc).date().isoformat()
    model = dict(old)
    model.update(weights={k: round(v, 8) for k, v in zip(feature_names, candidate_weights)}, bias=round(bias, 8))
    model["likely"], model["unclear"] = round(likely, 6), round(unclear, 6)
    model["version"] = now
    model["trained"] = {"pages": len(labels_train), "phishing": sum(labels_train),
                        "dates": [min(train_dates), max(train_dates)] if train_dates else [now, now],
                        "revision": args.revision,
                        "fine_tuned_from": old.get("version"), "new_features": 0}
    model["source"] = "PhreshPhish (https://huggingface.co/datasets/phreshphish/phreshphish), CC BY 4.0; pinned revision " + args.revision
    model["test"] = {"n": len(test_labels), "average_precision": round(new_ap, 6),
                     "likely": {k: likely_result[k] for k in ("tp", "fp", "fn", "tn")},
                     "any": {k: unclear_result[k] for k in ("tp", "fp", "fn", "tn")},
                     "sampled": True, "revision": args.revision}
    model["evaluation"] = {
        "source": DATASET, "revision": args.revision, "test_pages": len(test_labels),
        "training_pages": len(labels_train), "validation_pages": len(validation_labels),
        "validation_average_precision_before": round(validation_old_ap, 6),
        "validation_average_precision_after": round(validation_new_ap, 6),
        "test_average_precision_before": round(old_ap, 6),
        "test_average_precision_after": round(new_ap, 6),
        "before": {"likely": old_likely, "unclear": old_unclear},
        "selected": {"likely_threshold": round(likely, 6), "unclear_threshold": round(unclear, 6),
                     "likely": likely_result, "unclear": unclear_result},
        "quality_gate_passed": accepted,
        "promoted": bool(args.promote and accepted),
    }

    out = Path(args.output)
    if not out.is_absolute():
        out = ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_suffix(out.suffix + ".tmp")
    temp.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temp.replace(out)
    print(json.dumps(model["evaluation"], indent=2), flush=True)
    print("candidate written to", out, flush=True)

    if args.promote and accepted:
        live = ROOT / "app" / "defaults" / "page_model.json"
        backup_dir = ROOT / "data" / "model_backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / ("page_model_%s.json" % old.get("version", "previous"))
        if not backup.exists():
            shutil.copy2(live, backup)
        promoted = live.with_suffix(".json.tmp")
        promoted.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        promoted.replace(live)
        print("promoted; previous model backed up to", backup, flush=True)
    elif args.promote:
        print("quality gate failed; current model was kept", flush=True)
    else:
        print("candidate saved; live model was not changed", flush=True)
    return accepted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default=DEFAULT_REVISION)
    parser.add_argument("--train-rows", type=int, default=8000)
    parser.add_argument("--validation-rows", type=int, default=2000)
    parser.add_argument("--test-rows", type=int, default=3000)
    parser.add_argument("--first-train-shard", type=int, default=1)
    parser.add_argument("--first-test-shard", type=int, default=1)
    parser.add_argument("--rate", type=float, default=0.0015)
    parser.add_argument("--decay", type=float, default=8000)
    parser.add_argument("--l2", type=float, default=0.0001)
    # Public phishing data is large and diverse; useful calibration gains can be
    # smaller than two tenths of an AP point. The independent test gates below
    # still reject candidates that do not retain precision and recall.
    parser.add_argument("--min-ap-gain", type=float, default=0.0005)
    parser.add_argument("--max-test-ap-drop", type=float, default=0.005)
    parser.add_argument("--unclear-recall", type=float, default=0.80)
    parser.add_argument("--unclear-precision", type=float, default=0.90)
    parser.add_argument("--unclear-fpr", type=float, default=0.06)
    parser.add_argument("--likely-recall", type=float, default=0.20)
    parser.add_argument("--likely-precision", type=float, default=0.99)
    parser.add_argument("--likely-fpr", type=float, default=0.01)
    parser.add_argument("--test-likely-precision", type=float, default=0.99)
    parser.add_argument("--test-unclear-precision", type=float, default=0.85)
    parser.add_argument("--test-unclear-recall", type=float, default=0.70)
    parser.add_argument("--output", default="app/defaults/page_model_candidate.json")
    parser.add_argument("--promote", action="store_true")
    args = parser.parse_args()
    fine_tune(args)


if __name__ == "__main__":
    main()
