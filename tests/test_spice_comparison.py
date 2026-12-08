import unittest
from scripts.xfit_spice_comparison import spice_kind, build_document, shortlist
from scripts.wp_publish import PublishError
from scripts.xfit_editorial_gate import check_document
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class SpiceTests(unittest.TestCase):
    def test_strict_food_identity_and_model(self):
        def row(i,title,price,category="Koření",path=None):
            return item(i,title,price,category=category,path=path)
        a=row(1,"Černý pepř celý 500 g",150,path="pepper")
        b=row(2,"Sušený česnek mletý 250 g",100,path="garlic")
        c=row(3,"Cejlonská skořice 100 g",200,path="cinnamon")
        self.assertEqual(spice_kind(a),"pepper_whole")
        self.assertEqual(spice_kind(c),"cinnamon_ceylon")
        self.assertEqual(spice_kind(row(4,"Římský kmín 100 g",30)),"cumin")
        for title in ("Černý pepř extrakt 100 g","Česnekový prášek směs 100 g","Kurkuma piperin kapsle 100 g","Černý kmín 100 g","Paprika sladká uzená 100 g"):
            self.assertIsNone(spice_kind(row(5,title,5)),title)
        self.assertIsNone(spice_kind(row(6,"Černý pepř celý 500 g",5,"Extrakty z přírody")))
        doc=build_document(catalog(a,b,c),BASE,SAMPLE)
        self.assertEqual(doc["content"].count('class="xfit-product-card"'),3)
        self.assertIn("Model 2 g: 0,60 Kč",doc["content"])
        self.assertIn("10 × 2 g: 6,00 Kč",doc["content"])
        self.assertGreaterEqual(check_document(doc)["word_count"],1800)
        self.assertEqual(doc["content"].count('rel="sponsored nofollow noopener noreferrer"'),3)
        with self.assertRaises(PublishError):
            build_document(catalog(a),BASE,SAMPLE)
        self.assertFalse(shortlist(catalog(a,dict(a,price_czk=900)),BASE,SAMPLE)["pepper_whole"])
