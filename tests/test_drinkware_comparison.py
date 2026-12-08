import unittest
from scripts.xfit_drinkware_comparison import drinkware_kind,shortlist,build_document
from scripts.wp_publish import PublishError
from scripts.xfit_editorial_gate import check_document
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

def row(i,title,price=75,path=None,category="Šejkry a láhve"):
    return item(i,title,price,path=path,category=category)

class DrinkwareTests(unittest.TestCase):
    def test_strict_designation_and_category(self):
        for title,expected in (("Smart Šejkr Warrior vícedílný 600ml + 350ml","shaker"),
                               ("Shaker NaMaximum 600ml","shaker"),("Láhev Endurance 750ml","bottle"),
                               ("Proteinový MIX se shakerem",None),("Náhradní víčko pro shaker",None),
                               ("Shaker náhradní víčko",None),("Kosmetika v lahvi",None)):
            self.assertEqual(drinkware_kind(row(1,title)),expected)
        self.assertIsNone(drinkware_kind(row(1,"Shaker",category="Proteiny")))
    def test_real_family_price_and_disclosure(self):
        rows=catalog(row(1,"Shaker A",74,path="shaker-a"),row(2,"Shaker A modrý",75,path="shaker-a"),
                     row(3,"Šejkr B",119),row(4,"Láhev C",75))
        doc=build_document(rows,BASE,SAMPLE)
        self.assertEqual(check_document(doc)["product_cards"],3)
        self.assertIn("74,00 Kč",doc["content"])
        self.assertIn("nekupujte novou",doc["content"])
        self.assertEqual(doc["content"].count('rel="sponsored nofollow noopener noreferrer"'),3)
        self.assertEqual([x["id"] for x in shortlist(rows,BASE,SAMPLE)["shaker"]],["1","3"])
    def test_conflict_and_dispatch_fail_closed(self):
        a,b,c=row(1,"Shaker A"),row(2,"Shaker B"),row(3,"Láhev C")
        for rows in (catalog(a,dict(a,price_czk=2000),b,c),catalog(a,b,dict(c,delivery_date="10"))):
            with self.assertRaises(PublishError):
                build_document(rows,BASE,SAMPLE)

    def test_starter_budget_distinguishes_one_off_and_consumption(self):
        rows=[row(1,"Shaker A",75),row(2,"Šejkr B",119),row(3,"Láhev C",90)]
        self.assertNotIn('id="xfit-shaker-start-budget"',build_document(catalog(*rows),BASE,SAMPLE)["content"])
        powders=[row(4,"Whey Protein 500 g",240,category="Syrovátkové proteiny"),
                 row(5,"Whey Protein 1 kg",360,category="Syrovátkové proteiny"),
                 row(6,"Whey Protein Bar 500 g",1,category="Syrovátkové proteiny")]
        body=build_document(catalog(*rows,*powders),BASE,SAMPLE)["content"]
        self.assertIn('href="#xfit-shaker-start-budget"',body)
        self.assertIn('data-xfit-starter-total>315,00 Kč',body)
        self.assertIn('data-xfit-starter-total>555,00 Kč',body)
        self.assertIn('data-xfit-starter-use>72,00 Kč',body)
        self.assertIn('data-xfit-starter-use>432,00 Kč',body)
        self.assertNotIn('Whey Protein Bar',body)
        self.assertEqual(body.count('class="xfit-product-card"'),3)
        self.assertEqual(body.count('rel="sponsored nofollow noopener noreferrer"'),3)

    def test_same_pack_covers_both_scenarios_without_duplicate_editorial_paragraph(self):
        rows=catalog(row(1,"Shaker A",75),row(2,"Šejkr B",119),row(3,"Láhev C",90),
                     row(4,"Whey Protein 1 kg",360,category="Syrovátkové proteiny"))
        doc=build_document(rows,BASE,SAMPLE)
        self.assertEqual(doc["content"].count('data-xfit-starter-total>435,00 Kč'),2)
        self.assertIn("Výdaj pro 5 příprav",doc["content"])
        self.assertIn("Výdaj pro 30 příprav",doc["content"])
        self.assertTrue(check_document(doc,commercial=True)["passed"])
