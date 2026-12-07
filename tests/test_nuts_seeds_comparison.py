import unittest
from scripts.xfit_nuts_seeds_comparison import nuts_seeds_kind, shortlist, build_document, whole_pack_cost
from scripts.wp_publish import PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class NutsSeedsTests(unittest.TestCase):
    def test_exact_identity_and_recipe_cost(self):
        def row(i,title,price,category="Ořechy a semínka"):
            return item(i,title,price,category=category)
        a=row(1,"Mandle Carmel Natural 500 g",150)
        b=row(2,"Chia semínka 500 g",100)
        c=row(3,"Pistácie jádra 250 g",200)
        for title in ("Pistácie solené 500 g","Konopná semínka neloupaná 500 g",
                      "FlaxSeed Powder 500 g","Arašídové máslo 500 g",
                      "Mandle a kešu mix 500 g","Para ořechy 500 g"):
            self.assertIsNone(nuts_seeds_kind(row(4,title,5)),title)
        self.assertIsNone(nuts_seeds_kind(row(5,"Mandle 500 g",5,"Proteiny")))
        bad=row(6,"Mandle 2 x 500 g",5)
        groups=shortlist(catalog(a,b,c,bad),BASE,SAMPLE)
        self.assertEqual([x["id"] for x in groups["almond"]],["1"])
        self.assertEqual(str(groups["almond"][0]["unit_price"]),"30.00")
        doc=build_document(catalog(a,b,c,bad),BASE,SAMPLE)
        self.assertEqual(doc["content"].count('class="xfit-product-card"'),3)
        self.assertIn("Modelový přídavek 10 g: 3,00 Kč",doc["content"])
        self.assertNotIn("2 x 500 g",doc["content"])
        with self.assertRaises(PublishError):
            build_document(catalog(a,bad),BASE,SAMPLE)

    def test_nav_separates_food_families_and_matches_recipe_budget(self):
        a=item(1,"Mandle Natural 500 g",150,category="Ořechy a semínka")
        b=item(2,"Mandle Natural 200 g",80,category="Ořechy a semínka")
        c=item(3,"Chia semínka 500 g",100,category="Ořechy a semínka")
        body=build_document(catalog(a,b,c),BASE,SAMPLE)["content"]
        self.assertIn('data-xfit-pack-min="true">80,00 Kč',body)
        self.assertIn('data-xfit-unit-min="true">30,00 Kč',body)
        self.assertIn('data-xfit-portion-min="true">3,00 Kč',body)
        self.assertIn('Celých přídavků po 10 g: 50',body)
        self.assertIn('role="group" aria-label="Ořechy a arašídy"',body)
        self.assertIn('role="group" aria-label="Semínka"',body)
        self.assertIn('href="#xfit-nuts-compare-chia"',body)
        self.assertNotIn('data-xfit-nuts-kind="pumpkin"',body)

    def test_recipe_checkout_reverses_unit_price_ranking(self):
        a=item(1,"Mandle Natural 500 g",150,category="Ořechy a semínka")
        b=item(2,"Mandle Natural 200 g",65,category="Ořechy a semínka")
        groups=shortlist(catalog(a,b),BASE,SAMPLE)
        self.assertEqual(whole_pack_cost(groups["almond"][0]), (1,150,200))
        self.assertEqual(whole_pack_cost(groups["almond"][1]), (2,130,100))
        body=build_document(catalog(a,b),BASE,SAMPLE)["content"]
        self.assertIn("300 g spotřeby: 90,00 Kč",body)
        self.assertIn("Nákup alespoň 300 g: 150,00 Kč",body)
        self.assertIn("Nákup alespoň 300 g: 130,00 Kč",body)
        self.assertIn("Balení: 2 · zůstane 100 g",body)
        self.assertIn('data-xfit-recipe-min>130,00 Kč',body)
        self.assertIn('href="#xfit-nuts-offer-2">Mandle Natural 200 g',body)
        self.assertEqual(whole_pack_cost({"mass":300,"price":90}),(1,90,0))
