from sklearn.metrics import precision_recall_fscore_support

DEFAULT_LABELS = ["SUPPORTS", "REFUTES", "NOT ENOUGH INFO"]


def compute_prf(y_true, y_pred, labels=DEFAULT_LABELS):
    labels = labels 
    y_true = list(y_true)
    y_pred = list(y_pred)

    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average=None, zero_division=0
    )

    per_label = {
        lbl: {"precision": p, "recall": r, "f1": f, "support": int(s)}
        for lbl, p, r, f, s in zip(labels, precision, recall, f1, support)
    }

    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average="macro", zero_division=0
    )
    macro = {"precision": macro_p, "recall": macro_r, "f1": macro_f1}
    return per_label, macro


def print_prf_report(y_true, y_pred, labels=None, indent="  "):
    labels = labels or DEFAULT_LABELS
    per_label, macro = compute_prf(y_true, y_pred, labels)

    print(f"{indent}{'Nhan':20s} {'Precision':>10s} {'Recall':>10s} {'F1':>10s} {'Support':>8s}")
    for lbl in labels:
        v = per_label[lbl]
        print(f"{indent}{lbl:20s} {v['precision']*100:9.1f}% {v['recall']*100:9.1f}% {v['f1']*100:9.1f}% {v['support']:8d}")
    print(f"{indent}{'MACRO AVG':20s} {macro['precision']*100:9.1f}% {macro['recall']*100:9.1f}% {macro['f1']*100:9.1f}%")
    return per_label, macro