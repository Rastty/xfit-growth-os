import unittest
from scripts.xfit_beginner_tea_hub import V2_NAV, ORIGINAL_NAV, NEW_NAV, TEA_URL, ROUTES, revised, public_complete
from scripts.wp_publish import PublishError, editorial_links
from collections import Counter

class TeaHubTests(unittest.TestCase):
    def test_exact_prior_source_and_new_path(self):
        before="<p>Original.</p>\n"+V2_NAV+ORIGINAL_NAV+"<h2>Other material</h2>"
        after=revised(before)
        self.assertEqual(after.replace(NEW_NAV,ORIGINAL_NAV,1),before)
        self.assertTrue(public_complete(after))
        self.assertEqual(revised(after),after)
        self.assertEqual(tuple(editorial_links(NEW_NAV)),ROUTES)
        self.assertEqual(Counter(editorial_links(after)),Counter(editorial_links(before))+Counter([TEA_URL]))
        self.assertIn('class="google-anno-skip"',NEW_NAV)
        with self.assertRaises(PublishError):
            revised(before.replace("Fitness jídlo, snídaně a svačiny","Changed"))
