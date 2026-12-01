import unittest
from scripts.xfit_carbohydrate_comparison import carbohydrate_kind, shortlist, build_document
from scripts.wp_publish import PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class CarbohydrateTests(unittest.TestCase):
    def test_exact_category_and_price(self):
        def row(i,title,price,category="Jednoduché / Rychlé sacharidy",path=None):
            return item(i,title,price,category=category,path=path)
        a=row(1,"Maltodextrín Natural 1kg",160,path="malt")
        b=row(2,"Maltodextrín Natural 500 g",100,path="malt")
        c=row(3,"Glucose - Dextróza - Hroznový cukr 1kg",180)
        bad=row(4,"Maltodextrin Fruktóza mix 1 kg",5)
        self.assertIsNone(carbohydrate_kind(bad))
        self.assertIsNone(carbohydrate_kind(row(5,"D-Ribose prášek 500g",10)))
        self.assertIsNone(carbohydrate_kind(row(6,"Maltodextrin 500g",5,"Proteiny")))
        groups=shortlist(catalog(a,b,c,bad),BASE,SAMPLE)
        self.assertEqual(len(groups["maltodextrin"]),2)
        doc=build_document(catalog(a,b,c,bad),BASE,SAMPLE)
        body=doc["content"]
        self.assertEqual(body.count('class="xfit-product-card"'),3)
        self.assertIn("Model 30 g: 4,80 Kč",body)
        self.assertIn("10 × 30 g: 48,00 Kč",body)
        self.assertIn("Nákup alespoň 1 kg: 200,00 Kč",body)
        self.assertIn("data-xfit-carb-checkout-min>160,00 Kč",body)
        self.assertIn("data-xfit-checkout-nav-min=\"true\">160,00 Kč",body)
        self.assertIn("Balení: 2 · zůstane 0 g",body)
        from decimal import Decimal
        from scripts.xfit_carbohydrate_comparison import whole_pack_cost
        self.assertEqual(whole_pack_cost({"mass":600,"price":Decimal("120")}), (2,Decimal("240"),200))
        self.assertNotIn("mix 1 kg",body)
        with self.assertRaises(PublishError):
            build_document(catalog(a,b,bad),BASE,SAMPLE)
