import unittest
from scripts.xfit_legacy_cocktail_budget import revised, BODY, TARGETS, ANCHORS, MARKER, BACKUP
from scripts.wp_publish import PublishError, editorial_links
from pathlib import Path

class CocktailBudgetTests(unittest.TestCase):
    def test_append_only_and_duplicate_guard(self):
        raw="<p>Original recipe source and images stay.</p>"+''.join("<h3>"+a+"</h3><p>Original ingredients preserved.</p>" for a in ANCHORS)
        row={"content":{"raw":raw,"rendered":raw}}
        new,words=revised(row)
        self.assertTrue(new.startswith(raw+"\n\n"))
        self.assertGreaterEqual(words,1800)
        self.assertEqual(editorial_links(new),editorial_links(raw)+editorial_links(BODY.read_text()))
        for target in TARGETS:
            self.assertEqual(editorial_links(new).count(target),1)
        with self.assertRaises(PublishError):
            revised({"content":{"raw":new,"rendered":new}})
        with self.assertRaises(PublishError):
            revised({"content":{"raw":raw,"rendered":raw.replace(ANCHORS[0],"Different source")}})

    def test_backup_path(self):
        self.assertIn("path: "+str(BACKUP),Path(".github/workflows/xfit-legacy-cocktail-budget.yml").read_text())
