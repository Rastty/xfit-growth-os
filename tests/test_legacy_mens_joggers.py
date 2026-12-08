import unittest
from scripts.xfit_legacy_mens_joggers import revised, BODY, BACKUP, MARKER, TARGET, CATEGORY_URL, KNOWN_VIDEO, ANCHORS
from scripts.wp_publish import PublishError, editorial_links
from pathlib import Path

class MensJoggersTests(unittest.TestCase):
    def test_reviewed_media_and_links(self):
        images=["https://xfit.cz/wp-content/uploads/2023/04/"+name+".jpg" for name in (
            "sam-moghadam-khamseh-vOZP2LojrHI-unsplash","fitness-mikina-panska-m-a-m-15-54213","teplaky-warrior-cierne-1887")]
        raw="".join("<p>"+a+"</p>" for a in ANCHORS)+"<p>"+("Original reviewed text. "*100)+"</p>"
        raw+=''.join('<p><a href="'+u+'"><img src="'+u+'" alt="Original image"></a></p>' for u in images)
        raw+='<p><a href="https://www.menshealth.com/style/g34102316/best-mens-gym-pants/">Original source</a> <a href="https://cs.wikipedia.org/wiki/Fitness_%28sport%29">Fitness</a> <a href="'+CATEGORY_URL+'">Category</a></p><iframe src="https://www.youtube.com/embed/wernALoJOrw"></iframe>'
        new,words,coupons=revised(raw,raw)
        self.assertGreaterEqual(words,1800)
        self.assertEqual(coupons,0)
        self.assertIn(MARKER,new)
        self.assertEqual(editorial_links(new).count(TARGET),1)
        self.assertIn(KNOWN_VIDEO,editorial_links(new))
        for url in images:
            self.assertIn(url,new)
        with self.assertRaises(PublishError):
            revised(raw.replace("https://www.menshealth.com/style/g34102316/best-mens-gym-pants/","https://example.com/"),raw)
        with self.assertRaises(PublishError):
            revised(new,new)

    def test_exact_backup(self):
        self.assertIn("path: "+str(BACKUP),Path(".github/workflows/xfit-legacy-mens-joggers.yml").read_text())
