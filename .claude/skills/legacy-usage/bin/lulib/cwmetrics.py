"""CloudWatch メトリクスによる利用量の集計。数値だけを扱い、ログ本文には触れない。"""
import time

from . import aws
from .common import iso, parse_utc


def collect(run, src, session_factory=None, sleep=time.sleep):
    sid, lim, st = src["id"], src["limits"], run.src(src["id"])
    budget, cw, gap, gaps, early = aws.open_source(run, src, "cloudwatch", session_factory, sleep)

    def finish(state):
        st["requests_used"] = budget.used
        run.set_state(sid, state, gap_ids=gaps)
        run.save()
        return state

    if cw is None:
        return finish(early)
    window = (src["window"]["start_utc"], src["window"]["end_utc"])
    period = src["period_seconds"]
    st["pinned"] = {"window_start_utc": window[0], "window_end_utc": window[1],
                    "environment": src["environment"], "period_seconds": period}
    queries, by_id = [], {}
    for i, m in enumerate(src["metrics"]):
        qid = "m%d" % i
        by_id[qid] = {"metric": m, "points": [], "status": set()}
        queries.append({"Id": qid, "ReturnData": True, "MetricStat": {
            "Metric": {"Namespace": m["namespace"], "MetricName": m["metric_name"],
                       "Dimensions": [{"Name": k, "Value": v} for k, v in sorted(m.get("dimensions", {}).items())]},
            "Period": period, "Stat": m["stat"]}})
    kwargs = {"MetricDataQueries": queries, "StartTime": parse_utc(window[0]), "EndTime": parse_utc(window[1]),
              "ScanBy": "TimestampAscending"}
    pages, points, partial, tokens = 0, 0, False, set()
    while True:
        try:
            resp = budget.call(cw.get_metric_data, **kwargs)
        except aws.BudgetExceeded:
            partial = True
            gap("メトリクスの残りページ", "limit_reached", "期間の後半の値が欠けている可能性がある",
                "max_requests を増やすか期間を分割する")
            break
        except aws.AwsError as e:
            gap("メトリクスの取得（API エラー %s）" % e.code, e.reason,
                "利用量の証拠は一部または全部が無い", "cloudwatch:GetMetricData の権限を確認する")
            if pages == 0:
                return finish("failed")
            partial = True
            break
        pages += 1
        for r in resp.get("MetricDataResults", []):
            slot = by_id.get(r.get("Id"))
            if slot is None:
                continue
            slot["status"].add(r.get("StatusCode", "Complete"))
            for ts, val in zip(r.get("Timestamps", []), r.get("Values", [])):
                if points >= lim["max_datapoints"]:
                    partial = True
                    break
                slot["points"].append((iso(ts), val))
                points += 1
        token = resp.get("NextToken")
        if not token or partial:
            break
        if token in tokens:
            partial = True
            gap("同じページトークンが繰り返された", "fetch_failed", "残りのページは未取得", "新規ランで再取得する")
            break
        tokens.add(token)
        kwargs["NextToken"] = token
    run.log_op(sid, "cloudwatch:GetMetricData",
               {"metrics": len(queries), "period_seconds": period, "start": window[0], "end": window[1]}, pages, points)

    ver = {"window_start_utc": window[0], "window_end_utc": window[1], "environment": src["environment"],
           "runtime_version": None}
    empty = 0
    for qid, slot in by_id.items():
        m, pts = slot["metric"], sorted(slot["points"])
        vals = [v for _, v in pts]
        nonzero = [(t, v) for t, v in pts if v]
        additive = m["stat"] in ("Sum", "SampleCount")
        total = sum(vals) if additive and vals else None
        loc = dict(aws.base_locator(src, "cloudwatch_metric"), namespace=m["namespace"],
                   metric_name=m["metric_name"], dimensions=m.get("dimensions", {}),
                   stat=m["stat"], period_seconds=period)
        if not pts:
            obs = "%s: 期間内のデータポイント 0 件" % m["label"]
        elif additive:
            obs = "%s: 期間合計 %s（データポイント %d、うち非ゼロ %d）" % (m["label"], _num(total), len(pts), len(nonzero))
        else:
            obs = "%s: %s の最大 %s（データポイント %d）" % (m["label"], m["stat"], _num(max(vals)), len(pts))
        run.add_evidence(sid, "usage_metric", loc, obs, data={
            "label": m["label"], "datapoints": len(pts), "total": total,
            "max": max(vals) if vals else None, "min": min(vals) if vals else None,
            "nonzero_periods": len(nonzero),
            "first_nonzero_utc": nonzero[0][0] if nonzero else None,
            "last_nonzero_utc": nonzero[-1][0] if nonzero else None,
            "series": [[t, v] for t, v in pts]}, version=ver)
        if not pts:
            empty += 1
            gap("メトリクス %s: データポイント 0 件" % m["label"], "unverified",
                "利用ゼロなのか、名前空間・メトリクス名・ディメンションの誤りなのかを区別できない",
                "コンソールで同じメトリクスが存在するか確認する")
        if slot["status"] - {"Complete"}:
            partial = True
            gap("メトリクス %s: 応答の状態が %s" % (m["label"], ",".join(sorted(slot["status"]))), "fetch_failed",
                "値が欠けている可能性がある", "新規ランで再取得する")
    if points >= lim["max_datapoints"] and partial:
        gap("max_datapoints=%d に到達" % lim["max_datapoints"], "limit_reached",
            "後半の値は未取得", "粒度を粗くするか上限を増やす")
    st["counts"].update({"metrics": len(queries), "datapoints": points, "metrics_without_data": empty})
    if partial:
        return finish("partial")
    return finish("empty" if empty == len(queries) else "complete")


def _num(v):
    return ("%d" % v) if float(v).is_integer() else ("%.3f" % v)
