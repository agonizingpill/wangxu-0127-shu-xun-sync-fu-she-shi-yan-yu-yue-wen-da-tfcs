"""按任务叙述完整回放一次交班：核验 → 签单 → 重试 → 停站闸门 → 晚到更正 → 下一班空单 → 性能基准。"""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from runtime import dispatch, storage
from runtime.errors import BusinessError
from domain.seed import seed as seed_domain
from domain import shift


def _try_proposal(database, station):
    body = {
        "ref": f"proposal-handover-{station['key']}",
        "team_key": station["ref"],
        "beam_key": station["ref"],
        "hours": 6,
        "teams": station["team_ref"],
        "beams": station["ref"],
    }
    try:
        outcome = dispatch.invoke("proposal", body, "operator", database)
        return {
            "station_ref": station["ref"],
            "station_name": station["name"],
            "accepted": True,
            "proposal_ref": outcome["ref"],
            "revision": outcome["revision"],
            "score": outcome["score"],
        }
    except BusinessError as error:
        return {
            "station_ref": station["ref"],
            "station_name": station["name"],
            "accepted": False,
            "status": error.status,
            "code": error.code,
            "error": str(error),
        }


def replay(database):
    """在已种子化的数据库上走完整交班流程，返回可 JSON 序列化的报告。"""
    # 1) 当班校准结果（签单前的核验视图）。
    before = dispatch.invoke("shift-result", {"shift_id": shift.DEFAULT_SHIFT_ID}, "viewer", database)
    evaluation_summary = {
        "shift_id": before["shift_id"],
        "registration_count": before["registration_count"],
        "stations": [
            {
                "station_ref": s["station_ref"],
                "station_name": s["station_name"],
                "record_count": s["record_count"],
                "shift_score": s["shift_score_text"],
                "max_abs_deviation_grids": s["max_abs_deviation_grids"],
                "out_of_tolerance_count": s["out_of_tolerance_count"],
                "verdict": s["verdict"],
                "disposition": s["disposition"],
            }
            for s in before["stations"]
        ],
        "decision": before["decision"],
    }

    # 2) 首次签发（带幂等键）。
    order = dispatch.invoke(
        "issue-calibration-order",
        {"shift_id": shift.DEFAULT_SHIFT_ID},
        "operator", database, request_key="handover-issue-S1",
    )

    # 3) 同一幂等键重试：dispatch 直接返回缓存的原单。
    retry_same_key = dispatch.invoke(
        "issue-calibration-order",
        {"shift_id": shift.DEFAULT_SHIFT_ID},
        "operator", database, request_key="handover-issue-S1",
    )

    # 4) 不带幂等键的自然重试：领域层按 shift_id 查回原单，不重复停站。
    retry_natural = dispatch.invoke(
        "issue-calibration-order", {"shift_id": shift.DEFAULT_SHIFT_ID}, "operator", database
    )

    # 5) 签单后三站提案闸门：乙站被拦，甲/丙照常。
    stations = [
        {"key": "jia", "ref": "beam-jia", "name": "甲站", "team_ref": "team-jia"},
        {"key": "yi", "ref": "beam-yi", "name": "乙站", "team_ref": "team-yi"},
        {"key": "bing", "ref": "beam-bing", "name": "丙站", "team_ref": "team-bing"},
    ]
    proposal_checks = [_try_proposal(database, station) for station in stations]

    # 6) 丙站越限实验的晚到更正：留给下一班，不回改原单。
    correction = dispatch.invoke("record-energy-correction", {
        "correction_ref": "corr-bing-exp-037-late",
        "shift_id": "S1",
        "station_ref": "beam-bing",
        "experiment_ref": shift.BING_SPIKE_EXPERIMENT,
        "corrected_reading": shift.NOMINAL_READING,
        "reason": "丙站 bing-exp-037 重做：原笔 860（高 20 格）为单次实验异常，复测读数 840",
    }, "operator", database)
    corrections_list = dispatch.invoke(
        "list-energy-corrections", {"shift_id": "S1"}, "operator", database
    )

    # 7) 更正到达后再次重试签发：仍查回 CO-S1，结论与文档冻结。
    order_after_correction = dispatch.invoke(
        "issue-calibration-order", {"shift_id": "S1"}, "operator", database
    )
    order_doc_unchanged = order_after_correction["document_markdown"] == order["document_markdown"]
    hold_rows = dispatch.invoke("inspect-calibration-order", {"shift_id": "S1"}, "operator", database)

    # 8) 下一班执行校准与重做后恢复乙站预约。
    resume = dispatch.invoke("resume-booking", {
        "station_ref": "beam-yi",
        "reason": "乙站能量校准完成，恢复预约规程受理新提案",
    }, "operator", database)
    yi_proposal_after_resume = _try_proposal(database, {
        "key": "yi-resume", "ref": "beam-yi", "name": "乙站", "team_ref": "team-yi",
    })

    # 9) 下一班全部在五格以内 → 空单交班。
    next_order = dispatch.invoke(
        "issue-calibration-order", {"shift_id": "S2"}, "operator", database
    )

    # 10) 性能基准：三站各 64 笔时连查 100 次。
    conn = storage.connect(database)
    try:
        benchmark = shift.benchmark_queries(conn, "S1", iterations=100, threshold_ms=8.0)
    finally:
        conn.close()

    return {
        "scenario": "三座光束站交班校准（甲 835/845×32；乙 830×64；丙 840×63+860×1）",
        "evaluation_before_issue": evaluation_summary,
        "order": order,
        "retry_same_key_returns_original": (
            retry_same_key["order_ref"] == order["order_ref"]
            and retry_same_key["document_markdown"] == order["document_markdown"]
        ),
        "retry_natural": {
            "order_ref": retry_natural["order_ref"],
            "replayed": retry_natural["replayed"],
            "suspended_count": len(retry_natural["booking_suspensions"]),
        },
        "proposal_checks": proposal_checks,
        "late_correction": correction,
        "corrections_list": corrections_list,
        "order_after_correction": {
            "order_ref": order_after_correction["order_ref"],
            "replayed": order_after_correction["replayed"],
            "document_unchanged": order_doc_unchanged,
            "suspended_count": len(hold_rows["booking_suspensions"]),
        },
        "booking_resume": resume,
        "yi_proposal_after_resume": yi_proposal_after_resume,
        "next_shift_empty_order": {
            "order_ref": next_order["order_ref"],
            "kind": next_order["kind"],
            "selected_station_ref": next_order["selected_station_ref"],
            "suspended_count": len(next_order["booking_suspensions"]),
        },
        "benchmark": benchmark,
        "conclusion": {
            "selected_station": "乙站（beam-yi）",
            "selection_basis": "64 笔全部低 10 格的系统性站级偏移，唯一校准名额授予乙站",
            "other_over_limit_station": "丙站（beam-bing）",
            "residual_risk": (
                "bing-exp-037 单笔 +20 格（860）越限，须重做该实验；更正入账前异常记录残留，"
                "可能污染班分汇总与质控引用，重做仍复现则需升级为站级校准"
            ),
            "empty_handover_rule": "下一班三站全部在 ±5 格以内时签发空单，不暂停任何站",
        },
    }


def run(database=None, out_dir="artifacts"):
    """准备数据库、回放流程，并把校准单 Markdown/JSON 写到 out_dir。"""
    temporary = None
    if database is None:
        temporary = TemporaryDirectory(prefix="shift-handover-")
        database = str(Path(temporary.name) / "handover.sqlite3")

    with storage.transaction(database) as conn:
        seed_domain(conn)
        shift.seed_scenario(conn)

    report = replay(database)

    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    order = report["order"]
    markdown_path = output / "校准单.md"
    json_path = output / "calibration-order.json"
    markdown_path.write_text(order["document_markdown"], encoding="utf-8")
    json_path.write_text(
        json.dumps(order, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    report["artifacts"] = {
        "markdown": str(markdown_path.resolve()),
        "json": str(json_path.resolve()),
    }

    if temporary is not None:
        temporary.cleanup()
    return report
