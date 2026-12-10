"""交班校准单场景的业务契约测试。"""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from domain import shift
from domain import proposals as proposals_module
from domain.seed import seed as seed_domain
from domain import handover
from runtime import dispatch, storage
from runtime.errors import BusinessError
from tests.support import BusinessCase


def proposal_body(station_ref, ref=None):
    key = station_ref.removeprefix("beam-")
    return {
        "ref": ref or f"proposal-test-{key}",
        "team_key": station_ref,
        "beam_key": station_ref,
        "hours": 6,
        "teams": f"team-{key}",
        "beams": station_ref,
    }


class ShiftCalibrationTests(BusinessCase):
    kind = "beams"

    def setUp(self):
        super().setUp()
        shift.seed_scenario(self.conn)

    def test_three_stations_each_have_64_exact_registrations(self):
        rows = self.conn.execute(
            """
            SELECT station_ref, reading, COUNT(*) AS n
            FROM energy_registrations WHERE shift_id='S1'
            GROUP BY station_ref, reading ORDER BY station_ref, reading
            """
        ).fetchall()
        distribution = {(r["station_ref"], r["reading"]): r["n"] for r in rows}
        self.assertEqual(distribution[("beam-jia", 835)], 32)
        self.assertEqual(distribution[("beam-jia", 845)], 32)
        self.assertEqual(distribution[("beam-yi", 830)], 64)
        self.assertEqual(distribution[("beam-bing", 840)], 63)
        self.assertEqual(distribution[("beam-bing", 860)], 1)
        counts = {
            row["station_ref"]: row["c"]
            for row in self.conn.execute(
                "SELECT station_ref, COUNT(*) AS c FROM energy_registrations "
                "WHERE shift_id='S1' GROUP BY station_ref"
            ).fetchall()
        }
        self.assertEqual(counts, {"beam-jia": 64, "beam-yi": 64, "beam-bing": 64})
        spike = self.conn.execute(
            "SELECT * FROM energy_registrations WHERE experiment_ref=?",
            (shift.BING_SPIKE_EXPERIMENT,),
        ).fetchone()
        self.assertEqual((spike["seq"], spike["reading"]), (37, 860))

    def test_jia_shift_score_is_84_and_boundary_is_qualified(self):
        result = shift.shift_result(self.conn, "S1")
        self.assertEqual(result["registration_count"], 192)
        jia = next(s for s in result["stations"] if s["station_ref"] == "beam-jia")
        self.assertEqual(jia["record_count"], 64)
        self.assertEqual(jia["mean_reading"], 840.0)
        self.assertEqual(jia["shift_score"], 84.0)
        self.assertEqual(jia["shift_score_text"], "84")
        self.assertEqual(jia["min_deviation_grids"], -5)
        self.assertEqual(jia["max_deviation_grids"], 5)
        self.assertEqual(jia["max_abs_deviation_grids"], 5)
        self.assertEqual(jia["out_of_tolerance_count"], 0)
        self.assertEqual(jia["verdict"], "qualified")
        self.assertEqual(jia["disposition"], "none")
        # 83.5 分只是 835 这笔单次读数的登记分，不是甲站班分。
        self.assertEqual(835 / shift.READINGS_PER_SCORE, 83.5)

    def test_yi_is_systematic_ten_grids_low_and_selected(self):
        result = shift.shift_result(self.conn, "S1")
        yi = next(s for s in result["stations"] if s["station_ref"] == "beam-yi")
        self.assertEqual(yi["distribution_text"], "830×64")
        self.assertEqual(yi["shift_score_text"], "83")
        self.assertEqual(yi["systematic_offset_grids"], -10.0)
        self.assertEqual(yi["max_abs_deviation_grids"], 10)
        self.assertEqual(yi["out_of_tolerance_count"], 64)
        self.assertEqual(yi["fault_kind"], "systematic_bias")
        self.assertEqual(yi["disposition"], "calibrate_station")
        decision = result["decision"]
        self.assertEqual(decision["kind"], "calibration")
        self.assertEqual(decision["selected"]["station_ref"], "beam-yi")
        self.assertIn("乙站", decision["selection_reason"])

    def test_bing_single_spike_needs_experiment_redo_and_is_listed_risk(self):
        result = shift.shift_result(self.conn, "S1")
        bing = next(s for s in result["stations"] if s["station_ref"] == "beam-bing")
        self.assertEqual(bing["shift_score"], 84.03125)
        self.assertEqual(bing["shift_score_text"], "84.03125")
        experiments = bing["out_of_tolerance_experiments"]
        self.assertEqual(len(experiments), 1)
        spike = experiments[0]
        self.assertEqual(spike["experiment_ref"], "bing-exp-037")
        self.assertEqual((spike["seq"], spike["reading"], spike["deviation_grids"]), (37, 860, 20))
        self.assertEqual(bing["disposition"], "redo_experiment")
        risks = result["decision"]["risks"]
        risk = next(r for r in risks if r["station_ref"] == "beam-bing")
        self.assertEqual(risk["kind"], "isolated_experiment")
        self.assertIn("重做", risk["required_action"])
        self.assertIn("污染", risk["risk"])

    def test_issue_order_selects_yi_and_suspends_only_yi(self):
        order = shift.issue_order(self.conn, {"shift_id": "S1"}, "operator")
        self.assertEqual(order["order_ref"], "CO-S1")
        self.assertEqual(order["kind"], "calibration")
        self.assertFalse(order["replayed"])
        self.assertEqual(order["selected_station_ref"], "beam-yi")
        self.assertEqual(order["selected_station_name"], "乙站")
        markdown = order["document_markdown"]
        for needle in (
            "光束站交班校准单", "甲站班分应是 84 分",
            "选中校准站：乙站", "beam-yi",
            "丙站", "bing-exp-037", "+20 格", "重做",
            "暂停受理新提案", "晚到更正", "空单",
        ):
            self.assertIn(needle, markdown, f"校准单缺少：{needle}")
        holds = self.conn.execute("SELECT * FROM station_booking_holds").fetchall()
        self.assertEqual(len(holds), 1)
        self.assertEqual(holds[0]["station_ref"], "beam-yi")
        self.assertEqual(holds[0]["status"], "suspended")
        self.assertEqual(holds[0]["order_ref"], "CO-S1")

    def test_reissue_is_idempotent_and_does_not_duplicate_stop(self):
        first = shift.issue_order(self.conn, {"shift_id": "S1"}, "operator")
        second = shift.issue_order(self.conn, {"shift_id": "S1"}, "operator")
        self.assertTrue(second["replayed"])
        self.assertEqual(second["order_ref"], first["order_ref"])
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) AS c FROM calibration_orders WHERE shift_id='S1'"
            ).fetchone()["c"],
            1,
        )
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) AS c FROM station_booking_holds WHERE station_ref='beam-yi'"
            ).fetchone()["c"],
            1,
        )
        self.assertEqual(second["retry_count"], 1)

    def test_proposal_gate_blocks_yi_but_allows_jia_and_bing(self):
        # 签发前乙站可正常接提案。
        before = proposals_module.apply(
            self.conn, proposal_body("beam-yi", "proposal-before-issue"), "operator"
        )
        self.assertEqual(before["revision"], 1)

        shift.issue_order(self.conn, {"shift_id": "S1"}, "operator")

        jia = proposals_module.apply(self.conn, proposal_body("beam-jia"), "operator")
        bing = proposals_module.apply(self.conn, proposal_body("beam-bing"), "operator")
        self.assertEqual(jia["revision"], 1)
        self.assertEqual(bing["revision"], 1)

        with self.assertRaises(BusinessError) as failure:
            proposals_module.apply(self.conn, proposal_body("beam-yi"), "operator")
        self.assertEqual(failure.exception.code, "booking_suspended")
        self.assertEqual(failure.exception.status, 409)
        self.assertIsNone(proposals_module.current(self.conn, "proposal-test-beam-yi"))

    def test_late_correction_is_deferred_and_original_order_frozen(self):
        order = shift.issue_order(self.conn, {"shift_id": "S1"}, "operator")
        correction = shift.record_correction(self.conn, {
            "correction_ref": "corr-bing-late-1",
            "shift_id": "S1",
            "station_ref": "beam-bing",
            "experiment_ref": "bing-exp-037",
            "corrected_reading": 840,
            "reason": "晚到的重做更正",
        }, "operator")
        self.assertEqual(correction["status"], "deferred")
        self.assertEqual(correction["deferred_to_shift"], "S2")
        self.assertEqual(correction["order_ref"], "CO-S1")
        self.assertEqual(correction["original_reading"], 860)
        # 原始登记不被晚到更正回改。
        self.assertEqual(
            self.conn.execute(
                "SELECT reading FROM energy_registrations WHERE experiment_ref='bing-exp-037'"
            ).fetchone()["reading"],
            860,
        )
        again = shift.issue_order(self.conn, {"shift_id": "S1"}, "operator")
        self.assertTrue(again["replayed"])
        self.assertEqual(again["document_markdown"], order["document_markdown"])
        self.assertEqual(len(again["late_corrections"]), 1)
        listed = shift.list_corrections(self.conn, {"shift_id": "S1"}, "operator")
        self.assertEqual(listed["count"], 1)

    def test_next_shift_all_within_band_issues_empty_order(self):
        order = shift.issue_order(self.conn, {"shift_id": "S2"}, "operator")
        self.assertEqual(order["order_ref"], "CO-S2")
        self.assertEqual(order["kind"], "empty")
        self.assertIsNone(order["selected_station_ref"])
        self.assertEqual(order["booking_suspensions"], [])
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) AS c FROM station_booking_holds").fetchone()["c"], 0
        )
        self.assertIn("空单", order["document_markdown"])
        inspected = shift.inspect_order(self.conn, {"shift_id": "S2"}, "viewer")
        self.assertEqual(inspected["kind"], "empty")

    def test_resume_booking_reopens_proposals(self):
        shift.issue_order(self.conn, {"shift_id": "S1"}, "operator")
        with self.assertRaises(BusinessError):
            proposals_module.apply(self.conn, proposal_body("beam-yi"), "operator")
        resumed = shift.resume_booking(self.conn, {
            "station_ref": "beam-yi", "reason": "校准完成",
        }, "operator")
        self.assertTrue(resumed["changed"])
        proposal = proposals_module.apply(self.conn, proposal_body("beam-yi"), "operator")
        self.assertEqual(proposal["revision"], 1)

    def test_unknown_shift_is_not_found(self):
        with self.assertRaises(BusinessError) as failure:
            shift.evaluate_shift(self.conn, "NO-SUCH-SHIFT")
        self.assertEqual(failure.exception.status, 404)
        with self.assertRaises(BusinessError):
            shift.issue_order(self.conn, {"shift_id": "NO-SUCH-SHIFT"}, "operator")

    def test_registration_listing_supports_station_filter(self):
        all_rows = shift.list_registrations(self.conn, {"shift_id": "S1", "limit": 500}, "viewer")
        self.assertEqual(all_rows["count"], 192)
        yi_rows = shift.list_registrations(
            self.conn, {"shift_id": "S1", "station_ref": "beam-yi"}, "viewer"
        )
        self.assertEqual(yi_rows["count"], 64)
        self.assertTrue(all(row["reading"] == 830 for row in yi_rows["entries"]))


