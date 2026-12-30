import unittest

import pricing
from app import Workspace, example
from assessment import CAPABILITIES, KEYS, QUOTAS, REQUIRED, Supplier
from survey import OPTIONS, parse_survey


class SurveyTests(unittest.TestCase):
    def test_option_coverage(self):
        self.assertEqual(len(CAPABILITIES), 14)
        self.assertEqual(set(OPTIONS.values()), KEYS)
        self.assertEqual(len(REQUIRED), 6)

    def test_export_to_pending_rows(self):
        data = parse_survey(example("survey.csv"))
        self.assertEqual(set(data["claims"]), REQUIRED)
        self.assertEqual(list(data["quotas"].values()), [50, 120, 20, 100000, 500])
        supplier = Supplier(data["name"])
        supplier.ingest(data["claims"], data["quotas"])
        result = supplier.snapshot()
        self.assertEqual(result["status"], "待核验")
        self.assertEqual(len(result["rows"]), 14)
        self.assertEqual(result["passed"], 0)

    def test_unbounded_requires_manual_input(self):
        data = parse_survey(example("survey.csv").replace("素材 10 万", "素材不限"))
        self.assertIsNone(data["quotas"]["素材数"])
        with self.assertRaises(ValueError):
            Supplier("demo").ingest([], data["quotas"])

    def test_unknown_claim(self):
        with self.assertRaises(ValueError):
            parse_survey(example("survey.csv").replace("返回完整用量消耗明细", "新选项"))

    def test_invalid_survey_is_atomic(self):
        supplier = Supplier("demo")
        supplier.ingest(["seed"], QUOTAS)
        before = supplier.snapshot()
        with self.assertRaises(ValueError):
            supplier.ingest([], dict(QUOTAS, 任务并发=-1))
        self.assertEqual(supplier.snapshot(), before)

    def test_claim_does_not_replace_review_or_cross_suppliers(self):
        a, b = Supplier("A"), Supplier("B")
        a.review("task_id", "未通过", "只有代理编号")
        a.ingest(["task_id"], QUOTAS)
        item = a.snapshot()["rows"]["task_id"]
        self.assertTrue(item["conflict"])
        self.assertEqual(item["evidence"], "只有代理编号")
        self.assertEqual(b.snapshot()["rows"]["task_id"]["result"], "未验证")

    def test_require_evidence(self):
        with self.assertRaises(ValueError):
            Supplier("A").review("seed", "通过", " ")

    def test_quota_and_priority_gates(self):
        supplier = Supplier("demo")
        supplier.ingest(list(REQUIRED), QUOTAS)
        for key in REQUIRED:
            supplier.review(key, "通过", "回放通过")
        supplier.review("tools", "未通过", "不在首期范围")
        self.assertEqual(supplier.snapshot()["status"], "可试接")
        supplier.ingest([], dict(QUOTAS, 任务并发=39))
        self.assertEqual(supplier.snapshot()["status"], "接入受阻")
        supplier.ingest([], QUOTAS)
        supplier.review("seed", "未验证", "")
        self.assertEqual(supplier.snapshot()["status"], "待核验")
        supplier.review("seed", "未通过", "不可复现")
        self.assertEqual(supplier.snapshot()["status"], "接入受阻")


