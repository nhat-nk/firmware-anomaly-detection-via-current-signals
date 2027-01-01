"""Các phiên đo cùng một chế độ lệch nhau bao nhiêu."""

import numpy as np


def between_sessions(table):
    """Độ lệch chuẩn của dòng trung bình giữa các phiên cùng chế độ.

    table có cột mode và ma, mỗi hàng là một phiên.
    """
    change = table["ma"] - table.groupby("mode")["ma"].transform("mean")
    freedom = len(table) - table["mode"].nunique()
    return float(np.sqrt((change**2).sum() / freedom)) if freedom > 0 else 0.0
