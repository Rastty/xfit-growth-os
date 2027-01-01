import unittest
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit
from scripts.xfit_whey_guide import build_document, kind_label
from scripts.wp_publish import PublishError

BASE=("https://www.namaximum.cz/?utm_medium=affiliate&utm_campaign=affial.com"
      "&utm_source=pap&a_aid=EXAMPLEID&a_bid=EXAMPLEBID")
SAMPLE=("https://www.namaximum.cz/kategorie/kreatin/creatine-creapure"
        "?variant=392&utm_medium=affiliate&utm_campaign=affial.com"
        "&utm_source=pap&a_aid=EXAMPLEID&a_bid=EXAMPLEBID")

def offer(id,name,price,category="Syrovátkové proteiny"):
    return {"id":str(id),"title":name,"price_czk":price,
            "category":category,"merchant":"NaMaximum.cz",
            "ean":str(id),"source_url":"https://www.namaximum.cz/p/whey?variant="+str(id)}
class WheyTests(unittest.TestCase):
    def setUp(self):
        self.catalog={"merchant":"namaximum.cz","merchant_match":True,"products":[
            offer(11,"Whey WPC 1kg",700),
            offer(12,"Whey Isolate 750g",1100),
            offer(13,"Whey Concentrate 500g",450),
            offer(14,"Whey gainer 1kg",400,"Proteiny na objem a růst svalů")
        ]}
    def test_whole_pack_checkout_model_is_not_consumption_price(self):
        from decimal import Decimal
        from scripts.xfit_whey_guide import model_checkout
        self.assertEqual(model_checkout({"mass_g":500,"price_czk":450}),
                         (Decimal("27.00"),Decimal("810.00"),2,Decimal("900"),100))
        self.assertEqual(model_checkout({"mass_g":1000,"price_czk":700}),
                         (Decimal("21.00"),Decimal("630.00"),1,Decimal("700"),100))
        body=build_document(self.catalog,BASE,SAMPLE)["content"]
        self.assertIn("Nákup alespoň 900 g: 900,00 Kč",body)
        self.assertIn("900 g spotřeby: 630,00 Kč",body)
        self.assertIn("data-xfit-whey-checkout-min>700,00 Kč",body)
        self.assertIn('id="xfit-whey-compare" class="google-anno-skip"',body)
        self.assertEqual(body.count('class="xfit-product-card"'),3)

    def test_lowest_checkout_shows_whole_packs_and_remainder(self):
        # The two-kilogram pack costs less per gram, but two smaller packs cost less at checkout.
        self.catalog["products"][0] = offer(11, "Whey WPC 2kg", 1200)
        body = build_document(self.catalog, BASE, SAMPLE)["content"]
        summary = body.split('<p data-xfit-whey-lowest-checkout', 1)[1].split('</p>', 1)[0]
        self.assertIn("Whey Concentrate 500g", summary)
        self.assertIn("900,00 Kč", summary)
        self.assertIn("Nákup: 2 × 500 g. Po využití 900 g zbude 100 g prášku.", summary)

    def test_whey_document(self):
        doc=build_document(self.catalog,BASE,SAMPLE)
        self.assertEqual(doc["slug"],"xfit-os-syrovatkovy-protein-porovnani")
        self.assertIn("Ceny se mohou měnit",doc["content"])
        self.assertIn('rel="sponsored nofollow noopener noreferrer"',doc["content"])
        self.assertNotIn("Whey gainer",doc["content"])
    def test_unit_price_basis_is_visible_before_quick_pick_purchase_links(self):
        body = build_document(self.catalog, BASE, SAMPLE)["content"]
        notice = "Cena za 100 g se vztahuje k prášku."
        self.assertEqual(body.count(notice), 1)
        self.assertLess(body.index(notice), body.index('data-xfit-quick-pick='))
        self.assertLess(body.index(notice), body.index('rel="sponsored '))

    def test_buying_guide_links_to_actual_protein_nutrition_label_method(self):
        body = build_document(self.catalog, BASE, SAMPLE)["content"]
        guide = "https://xfit.cz/xfit-os-cena-proteinu-podle-etikety/"
        self.assertEqual(body.count('href="' + guide + '"'), 1)
        self.assertLess(body.index(guide),
                        body.index('<h2>Než koupíte protein'))
        self.assertIn("skutečné bílkoviny", body)
        self.assertIn("Bez ověřeného údaje o bílkovinách", body)
        self.assertIn("nemusíte kupovat nic", body)
        # The new link is in-domain education, never a sponsored redirect.
        self.assertEqual(body.count('rel="sponsored nofollow'), 5)

    def test_collagen_creatine_and_electrolyte_whey_blends_are_not_ranked_as_plain_whey(self):
        # These are synthetically cheap examples, so a unit-price-only
        # ranking would incorrectly elevate them above comparable whey powders.
        for name in ("Daily Whey Protein +Collagen +Elektrolyty +Kreatin 1kg",
                     "Whey Protein with Creatine 1kg",
                     "Whey Protein Kolagen 1kg"):
            self.catalog["products"].append(offer(150+len(self.catalog["products"]),name,199))
        body = build_document(self.catalog, BASE, SAMPLE)["content"]
        self.assertIn("Whey WPC 1kg", body)
        self.assertIn("Whey Isolate 750g", body)
        self.assertNotIn("Daily Whey Protein +Collagen", body)
        self.assertNotIn("Whey Protein with Creatine", body)
        self.assertNotIn("Whey Protein Kolagen", body)
        self.assertIn("směsi s kolagenem, kreatinem nebo elektrolyty", body)

    def test_type_labels(self):
        self.assertIn("izolát",kind_label("Whey WPI").lower())
        self.assertIn("koncentrát",kind_label("Whey WPC").lower())
    def test_milk_allergy_warning_is_visible_before_any_purchase_link(self):
        class WarningParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.details_depth = 0
                self.purchase_seen = False
                self.warnings = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "details":
                    self.details_depth += 1
                if tag == "a" and "sponsored" in attrs.get("rel", "").split():
                    self.purchase_seen = True
                if attrs.get("id") == "xfit-milk-allergy":
                    self.warnings.append((tag, self.details_depth, self.purchase_seen))

            def handle_endtag(self, tag):
                if tag == "details":
                    self.details_depth -= 1

        body = build_document(self.catalog, BASE, SAMPLE)["content"]
        parser = WarningParser()
        parser.feed(body)
        self.assertEqual(parser.warnings, [("p", 0, False)])
        self.assertTrue(parser.purchase_seen)
        warning = body.split('id="xfit-milk-allergy">', 1)[1].split('</p>', 1)[0]
        self.assertIn("Při alergii na mléčnou bílkovinu", warning)
        self.assertIn("izolát není zárukou absence mléčných alergenů", warning)
        self.assertEqual(body.count("Syrovátka pochází z mléka."), 1)

    def test_purchase_links_identify_product_and_new_tab(self):
        # Synthetic title checks attribute escaping as well as link context.
        self.catalog["products"][0]["title"] = 'Whey WPC "Natural" & kakao 1kg'
        links = []
        disclosures = {}

        class Links(HTMLParser):
            disclosure_id = None

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "a" and "sponsored" in attrs.get("rel", "").split():
                    links.append(attrs)
                if tag == "small" and "id" in attrs:
                    self.disclosure_id = attrs["id"]
                    disclosures[self.disclosure_id] = ""

            def handle_data(self, data):
                if self.disclosure_id is not None:
                    disclosures[self.disclosure_id] += data

            def handle_endtag(self, tag):
                if tag == "small":
                    self.disclosure_id = None

        body = build_document(self.catalog, BASE, SAMPLE)["content"]
        Links().feed(body)
        products = self.catalog["products"][:3]
        hero = [link for link in links if link.get("data-xfit-cta") == "quick-pick"]
        cards = [link for link in links if link.get("data-xfit-cta") != "quick-pick"]
        self.assertEqual(len(cards), len(products))
        self.assertIn(len(hero), (1, 2))
        self.assertTrue(all(link["href"] in {card["href"] for card in cards}
                            for link in hero))
        self.assertEqual(len({link["aria-label"] for link in links}), len(products))
        by_variant = {product["id"]: product for product in products}
        for link in links:
            variant = parse_qs(urlsplit(link["href"]).query)["variant"][0]
            self.assertEqual(link["aria-label"],
                "Ověřit cenu a dostupnost produktu "
                + by_variant[variant]["title"] + " na NaMaximum.cz (nová karta)")
            self.assertEqual(link["target"], "_blank")
            self.assertIn("noopener", link["rel"].split())
        self.assertEqual(body.count(
            '>Ověřit cenu a dostupnost</a>'), len(links))
        self.assertEqual(body.count('NaMaximum.cz · nová karta</small>'), len(products))
        disclosure_ids = [card["aria-describedby"] for card in cards]
        self.assertEqual(len(set(disclosure_ids)), len(cards))
        for disclosure_id in disclosure_ids:
            self.assertIn("Xfit.cz může získat provizi", disclosures[disclosure_id])
    def test_prices_preserve_cents_and_explain_rank(self):
        # Synthetic prices: both unit prices previously displayed as 70 Kč.
        self.catalog["products"] = [
            offer(21,"Whey WPC 1kg",695.40),
            offer(22,"Whey WPC 500g",347.55),
            offer(23,"Whey Isolate 750g",1100),
        ]
        body=build_document(self.catalog,BASE,SAMPLE)["content"]
        self.assertIn("Cena: 347,55 Kč",body)
        self.assertIn("Cena: 695,40 Kč",body)
        self.assertIn("Cena: 1\u00a0100,00 Kč",body)
        self.assertIn("Cena za 100 g prášku: 69,51 Kč",body)
        self.assertIn("Cena za 100 g prášku: 69,54 Kč",body)
        self.assertIn("Cena za 100 g prášku: 146,67 Kč",body)
        self.assertLess(body.index("Cena: 347,55 Kč"),body.index("Cena: 695,40 Kč"))
    def test_price_priority_links_resolve_to_two_valid_product_cards(self):
        from html.parser import HTMLParser
        class PickParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids = set()
                self.priorities = []
            def handle_starttag(self, tag, attrs):
                values = dict(attrs)
                if tag == "article" and values.get("id"):
                    self.ids.add(values["id"])
                if tag == "a" and values.get("href","").startswith("#xfit-offer-"):
                    self.priorities.append(values["href"][1:])
        rendered = build_document(self.catalog,BASE,SAMPLE)["content"]
        parser = PickParser()
        parser.feed(rendered)
        self.assertGreaterEqual(len(parser.priorities),2)
        self.assertIn('id="xfit-vyber-podle-rozpoctu"',rendered)
        self.assertIn("Kolik chcete maximálně utratit?",rendered)
        self.assertIn("v tomto přehledu",rendered)
        self.assertTrue(all(anchor in parser.ids for anchor in parser.priorities))
        self.assertIn("Nejnižší výdaj při nákupu",rendered)
        self.assertIn("Nejnižší cena za 100 g prášku",rendered)
        self.assertIn("pokud doplněk nepotřebujete",rendered)
        self.assertNotIn("nejlevnější na trhu",rendered)

    def test_unchanged_wp_post_requires_public_source_freshness(self):
        from unittest.mock import patch
        from scripts.xfit_whey_guide import deploy
        from scripts.wp_publish import MARKER
        doc = build_document(self.catalog, BASE, SAMPLE)
        post = {"id":25456,"slug":doc["slug"],"status":"publish",
                "content":{"raw":MARKER+"\n"+doc["content"]},
                "link":"https://xfit.cz/xfit-os-syrovatkovy-protein-porovnani/"}
        with patch("scripts.xfit_whey_guide.normalized_base",return_value="https://xfit.cz"), \
             patch("scripts.xfit_whey_guide.wp_request",return_value=[post]), \
             patch("scripts.xfit_whey_guide.verify_public",return_value=True) as public, \
             patch("scripts.xfit_whey_guide.publish") as writer:
            result = deploy(doc)
        self.assertEqual(result["state"],"unchanged_public_verified")
        public.assert_called_once_with(post["link"],doc["title"],MARKER+"\n"+doc["content"])
        writer.assert_not_called()

    def test_stale_whey_public_html_does_not_rewrite_or_claim_success(self):
        from unittest.mock import patch
        from scripts.xfit_whey_guide import deploy
        from scripts.wp_publish import MARKER
        doc = build_document(self.catalog, BASE, SAMPLE)
        post = {"id":25456,"slug":doc["slug"],"status":"publish",
                "content":{"raw":MARKER+"\n"+doc["content"]},
                "link":"https://xfit.cz/xfit-os-syrovatkovy-protein-porovnani/"}
        with patch("scripts.xfit_whey_guide.normalized_base",return_value="https://xfit.cz"), \
             patch("scripts.xfit_whey_guide.wp_request",return_value=[post]), \
             patch("scripts.xfit_whey_guide.verify_public",side_effect=PublishError("cached older version")), \
             patch("scripts.xfit_whey_guide.publish") as writer:
            with self.assertRaisesRegex(PublishError,"cached older version"):
                deploy(doc)
        writer.assert_not_called()

    def test_full_feed_cheapest_small_whey_pack_survives_unit_top_150(self):
        products=[]
        for i in range(150):
            ident=5000+i
            one=offer(ident,f"Whey WPC family {i} 2kg",1000)
            one["source_url"]=f"https://www.namaximum.cz/p/whey-family-{i}?variant={ident}"
            products.append(one)
        entry=offer(5999,"Whey WPC starter 500g",300)
        entry["source_url"]="https://www.namaximum.cz/p/whey-starter?variant=5999"
        products.append(entry)
        catalog={"merchant":"namaximum.cz","merchant_match":True,
                 "products":products}
        body=build_document(catalog,BASE,SAMPLE)["content"]
        self.assertIn("Whey WPC starter 500g",body)
        self.assertIn("300,00 Kč",body)
        self.assertIn("Nejnižší výdaj při nákupu",body)
        self.assertEqual(body.count('class="xfit-product-card"'),6)
        self.assertNotIn("Whey gainer",body)

    def test_cheaper_flavor_beats_pricier_natural_whey_variant(self):
        first=offer(821,"Whey WPC Apple 1kg",699)
        natural=offer(822,"Whey WPC Natural 1kg",799)
        distinct=offer(823,"Whey Isolate 750g",1099)
        distinct["source_url"]="https://www.namaximum.cz/p/isolate?variant=823"
        catalog={"merchant":"namaximum.cz","merchant_match":True,
                 "products":[first,natural,distinct]}
        body=build_document(catalog,BASE,SAMPLE)["content"]
        self.assertIn("Whey WPC Apple 1kg",body)
        self.assertNotIn("Whey WPC Natural 1kg",body)
        self.assertIn("699,00 Kč",body)
        self.assertEqual(body.count('class="xfit-product-card"'),2)

    def test_same_price_natural_whey_is_preferred_over_earlier_flavor(self):
        first=offer(831,"Whey WPC Apple 1kg",699)
        natural=offer(832,"Whey WPC Natural 1kg",699)
        distinct=offer(833,"Whey Isolate 750g",1099)
        distinct["source_url"]="https://www.namaximum.cz/p/isolate?variant=833"
        catalog={"merchant":"namaximum.cz","merchant_match":True,
                 "products":[first,natural,distinct]}
        body=build_document(catalog,BASE,SAMPLE)["content"]
        self.assertIn("Whey WPC Natural 1kg",body)
        self.assertNotIn("Whey WPC Apple 1kg",body)

    def test_insufficient_catalog(self):
        with self.assertRaises(PublishError):
            build_document({"merchant":"namaximum.cz","merchant_match":True,"products":[]},BASE,SAMPLE)
