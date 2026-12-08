import unittest
from scripts.xfit_beginner_cocktail_discovery_hub import ORIGINAL_NAV, NEW_NAV, V2_NAV, LABELS, revised, public_complete, COCKTAIL_URL, COCKTAIL_CARD, COCKTAIL_MARKER
from scripts.wp_publish import editorial_links, PublishError

class CocktailDiscoveryHubTests(unittest.TestCase):
    def test_exact_migration_and_link_order(self):
        old="<p>Untouched introduction.</p>"+V2_NAV+ORIGINAL_NAV+"<p>Untouched conclusion.</p>"
        new=revised(old)
        self.assertEqual(new.replace(NEW_NAV,ORIGINAL_NAV,1),old)
        self.assertEqual([u for u in editorial_links(new) if u!=COCKTAIL_URL],editorial_links(old))
        self.assertEqual(new.count(COCKTAIL_MARKER),1)
        self.assertTrue(public_complete(new))
        self.assertEqual(revised(new),new)
        for before,after in LABELS:
            self.assertEqual(new.count(after),1)
            with self.assertRaises(PublishError):
                revised(old.replace(before,"Different text"))
        with self.assertRaises(PublishError):
            revised(new.replace(COCKTAIL_CARD,COCKTAIL_CARD*2))
        with self.assertRaises(PublishError):
            revised(old+'<a href="'+COCKTAIL_URL+'">Existing link</a>')
