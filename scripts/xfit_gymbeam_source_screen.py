"""Read-only intake screen for an explicitly approved Czech GymBeam Heureka XML.

No cross-shop join, no affiliate click, no WordPress access or publication.
Never expose product rows, tracking parameters, feed URL or raw identifiers.
A different feed format requires a reviewed adapter, not schema guessing.
"""
from collections import Counter
import ipaddress
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from xml.etree import ElementTree as ET

from scripts.xfit_feed_ingest import MAX_BYTES, MAX_ITEMS, BLOCK_TERMS, local
from scripts.xfit_multishop_readiness import valid_gtin, explicit_brand
from scripts.xfit_public_feed_parity import _cents

CONTRACT = "HEUREKA_CZK_VAT_APPROVED"
REPORT = Path("reports/xfit-gymbeam-source-screen.json")
PRODUCT_HOSTS = {"gymbeam.cz", "www.gymbeam.cz"}


def verified_https(url, hosts):
    try:
        p = urlsplit(url)
        return (p.scheme == "https" and p.hostname in hosts and p.port in (None, 443)
                and p.username is None and p.password is None and not p.fragment
                and p.path.startswith("/") and len(url) <= 8192
                and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url))
    except (ValueError, TypeError):
        return False


def source_url(url, host, contract):
    if contract != CONTRACT:
        raise ValueError("APPROVED_CONTRACT_REQUIRED")
    if not isinstance(host, str) or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{1,250})[a-z0-9]", host):
        raise ValueError("APPROVED_FEED_HOST_REQUIRED")
    if "." not in host or ".." in host or host.endswith((".localhost", ".local", ".internal", ".invalid", ".test")):
        raise ValueError("APPROVED_PUBLIC_FEED_HOST_REQUIRED")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("APPROVED_PUBLIC_FEED_HOST_REQUIRED")
    if not isinstance(url, str) or not verified_https(url, {host}):
        raise ValueError("FEED_URL_OUTSIDE_APPROVED_HOST")
    return url


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("FEED_REDIRECT_REQUIRES_REVIEW")


def fetch(url, host, contract):
    approved = source_url(url, host, contract)
    req = Request(approved, headers={"User-Agent": "XfitGrowthOS-ApprovedFeedScreen/1.0"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=35) as response:
            if response.geturl() != approved:
                raise ValueError("Unexpected final feed URL")
            length = response.headers.get("Content-Length")
            if length and int(length) > MAX_BYTES:
                raise ValueError("Feed too large")
            data = response.read(MAX_BYTES + 1)
    except Exception as exc:
        # Never log exception strings containing private feed URLs.
        raise ValueError("FEED_FETCH_FAILED_" + type(exc).__name__) from None
    if len(data) > MAX_BYTES:
        raise ValueError("FEED_TOO_LARGE")
    return data


def single(item, name):
    fields = [child for child in item if local(child.tag) == name]
    if len(fields) != 1 or len(fields[0]) or fields[0].text is None:
        return ""
    return fields[0].text.strip()


def profile(data):
    if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_BYTES:
        raise ValueError("INVALID_FEED_SIZE")
    # UTF-8 only; reject DTD/entity declarations anywhere, including after padding.
    decoded = data.decode("utf-8-sig")
    if "\x00" in decoded or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", decoded, re.I):
        raise ValueError("UNSUPPORTED_XML_DECLARATION")
    root = ET.fromstring(decoded)
    if local(root.tag) != "SHOP":
        raise ValueError("UNREVIEWED_FEED_FORMAT")
    items = list(root)
    if not 1 <= len(items) <= MAX_ITEMS or any(local(item.tag) != "SHOPITEM" for item in items):
        raise ValueError("UNREVIEWED_FEED_STRUCTURE")
    counts = Counter()
    codes, ids = Counter(), Counter()
    records = []
    for item in items:
        counts["source_rows"] += 1
        title = single(item, "PRODUCTNAME") or single(item, "PRODUCT")
        category = single(item, "CATEGORYTEXT")
        if BLOCK_TERMS.search(title + " " + category):
            counts["restricted_rows_excluded"] += 1
            continue
        pid = single(item, "ITEM_ID")
        url = single(item, "URL")
        if not title or not pid or len(pid) > 160 or not verified_https(url, PRODUCT_HOSTS) or urlsplit(url).path == "/":
            counts["unverified_product_identity"] += 1
            continue
        # The approved Czech VAT contract is prerequisite; explicit foreign
        # currency markers invalidate a row even if a number parses.
        currency_fields = [child for child in item if local(child.tag) == "CURRENCY"]
        currency = single(item, "CURRENCY")
        price = _cents(single(item, "PRICE_VAT"))
        price_ok = price is not None and price <= 100000000 and (not currency_fields or (len(currency_fields) == 1 and currency == "CZK"))
        code = single(item, "EAN")
        brand = explicit_brand(single(item, "MANUFACTURER"))
        valid = valid_gtin(code)
        counts["merchant_url_and_id_rows"] += 1
        counts["valid_vat_price_rows"] += int(price_ok)
        counts["checksum_valid_gtin_rows"] += int(valid)
        counts["explicit_brand_rows"] += int(brand)
        ids[pid] += 1
        if valid:
            codes[code.zfill(14)] += 1
        records.append((pid, code if valid else "", brand, price_ok))
    if not records:
        raise ValueError("NO_VERIFIED_MERCHANT_ROWS")
    for pid, code, brand, price_ok in records:
        ambiguous = ids[pid] != 1 or (bool(code) and codes[code.zfill(14)] != 1)
        counts["ambiguous_identity_rows"] += int(ambiguous)
        counts["unique_gtin_brand_price_screen"] += int(bool(code) and brand and price_ok and not ambiguous)
    return {
        "state": "GYMBEAM_SOURCE_SCREEN_ONLY",
        "merchant": "gymbeam.cz",
        "counts": dict(sorted(counts.items())),
        "actual_stock_verified": False,
        "merchant_gtin_assignment_verified": False,
        "cross_merchant_matches": "UNKNOWN",
        "affiliate_deeplinks_verified": False,
        "commission_attribution": "UNKNOWN",
        "price_comparison_publish_ready": False,
        "wordpress_writes": 0,
        "affiliate_click_requests": 0,
        "raw_identifiers_logged": 0,
    }


def main():
    if os.environ.get("XFIT_GYMBEAM_FEED_ENABLED") != "true":
        print(json.dumps({"state": "GYMBEAM_NOT_ENABLED", "feed_requests": 0, "wordpress_writes": 0}))
        return
    try:
        data = fetch(os.environ.get("XFIT_GYMBEAM_FEED_URL", ""),
                     os.environ.get("XFIT_GYMBEAM_FEED_HOST", ""),
                     os.environ.get("XFIT_GYMBEAM_FEED_CONTRACT", ""))
        report = profile(data)
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
    except (ValueError, OSError, ET.ParseError, TypeError) as exc:
        # No raw XML, URL or untrusted parser messages in public logs.
        print("GYMBEAM_SOURCE_SCREEN_BLOCKED: " + type(exc).__name__)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
