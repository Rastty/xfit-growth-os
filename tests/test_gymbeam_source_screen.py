import unittest
import json
from unittest.mock import patch
from scripts.xfit_gymbeam_source_screen import CONTRACT, source_url, profile, main
from test_multishop_readiness import gtin


def item(pid="a-1", code=None, host="gymbeam.cz", price="129.90", brand="Example Brand", currency="CZK"):
    if code is None:
        code = gtin("859123456789")
    return f"<SHOPITEM><ITEM_ID>{pid}</ITEM_ID><PRODUCTNAME>Example Product</PRODUCTNAME><URL>https://{host}/example.html</URL><PRICE_VAT>{price}</PRICE_VAT><CURRENCY>{currency}</CURRENCY><EAN>{code}</EAN><MANUFACTURER>{brand}</MANUFACTURER></SHOPITEM>"


def feed(*rows):
    return ("<SHOP>"+"".join(rows)+"</SHOP>").encode()


class GymbeamSourceTests(unittest.TestCase):
    def test_requires_explicit_approval_host_and_https(self):
        url="https://feed.example.org/path?token=private"
        self.assertEqual(source_url(url,"feed.example.org",CONTRACT),url)
        for bad, host, contract in (
            (url,"feed.example.org",""),(url,"other.example.org",CONTRACT),
            ("http://feed.example.org/path","feed.example.org",CONTRACT),
            ("https://user@feed.example.org/path","feed.example.org",CONTRACT),
            ("https://127.0.0.1/path","127.0.0.1",CONTRACT),
            ("https://feed.example.org:8080/path","feed.example.org",CONTRACT)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                source_url(bad,host,contract)

    def test_reports_aggregate_only_and_excludes_ambiguity(self):
        code=gtin("859123456789")
        other=gtin("859123456788")
        distinct=gtin("859123456787")
        out=profile(feed(item(),item("b-2","0"+code),item("c-3",other,price="20",currency="EUR"),
                         item("d-4",distinct),item("e-5",host="other.example.org")))
        counts=out["counts"]
        self.assertEqual(counts["source_rows"],5)
        self.assertEqual(counts["merchant_url_and_id_rows"],4)
        self.assertEqual(counts["valid_vat_price_rows"],3)
        self.assertEqual(counts["ambiguous_identity_rows"],2)
        self.assertEqual(counts["unique_gtin_brand_price_screen"],1)
        self.assertFalse(out["price_comparison_publish_ready"])
        self.assertEqual(out["cross_merchant_matches"],"UNKNOWN")
        self.assertEqual(out["wordpress_writes"],0)
        encoded=json.dumps(out)
        for value in (code,"Example Brand","a-1","example.html","129.90"):
            self.assertNotIn(value,encoded)

    def test_reject_unreviewed_schema_and_unsafe_xml(self):
        for raw in (b"<rss></rss>",b"<SHOP><ITEM/></SHOP>",b"<SHOP></SHOP>",
                    b"<!DOCTYPE SHOP [<!ENTITY x 'test'>]><SHOP/>",
                    feed(item(host="other.example.org"))):
            with self.assertRaises(ValueError):
                profile(raw)
        out=profile(feed(item().replace("</CURRENCY>","</CURRENCY><CURRENCY>EUR</CURRENCY>")))
        self.assertEqual(out["counts"]["valid_vat_price_rows"],0)

    def test_disabled_never_fetches(self):
        with patch.dict("os.environ",{"XFIT_GYMBEAM_FEED_ENABLED":"false"},clear=True), patch("scripts.xfit_gymbeam_source_screen.fetch") as fetch:
            main()
            fetch.assert_not_called()
