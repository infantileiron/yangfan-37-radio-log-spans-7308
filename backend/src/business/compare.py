"""两张计算单按节目配对的准确度对比。

实测记录是只增不改的事件日志：initial / correction 携带数值，withdrawal 撤回。
折叠日志得到每个节目的当前有效实测；首份实测时间取该节目首条带数值的事件，
即使之后被撤回也保留，用于判断估算是否早于实测。
"""


def index_estimates(rows):
    """计算单结果行 -> {节目编号: 拟合分钟}。"""
    return {row["sample_id"]: row["estimated"] for row in rows}


def current_actuals(events):
    """把按 (created_at, id) 升序排列的事件日志折叠成当前有效实测。

    返回 {节目编号: {"value", "first_at", "updated_at"}}；已撤回的节目不在结果中。
    """
    first_at = {}
    latest = {}
    for event in events:
        if event.value is not None and event.sample_id not in first_at:
            first_at[event.sample_id] = event.created_at
        latest[event.sample_id] = event
    actuals = {}
    for sample_id, event in latest.items():
        if event.value is None:
            continue
        actuals[sample_id] = {
            "value": event.value,
            "first_at": first_at[sample_id],
            "updated_at": event.created_at,
        }
    return actuals


def evaluate(est_a, est_b, actuals, finished_a, finished_b):
    """按节目配对两张计算单，返回入选误差与各另计清单。

    两份估算都早于首份实测的节目才计入平均绝对误差；缺一份估算的节目单列；
    两份估算都有但没有有效实测的另计；实测先于任一估算到达的剔除出误差。
    finished_a / finished_b 为两张计算单出具估算的完成时间。
    """
    scored, awaiting, late, single = [], [], [], []
    sum_a = sum_b = 0.0
    for sample_id in sorted(est_a.keys() & est_b.keys()):
        actual = actuals.get(sample_id)
        if actual is None:
            awaiting.append(sample_id)
            continue
        if finished_a < actual["first_at"] and finished_b < actual["first_at"]:
            error_a = abs(est_a[sample_id] - actual["value"])
            error_b = abs(est_b[sample_id] - actual["value"])
            sum_a += error_a
            sum_b += error_b
            scored.append({
                "sample_id": sample_id, "actual": actual["value"],
                "estimate_a": est_a[sample_id], "estimate_b": est_b[sample_id],
                "error_a": round(error_a, 4), "error_b": round(error_b, 4),
            })
        else:
            late.append({"sample_id": sample_id, "first_actual_at": actual["first_at"]})
    for sample_id in sorted(est_a.keys() ^ est_b.keys()):
        side = "a" if sample_id in est_a else "b"
        estimates = est_a if side == "a" else est_b
        single.append({"sample_id": sample_id, "side": side, "estimate": estimates[sample_id]})
    mae_a = mae_b = leader = None
    if scored:
        mae_a = round(sum_a / len(scored), 4)
        mae_b = round(sum_b / len(scored), 4)
        leader = "a" if mae_a < mae_b else "b" if mae_b < mae_a else "tie"
    return {
        "scored": scored, "mae": {"a": mae_a, "b": mae_b}, "leader": leader,
        "single_estimate": single, "awaiting_actual": awaiting, "late_actual": late,
        "counts": {
            "scored": len(scored), "single_estimate": len(single),
            "awaiting_actual": len(awaiting), "late_actual": len(late),
        },
    }