class HandoverReplayIntegrationTests(unittest.TestCase):
    """通过 dispatch 走完整 HTTP/CLI 同一命令路径的端到端回放。"""

    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory())
        self.path = str(Path(self.directory) / "handover.sqlite3")
        with storage.transaction(self.path) as conn:
            seed_domain(conn)
            shift.seed_scenario(conn)
        self.report = handover.replay(self.path)

    def test_full_narrative_matches_task(self):
        report = self.report
        self.assertTrue(report["retry_same_key_returns_original"])
        self.assertEqual(report["retry_natural"]["order_ref"], "CO-S1")
        self.assertTrue(report["retry_natural"]["replayed"])
        self.assertEqual(report["retry_natural"]["suspended_count"], 1)

        checks = {item["station_ref"]: item for item in report["proposal_checks"]}
        self.assertTrue(checks["beam-jia"]["accepted"])
        self.assertTrue(checks["beam-bing"]["accepted"])
        blocked = checks["beam-yi"]
        self.assertFalse(blocked["accepted"])
        self.assertEqual(blocked["code"], "booking_suspended")
        self.assertEqual(blocked["status"], 409)
        # 校准完成并恢复后，乙站可再接提案。
        self.assertTrue(report["yi_proposal_after_resume"]["accepted"])

        self.assertEqual(report["late_correction"]["status"], "deferred")
        self.assertEqual(report["late_correction"]["deferred_to_shift"], "S2")
        self.assertTrue(report["order_after_correction"]["document_unchanged"])
        self.assertEqual(report["order_after_correction"]["suspended_count"], 1)

        empty = report["next_shift_empty_order"]
        self.assertEqual(empty["kind"], "empty")
        self.assertIsNone(empty["selected_station_ref"])
        self.assertEqual(empty["suspended_count"], 0)

        bench = report["benchmark"]
        self.assertTrue(bench["pass"])
        self.assertGreaterEqual(bench["passed_within_threshold"], 95)
        self.assertEqual(bench["iterations"], 100)
        self.assertEqual(bench["threshold_ms"], 8.0)

        conclusion = report["conclusion"]
        self.assertEqual(conclusion["selected_station"], "乙站（beam-yi）")
        self.assertIn("丙站", conclusion["other_over_limit_station"])
        self.assertIn("bing-exp-037", conclusion["residual_risk"])

    def test_dispatch_command_table_exposes_shift_commands(self):
        operator = dispatch.list_for("operator")
        viewer = dispatch.list_for("viewer")
        for name in (
            "shift-result", "issue-calibration-order", "inspect-calibration-order",
            "list-calibration-orders", "record-energy-correction",
            "list-energy-corrections", "list-energy-registrations", "resume-booking",
        ):
            self.assertIn(name, operator)
        for name in ("shift-result", "inspect-calibration-order", "list-calibration-orders"):
            self.assertIn(name, viewer)
        # 签发类命令不对 viewer 开放。
        self.assertNotIn("issue-calibration-order", viewer)

    def test_run_writes_order_markdown_and_json_artifacts(self):
        out_dir = Path(self.directory) / "artifacts"
        report = handover.run(None, str(out_dir))
        markdown_path = out_dir / "校准单.md"
        json_path = out_dir / "calibration-order.json"
        self.assertTrue(markdown_path.is_file())
        self.assertTrue(json_path.is_file())
        text = markdown_path.read_text(encoding="utf-8")
        self.assertIn("# 光束站交班校准单", text)
        self.assertIn("选中校准站：乙站", text)
        self.assertIn("bing-exp-037", text)
        self.assertIn("甲站班分应是 84 分", text)
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["order_ref"], "CO-S1")
        self.assertTrue(report["benchmark"]["pass"])


if __name__ == "__main__":
    unittest.main()
