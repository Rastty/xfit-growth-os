import unittest
from scripts.xfit_sweetener_comparison import sweetener_kind, shortlist, build_document
from scripts.wp_publish import PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class SweetenerTests(unittest.TestCase):
    def test_strict_kind_and_price(self):
        def row(i,title,price,category="Práškové sladidla",path=None):
            return item(i,title,price,category=category,path=path)
        a=row(1,"Erythritol 1 kg",240,path="ery")
        b=row(2,"Xylitol - březový cukr 500 g",150,path="xyl")
        c=row(3,"Stévie s erythritolem 500 g",200,path="mix")
        self.assertEqual(sweetener_kind(c),"erythritol-stevia")
        self.assertEqual(sweetener_kind(row(7,"Xylitol 100 g",150,"Náhrady cukru")),"xylitol")
        self.assertIsNone(sweetener_kind(row(8,"Erythritol kapky 100 g",150,"Náhrady cukru")))
        self.assertIsNone(sweetener_kind(row(4,"Stévie 100 g",200)))
        self.assertIsNone(sweetener_kind(row(5,"Erythritol xylitol mix 500 g",5)))
        self.assertIsNone(sweetener_kind(row(6,"Erythritol 500 g",5,"Prášek")))
        body=build_document(catalog(a,b,c),BASE,SAMPLE)["content"]
        self.assertEqual(body.count('class="xfit-product-card"'),3)
        self.assertIn("Model 10 g: 2,40 Kč",body)
        self.assertIn("10 × 10 g: 24,00 Kč",body)
        with self.assertRaises(PublishError):
            build_document(catalog(a),BASE,SAMPLE)
