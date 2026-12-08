import unittest
from unittest.mock import patch
from scripts.xfit_joggers_isolated_recovery import original_plan, require_unchanged, POST_ID, URL, BACKUP, sha
from scripts.wp_publish import PublishError
from pathlib import Path

def post():
    return {"id":POST_ID,"link":URL,"slug":"panske-fitness-teplaky-jake-jsou-dulezite-funkce-a-vlastnosti",
            "status":"publish","categories":[1],"tags":[],"sticky":False,"featured_media":12,
            "title":{"raw":"title"},"excerpt":{"raw":""},"modified_gmt":"2026-12-08T09:00:00",
            "content":{"raw":"original","rendered":"original"}}

class JoggersIsolatedRecoveryTests(unittest.TestCase):
    def test_artifact_exact_hash_and_coupon_count(self):
        old=post()
        saved={"schema":1,"wordpress_writes":0,"before":old,"before_sha":sha("original"),
               "after_sha":sha("new"),"coupon_count":3}
        with patch("scripts.xfit_joggers_isolated_recovery.revised",return_value=("new",1895,3)):
            self.assertEqual(original_plan(saved),(old,"new",1895))
            with self.assertRaises(PublishError):
                original_plan({**saved,"after_sha":"bad"})
            with self.assertRaises(PublishError):
                original_plan({**saved,"coupon_count":0})

    def test_reject_any_changed_source_metadata_or_modification(self):
        old=post()
        require_unchanged(old,post())
        for change in ({"id":2},{"modified_gmt":"other"},{"content":{"raw":"changed"}},
                       {"categories":[2]}):
            with self.assertRaises(PublishError):
                require_unchanged(old,{**post(),**change})

    def test_workflow_no_rerun_and_exact_backup(self):
        workflow=Path(".github/workflows/xfit-joggers-isolated-recovery.yml").read_text()
        self.assertIn("if: github.run_attempt == 1",workflow)
        self.assertIn("path: "+str(BACKUP),workflow)
        self.assertIn("issues: read",workflow)
        self.assertNotIn("workflow_dispatch",workflow)
