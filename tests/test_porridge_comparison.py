import unittest
from scripts.xfit_porridge_comparison import porridge_kind, shortlist, build_document, whole_pack_cost, basket_line
from scripts.wp_publish import PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class PorridgeTests(unittest.TestCase):
    def test_exact_mass_and_model_serving_price(self):
        def row(i,title,price,category="Snídaňové kaše"):
            return item(i,title,price,category=category)
        a=row(1,"Instant Rice Porridge - Instantní rýžová kaše 1 kg",160)
        b=row(2,"Instantní pohanková kaše 500 g",149)
        c=row(3,"Rice Porridge Protein Chocolate 1 kg",250)
        bad=row(4,"Instantní rýžová kaše 2 x 500 g",5)
        self.assertIsNone(porridge_kind(row(5,"Instantní rýžová kaše",5,"Proteiny")))
        self.assertIsNone(porridge_kind(row(6,"Rýžová mouka 1 kg",5)))
        groups=shortlist(catalog(a,b,c,bad),BASE,SAMPLE)
        self.assertEqual([x["id"] for x in groups["rice"]],["1"])
        self.assertEqual([x["id"] for x in groups["protein"]],["3"])
        self.assertEqual(str(groups["rice"][0]["unit_price"]),"16.00")
        doc=build_document(catalog(a,b,c,bad),BASE,SAMPLE)
        self.assertEqual(doc["content"].count('class="xfit-product-card"'),3)
        self.assertIn("Modelová porce 50 g: 8,00 Kč",doc["content"])
        self.assertNotIn("2 x 500 g",doc["content"])
        with self.assertRaises(PublishError):
            build_document(catalog(a,bad),BASE,SAMPLE)

    def test_nav_and_monthly_cost_match_visible_offers(self):
        a=item(1,"Instantní rýžová kaše 1 kg",160,category="Snídaňové kaše")
        b=item(2,"Instantní rýžová kaše 500 g",100,category="Snídaňové kaše")
        body=build_document(catalog(a,b),BASE,SAMPLE)["content"]
        self.assertIn('data-xfit-pack-min="true">100,00 Kč',body)
        self.assertIn('data-xfit-unit-min="true">16,00 Kč',body)
        self.assertIn('data-xfit-portion-min="true">8,00 Kč',body)
        self.assertIn('30 × 50 g: 240,00 Kč',body)
        self.assertIn('href="#xfit-porridge-compare-rice"',body)
        self.assertNotIn('data-xfit-porridge-kind="oat"',body)

    def test_whole_pack_checkout_can_reverse_unit_price_ranking(self):
        a=item(1,"Instantní rýžová kaše 1 kg",160,category="Snídaňové kaše")
        b=item(2,"Instantní rýžová kaše 500 g",100,category="Snídaňové kaše")
        groups=shortlist(catalog(a,b),BASE,SAMPLE)
        self.assertEqual(whole_pack_cost(groups["rice"][0]), (2,320,500))
        self.assertEqual(whole_pack_cost(groups["rice"][1]), (3,300,0))
        body=build_document(catalog(a,b),BASE,SAMPLE)["content"]
        self.assertIn('Nákup alespoň 1,5 kg: 320,00 Kč',body)
        self.assertIn('Nákup alespoň 1,5 kg: 300,00 Kč',body)
        self.assertIn('data-xfit-porridge-checkout-min>300,00 Kč',body)
        self.assertIn('href="#xfit-porridge-offer-2">Instantní rýžová kaše 500 g',body)
        self.assertEqual(whole_pack_cost({"mass":2000,"price":250}),(1,250,500))

    def test_basket_uses_real_packs_and_optional_topping(self):
        from decimal import Decimal
        a=item(1,"Instantní rýžová kaše 1 kg",160,category="Snídaňové kaše")
        b=item(2,"Instantní rýžová kaše 500 g",100,category="Snídaňové kaše")
        s=item(3,"Slunečnicová semínka 200 g",40,category="Ořechy a semínka")
        body=build_document(catalog(a,b,s),BASE,SAMPLE)["content"]
        self.assertIn('href="#xfit-breakfast-basket"',body)
        self.assertIn('data-xfit-basket-scenario="5"',body)
        self.assertIn('data-xfit-basket-scenario="30"',body)
        self.assertIn('data-xfit-basket-total>140,00 Kč',body)
        self.assertIn('data-xfit-basket-total>380,00 Kč',body)
        self.assertIn('data-xfit-basket-use-total>60,00 Kč',body)
        self.assertEqual(body.count('class="xfit-product-card"'),2)
        self.assertNotIn('id="xfit-breakfast-basket"',build_document(catalog(a,b),BASE,SAMPLE)["content"])
        self.assertEqual(basket_line({"mass":200,"price":Decimal("40")},300),
                         {"packs":2,"checkout":Decimal("80"),"left":100,"consumed":Decimal("60.00")})
