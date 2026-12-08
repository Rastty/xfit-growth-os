import unittest
from scripts.xfit_legacy_hiit_practical import revised, corrected_source, BODY, TARGETS, ANCHORS, CORRECTIONS, MARKER, BACKUP, require_reviewed_source
from scripts.wp_publish import PublishError, editorial_links
from pathlib import Path
from unittest.mock import patch

class LegacyHiitTests(unittest.TestCase):
    def test_exact_corrections_and_original_media(self):
        raw='<p>Original image attribution.</p><img src="https://xfit.cz/wp-content/uploads/2015/07/hiit.jpg" alt="Original image">'
        raw+=''.join("<h3>"+a+"</h3>" for a in ANCHORS)
        raw+=''.join("<p>"+old+"</p>" for old,new in CORRECTIONS)
        result,words=revised({"content":{"raw":raw,"rendered":raw}})
        self.assertGreaterEqual(words,1800)
        self.assertTrue(result.startswith(corrected_source(raw)+"\n\n"))
        self.assertEqual(editorial_links(result),editorial_links(raw)+editorial_links(BODY.read_text()))
        for old,new in CORRECTIONS:
            self.assertNotIn(old,result)
            self.assertIn(new,result)
        with self.assertRaises(PublishError):
            revised({"content":{"raw":result,"rendered":result}})
        with self.assertRaises(PublishError):
            corrected_source(raw.replace(CORRECTIONS[0][0],"Unexpected new source"))
        with self.assertRaises(PublishError):
            corrected_source(raw+CORRECTIONS[0][0])

    def test_exact_backup(self):
        self.assertIn("path: "+str(BACKUP),Path(".github/workflows/xfit-legacy-hiit-practical.yml").read_text())

    def test_exact_typographic_encoding_and_source_pin(self):
        raw=" ".join(old for old,new in CORRECTIONS)
        encoded=raw.replace("“","&ldquo;").replace("”","&#8221;")
        self.assertEqual(corrected_source(encoded),corrected_source(raw))
        with self.assertRaises(PublishError):
            corrected_source(raw.replace("klouby - s výjimkou","klouby — s výjimkou"))
        row={"id":280,"content":{"raw":raw}}
        with self.assertRaises(PublishError):
            require_reviewed_source(row)
        from scripts.xfit_legacy_hiit_practical import sha
        with patch("scripts.xfit_legacy_hiit_practical.REVIEWED_SHA",sha(raw)):
            require_reviewed_source(row)
            with self.assertRaises(PublishError):
                require_reviewed_source({"id":281,"content":{"raw":raw}})