class PricingTests(unittest.TestCase):
    def setUp(self):
        self.csv = example("quotes.csv")
        self.catalog = pricing.read_rows(example("catalog.csv"))

    def test_discount_units(self):
        for value in ("０．８５", "85%", "8.5折", "85折", "85"):
            self.assertEqual(pricing.discount(value), "0.85")
        self.assertEqual(pricing.discount("0"), "0")
        for value in ("NaN", "-1", "", "110%", "两档"):
            with self.assertRaises(ValueError):
                pricing.discount(value)

    def test_ambiguous_blocks_whole_batch(self):
        source = example("ambiguous.csv")
        self.assertTrue(pricing.preview(source, self.catalog)["blocked"])
        with self.assertRaises(ValueError):
            pricing.apply(source, self.catalog)
        self.assertEqual(self.catalog, pricing.read_rows(example("catalog.csv")))

    def test_duplicate_target_including_unchanged(self):
        duplicate = self.csv + "\n" + self.csv.splitlines()[-1]
        self.assertTrue(pricing.preview(duplicate, self.catalog)["blocked"])

    def test_mapping_and_platform(self):
        source = "供应商,模型平台,模型编号,模型映射ID,所在平台,折扣\n栖光影像,LumaTest,V-2,FT-02,国内,9折"
        updated = pricing.apply(source, self.catalog)
        self.assertEqual(updated[1][pricing.PRICE], "0.9")
        self.assertEqual(updated[0], self.catalog[0])
        self.assertTrue(pricing.preview(source.replace("国内", "海外"), self.catalog)["blocked"])

    def test_invalid_headers(self):
        with self.assertRaises(ValueError):
            pricing.read_rows(self.csv.replace("资源类别", "折扣"))

    def test_repeat_is_noop(self):
        self.assertEqual(pricing.preview(self.csv, self.catalog)["changes"], 2)
        updated = pricing.apply(self.csv, self.catalog)
        self.assertEqual(pricing.preview(self.csv, updated)["changes"], 0)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Workspace()
        self.batch = dict(csv=example("quotes.csv"), version=self.workspace.version)

    def test_preview_bound_to_csv_and_revision(self):
        with self.assertRaises(ValueError):
            self.workspace.change(dict(self.batch, action="apply"))
        plan = self.workspace.change(dict(self.batch, action="preview"))
        apply = dict(self.batch, action="apply", ticket=plan["ticket"])
        with self.assertRaises(ValueError):
            self.workspace.change(dict(apply, csv=self.batch["csv"].replace("8折", "7折")))
        result = self.workspace.change(apply)
        self.assertEqual(result["catalog"][0][pricing.PRICE], "0.8")
        with self.assertRaises(ValueError):
            self.workspace.change(apply)

    def test_reset_rejects_stale_edits(self):
        plan = self.workspace.change(dict(self.batch, action="preview"))
        self.workspace.change(dict(self.batch, action="reset"))
        with self.assertRaises(ValueError):
            self.workspace.change(dict(self.batch, action="apply", ticket=plan["ticket"]))

    def test_duplicate_name_rejected(self):
        data = parse_survey(example("survey.csv"))
        self.workspace.change(dict(data, action="survey", create=True, version=self.workspace.version))
        with self.assertRaises(ValueError):
            self.workspace.change(dict(data, action="survey", create=True, version=self.workspace.version))

    def test_import_and_create_share_unicode_name_matching(self):
        source = example("survey.csv")
        data = parse_survey(source)
        data["name"] = "Straße"
        self.workspace.change(dict(data, action="survey", create=True, version=self.workspace.version))
        version = self.workspace.version
        alias = "ＳＴＲＡＳＳＥ"
        preview = self.workspace.change(dict(action="import", csv=source.replace("云帧样例", alias), version=version))
        self.assertEqual(preview["name"], "Straße")
        with self.assertRaisesRegex(ValueError, "同名供应商"):
            self.workspace.change(dict(data, name=alias, action="survey", create=True, version=version))
        self.workspace.change(dict(preview, action="survey", create=False, version=version))

    def test_review_boundaries_and_unverified_clears_record(self):
        body = {
            "action": "review",
            "name": "栖光影像",
            "key": "seed",
            "result": "通过",
            "evidence": "x" * 240,
            "version": self.workspace.version,
        }
        self.workspace.change(body)
        with self.assertRaises(ValueError):
            self.workspace.change(dict(body, evidence="x" * 241, version=self.workspace.version))
        self.workspace.change(dict(body, result="未验证", evidence="", version=self.workspace.version))
        self.assertEqual(self.workspace.suppliers["栖光影像"].snapshot()["rows"]["seed"]["evidence"], "")

    def test_supplier_name_and_quota_boundaries(self):
        data = parse_survey(example("survey.csv"))
        data["name"] = "甲" * 24
        data["quotas"] = {key: 10**9 for key in QUOTAS}
        self.workspace.change(dict(data, action="survey", create=True, version=self.workspace.version))
        data["name"] = "乙" * 25
        with self.assertRaises(ValueError):
            self.workspace.change(dict(data, action="survey", create=True, version=self.workspace.version))

    def test_pending_previews_are_capped(self):
        for _ in range(17):
            self.workspace.change(dict(self.batch, action="preview"))
        self.assertEqual(len(self.workspace.pending), 16)

    def test_missing_supplier_is_explicit(self):
        with self.assertRaisesRegex(ValueError, "供应商不存在，请刷新页面"):
            self.workspace.change(dict(self.batch, action="review", name="不存在", key="seed", result="通过", evidence="依据"))
        with self.assertRaisesRegex(ValueError, "供应商不存在，请刷新页面"):
            self.workspace.change(dict(self.batch, action="survey", create=False, name="不存在", claims=[], quotas=QUOTAS))


if __name__ == "__main__":
    unittest.main()
