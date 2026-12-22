def evaluate_field(predictions, ground_truth, field="value"):
    """Field-level evaluation. A prediction of None counts as an abstention (sent to a human),
    not as a wrong answer. Precision/recall/F1 are per class and macro-averaged."""
    if len(predictions) != len(ground_truth):
        raise ValueError("Prediction and label counts must match.")
    if not ground_truth:
        raise ValueError("Evaluation set cannot be empty.")
    pairs = [(p.get(field), g.get(field)) for p, g in zip(predictions, ground_truth)]
    total = len(pairs)
    abstained = sum(p is None for p, _ in pairs)
    correct = sum(p == g for p, g in pairs)
    answered = total - abstained
    labels = sorted({g for _, g in pairs if g is not None}, key=str)
    per_class = {}
    for lab in labels:
        tp = sum(p == lab and g == lab for p, g in pairs)
        fp = sum(p == lab and g != lab for p, g in pairs)
        fn = sum(g == lab and p != lab for p, g in pairs)
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
        per_class[str(lab)] = {"precision": round(pr, 4), "recall": round(rc, 4), "f1": round(f1, 4), "support": tp + fn}
    n = len(per_class) or 1
    macro = lambda k: round(sum(v[k] for v in per_class.values()) / n, 4)
    return {"total": total, "exact_matches": correct,
            "exact_match_accuracy": round(correct / total, 4),
            "accuracy_when_answered": round(correct / answered, 4) if answered else None,
            "abstained": abstained, "abstention_rate": round(abstained / total, 4),
            "precision_macro": macro("precision"), "recall_macro": macro("recall"), "f1_macro": macro("f1"),
            "per_class": per_class,
            "notes": ["Small illustrative metric set; production evaluation needs representative expert-labelled data per task."]}


def evaluate_extraction(predicted: dict, expected: dict):
    """Field-by-field check of an extraction against a labelled tender. `predicted` and `expected`
    map field path -> value. A field the system did not return counts as an abstention (it would go
    to a person), not as a wrong answer."""
    if not expected:
        raise ValueError("Evaluation set cannot be empty.")
    paths = sorted(expected)
    missing = [p for p in paths if predicted.get(p) is None]
    wrong = [p for p in paths if predicted.get(p) is not None and predicted[p] != expected[p]]
    correct = len(paths) - len(missing) - len(wrong)
    answered = len(paths) - len(missing)
    return {"total": len(paths), "exact_matches": correct,
            "exact_match_accuracy": round(correct / len(paths), 4),
            "accuracy_when_answered": round(correct / answered, 4) if answered else None,
            "abstained": len(missing), "abstention_rate": round(len(missing) / len(paths), 4),
            "wrong_fields": wrong, "missing_fields": missing,
            "unexpected_fields": sorted(set(predicted) - set(expected))}
