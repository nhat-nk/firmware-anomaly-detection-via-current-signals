"""Các chỉ số tính theo phiên đo."""

from scipy.stats import beta


def clopper_pearson(hits, total, confidence=0.95):
    """Khoảng chứa tỉ lệ thật khi đếm được hits lần trong total phiên."""
    if total == 0:
        return None, None
    tail = (1 - confidence) / 2
    low = 0.0 if hits == 0 else float(beta.ppf(tail, hits, total - hits + 1))
    high = 1.0 if hits == total else float(beta.ppf(1 - tail, hits + 1, total - hits))
    return low, high


def ratio(part, total):
    return part / total if total else None


def session_metrics(is_strange, alarmed):
    """is_strange: phiên chạy firmware lạ hay không. alarmed: phiên có cảnh báo hay không."""
    pairs = [(bool(strange), bool(alarm)) for strange, alarm in zip(is_strange, alarmed)]
    found = pairs.count((True, True))
    missed = pairs.count((True, False))
    false = pairs.count((False, True))
    quiet = pairs.count((False, False))
    recall_low, recall_high = clopper_pearson(found, found + missed)
    false_low, false_high = clopper_pearson(false, false + quiet)
    return {
        "phien_la": found + missed,
        "phat_hien": found,
        "recall": ratio(found, found + missed),
        "recall_thap": recall_low,
        "recall_cao": recall_high,
        "phien_binh_thuong": false + quiet,
        "bao_nham": false,
        "ti_le_bao_nham": ratio(false, false + quiet),
        "bao_nham_thap": false_low,
        "bao_nham_cao": false_high,
        "precision": ratio(found, found + false),
        "f1": ratio(2 * found, 2 * found + false + missed),
    }
