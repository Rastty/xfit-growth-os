import unittest
from scripts.xfit_cooking_oil_comparison import cooking_oil_kind, volume_ml, shortlist, build_document, displayed_rows, whole_pack_cost
from scripts.wp_publish import PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class CookingOilTests(unittest.TestCase):
    def test_exact_volume_and_recipe_cost(self):
        def row(i,title,price,category="Oleje ve spreji"):
            return item(i,title,price,category=category)
        a=row(1,"Extra panenský olivový olej ve spreji 200ml",120)
        b=row(2,"Kokosový olej ve spreji 400 ml",180)
        bad=row(3,"Olivový olej ve spreji 2 x 200 ml",5)
        self.assertEqual(volume_ml("Olivový olej 0,2 l"),200)
        for title in ("2 x 200 ml","200 ml + 100 ml","200 g","200 ml 400 ml","3 ks 200 ml"):
            self.assertIsNone(volume_ml(title),title)
        self.assertIsNone(cooking_oil_kind(row(4,"Magnesiový olej ve spreji 200 ml",5)))
        self.assertIsNone(cooking_oil_kind(row(5,"Olivový olej ve spreji 200 ml",5,"Kosmetika")))
        groups=shortlist(catalog(a,b,bad),BASE,SAMPLE)
        self.assertEqual([x["id"] for x in groups["olive"]],["1"])
        self.assertEqual(str(groups["olive"][0]["unit_price"]),"60.00")
        doc=build_document(catalog(a,b,bad),BASE,SAMPLE)
        self.assertEqual(doc["content"].count('class="xfit-product-card"'),2)
        self.assertIn("Modelové použití 5 ml: 3,00 Kč",doc["content"])
        self.assertNotIn("2 x 200 ml",doc["content"])
        with self.assertRaises(PublishError):
            build_document(catalog(a,bad),BASE,SAMPLE)

    def test_nav_and_batch_cost_match_visible_offers(self):
        a=item(1,"Olivový olej ve spreji 200 ml",120,category="Oleje ve spreji")
        b=item(2,"Olivový olej ve spreji 400 ml",180,category="Oleje ve spreji")
        body=build_document(catalog(a,b),BASE,SAMPLE)["content"]
        self.assertIn('data-xfit-pack-min="true">120,00 Kč',body)
        self.assertIn('data-xfit-unit-min="true">45,00 Kč',body)
        self.assertIn('data-xfit-portion-min="true">2,25 Kč',body)
        self.assertIn('150 ml: 67,50 Kč',body)
        self.assertIn('href="#xfit-oil-compare-olive"',body)
        self.assertNotIn('data-xfit-oil-kind="avocado"',body)

    def test_three_distinct_purchase_minima(self):
        rows = [
            {"id":"1","title":"A","price":180,"unit_price":45,"volume":400},
            {"id":"2","title":"B","price":130,"unit_price":65,"volume":200},
            {"id":"3","title":"C","price":100,"unit_price":67,"volume":150},
            {"id":"4","title":"D","price":40,"unit_price":80,"volume":50},
        ]
        self.assertEqual([r["id"] for r in displayed_rows(rows)],["1","3","4"])
        self.assertEqual(whole_pack_cost({"volume":100,"price":90}),(2,180,50))
        self.assertEqual(whole_pack_cost({"volume":150,"price":120}),(1,120,0))
        self.assertEqual(displayed_rows([]),[])
