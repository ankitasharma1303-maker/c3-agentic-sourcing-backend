def evaluate_field(predictions, ground_truth, field="value"):
    if len(predictions)!=len(ground_truth): raise ValueError("Prediction and label counts must match.")
    if not ground_truth: raise ValueError("Evaluation set cannot be empty.")
    correct=sum(p.get(field)==g.get(field) for p,g in zip(predictions,ground_truth))
    accuracy=correct/len(ground_truth)
    return {"total":len(ground_truth),"exact_matches":correct,"exact_match_accuracy":round(accuracy,4),
            "precision":round(accuracy,4),"recall":round(accuracy,4),"f1":round(accuracy,4),
            "notes":["Illustrative single-label exact-match metric; production evaluation must be per field and class."]}
