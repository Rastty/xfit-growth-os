import unittest
from datetime import datetime, timezone
from scripts.xfit_tea_breakfast_handoff import splice, ANCHOR, PARAGRAPH, TARGET, BACKUP
from scripts.xfit_porridge_refresh import segments
from scripts.wp_publish import editorial_links
from pathlib import Path
from scripts.xfit_porridge_comparison import build_document
from scripts.wp_publish import MARKER, PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class TeaBreakfastTests(unittest.TestCase):
    def test_backup_path_matches_release(self):
        workflow=Path(".github/workflows/xfit-tea-breakfast-handoff.yml").read_text()
        self.assertIn("path: "+str(BACKUP),workflow)
        self.assertIn("if-no-files-found: error",workflow)

    def test_exact_editorial_handoff(self):
        from unittest.mock import patch
        raw=MARKER+"\n<p>Generated offers</p>\n"+ANCHOR+"\n<p>Original end</p>"
        with patch("scripts.xfit_tea_breakfast_handoff.segments",return_value=((0,1),(1,2),(2,raw.index(ANCHOR)))), patch("scripts.xfit_tea_breakfast_handoff.check_document"):
            new=splice(raw)
            self.assertEqual(new.replace("\n"+PARAGRAPH,"",1),raw)
            self.assertEqual(editorial_links(new).count(TARGET),1)
            with self.assertRaises(PublishError):
                splice(new)
            with self.assertRaises(PublishError):
                splice(raw.replace(ANCHOR,"Changed"))
