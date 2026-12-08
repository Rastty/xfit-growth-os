import unittest
from scripts.xfit_tea_comparison import tea_kind, build_document, shortlist
from scripts.wp_publish import PublishError
from scripts.xfit_editorial_gate import check_document
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class TeaTests(unittest.TestCase):
    def test_strict_food_identity_and_model(self):
        def row(i,title,price,category="Čaje",path=None):
            return item(i,title,price,category=category,path=path)
        a=row(1,"Sypaný Zelený čaj - Sencha 100 g",180,path="sencha")
        b=row(2,"Gunpowder zelený čaj 250 g",350,path="gunpowder")
        c=row(3,"Sypaný ovocný čaj skořice a jablko 100 g",200,path="fruit")
        for product,kind in ((a,"sencha"),(b,"gunpowder"),(c,"fruit_apple"),
              (row(4,"Pu-Erh sypaný čaj 500 g",399),"puerh"),
              (row(5,"Matcha zelený čaj prášek 100 g",299),"matcha"),
              (row(6,"Earl Grey černý čaj sypaný 250 g",399),"earl_grey")):
            self.assertEqual(tea_kind(product),kind)
        for title in ("Zelený čaj Sencha extrakt 100 g","Matcha zelený čaj prášek latte 100 g","Yerba Maté Green Detox 500 g","Zelený čaj Sencha Gunpowder 100 g","Matcha zelený čaj tablety 100 g"):
            self.assertIsNone(tea_kind(row(7,title,5)),title)
        self.assertIsNone(tea_kind(row(8,"Sypaný Zelený čaj - Sencha 100 g",5,"Extrakty z přírody")))
        doc=build_document(catalog(a,b,c),BASE,SAMPLE)
        self.assertEqual(doc["content"].count('class="xfit-product-card"'),3)
        self.assertIn("Model 2 g: 3,60 Kč",doc["content"])
        self.assertIn("10 × 2 g: 36,00 Kč",doc["content"])
        self.assertGreaterEqual(check_document(doc)["word_count"],1800)
        self.assertEqual(doc["content"].count('rel="sponsored nofollow noopener noreferrer"'),3)
        with self.assertRaises(PublishError):
            build_document(catalog(a),BASE,SAMPLE)
        self.assertFalse(shortlist(catalog(a,dict(a,price_czk=900)),BASE,SAMPLE)["sencha"])
