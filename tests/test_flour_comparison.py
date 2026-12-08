import unittest
from decimal import Decimal
from scripts.xfit_flour_comparison import flour_kind, build_document, whole_pack_cost
from scripts.wp_publish import PublishError
from test_equipment_comparison import item
from test_plant_comparison import BASE,SAMPLE,catalog

class FlourTests(unittest.TestCase):
    def test_strict_kind_and_model(self):
        def row(i,title,price,category="Mouky",path=None):
            return item(i,title,price,category=category,path=path)
        a=row(1,"Mandlová mouka 500 g",150,path="almond")
        b=row(2,"Organic Coconut Flour - Bio kokosová mouka 250 g",100,path="coconut")
        c=row(3,"Mouka z vlašských ořechů 500 g",200,path="walnut")
        self.assertEqual(flour_kind(c),"walnut")
        self.assertIsNone(flour_kind(row(4,"Kokosový protein 500 g",200)))
        self.assertIsNone(flour_kind(row(5,"Mandlová mouka kokosová směs 500 g",5)))
        self.assertIsNone(flour_kind(row(6,"Mandlová mouka 500 g",5,"Prášek")))
        body=build_document(catalog(a,b,c),BASE,SAMPLE)["content"]
        self.assertEqual(body.count('class="xfit-product-card"'),3)
        self.assertIn("Model 50 g: 15,00 Kč",body)
        self.assertIn("10 × 50 g: 150,00 Kč",body)
        with self.assertRaises(PublishError):
            build_document(catalog(a),BASE,SAMPLE)

    def test_expanded_exact_families_and_checkout(self):
        for title,kind in (("Cizrnová mouka hladká 500 g","chickpea"),("Lněná mouka hnědá 1 kg","flax"),("Dýňová mouka 250 g","pumpkin")):
            self.assertEqual(flour_kind(item(1,title,100,category="Mouky")),kind)
        self.assertIsNone(flour_kind(item(1,"Cizrnová lněná mouka 500 g",100,category="Mouky")))
        self.assertIsNone(flour_kind(item(1,"Dýňová mouka směs 500 g",100,category="Mouky")))
        self.assertEqual(whole_pack_cost({"mass":300,"price":Decimal("89.90")}), (2,Decimal("179.80"),100))
