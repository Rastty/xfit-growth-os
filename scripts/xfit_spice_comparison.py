"""Catalog-bound culinary spices; distinct species, forms and exact pack costs."""
import argparse
import html
import json
import os
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlsplit, urlencode
from scripts.xfit_select import folded, MAX_FULL_CATALOG_SCAN, mass_grams
from scripts.xfit_feed_ingest import catalog_identity_matches_url
from scripts.xfit_creatine_guide import build_tracked_url, safe_image
from scripts.xfit_catalog_retrieval import verified_catalog_fetch_time, catalog_retrieval_notice
from scripts.xfit_budget_choices import money
from scripts.xfit_availability import delivery_state, delivery_note
from scripts.xfit_editorial_gate import check_document
from scripts.wp_publish import (
    MARKER, PublishError, normalized_base, wp_request, validate_document,
    publish, verify_public, editorial_links, article_visible,
)

SLUG = "xfit-os-koreni-na-vareni-porovnani"
URL = "https://xfit.cz/" + SLUG + "/"
CATALOG = Path("reports/private-greenmedical-catalog.json")
PREPARED = Path("reports/private-spice-comparison.json")
GROUPS = {
    "pepper_whole": "Černý pepř celý",
    "pepper_ground": "Černý pepř mletý",
    "garlic": "Sušený česnek",
    "paprika_sweet": "Sladká paprika",
    "paprika_smoked": "Uzená paprika",
    "paprika_hot": "Pálivá paprika",
    "cinnamon_ceylon": "Cejlonská skořice",
    "turmeric": "Kurkuma mletá",
    "ginger": "Zázvor mletý",
    "oregano": "Oregano",
    "basil": "Bazalka",
    "caraway": "Kmín",
    "cumin": "Římský kmín",
    "coriander": "Koriandr",
}
PRICE_LIMIT = Decimal("1500")

def spice_kind(row):
    title = folded(row.get("title") or "")
    category = folded(row.get("category") or "")
    if category.strip() != "koreni":
        return None
    if re.search(r"\b(?:extrakt\w*|extract\w*|kapsl\w*|tablet\w*|tobolk\w*|kurkumin\w*|piperin\w*|olej\w*|oil|smes\w*|mix|blend|set|balicek|multipack|vzorek|sample|kandovan\w*|cukr\w*|slazen\w*|solen\w*|aroma\w*|caj\w*|cernusk\w*|cerny kmin|\d+\s*ks)\b", title):
        return None
    if re.search(r"\bpaprik\w*\b", title) and sum(bool(re.search(p,title)) for p in (r"\bsladk\w*\b",r"\buzen\w*\b",r"\bpaliv\w*\b")) > 1:
        return None
    patterns = {
        "pepper_whole": r"\b(?:cerny pepr cely|black pepper whole)\b",
        "pepper_ground": r"\b(?:cerny pepr mlety|ground black pepper)\b",
        "garlic": r"\b(?:suseny cesnek mlety|mlety suseny cesnek|cesnekovy prasek|garlic powder)\b",
        "paprika_sweet": r"\b(?:sladk\w* paprik\w*|paprik\w* sladk\w*)\b",
        "paprika_smoked": r"\b(?:uzen\w* paprik\w*|paprik\w* uzen\w*)\b",
        "paprika_hot": r"\b(?:paliv\w* paprik\w*|paprik\w* paliv\w*)\b",
        "cinnamon_ceylon": r"\b(?:cejlonsk\w* skoric\w*|ceylon cinnamon)\b",
        "turmeric": r"\b(?:kurkum\w* mlet\w*|mlet\w* kurkum\w*|ground turmeric)\b",
        "ginger": r"\b(?:zazvor\w* mlet\w*|mlet\w* zazvor\w*|ground ginger)\b",
        "oregano": r"\boregano\b",
        "basil": r"\bbazalk\w*\b",
        "caraway": r"\bkmin\b",
        "cumin": r"\brimsk\w* kmin\b",
        "coriander": r"\bkoriandr\w*\b",
    }
    kinds = [key for key, pattern in patterns.items() if re.search(pattern,title)]
    if "cumin" in kinds and "caraway" in kinds:
        kinds.remove("caraway")
    return kinds[0] if len(kinds)==1 else None


def shortlist(catalog, base, sample):
    if catalog.get("merchant") != "namaximum.cz" or catalog.get("merchant_match") is not True:
        raise PublishError("Spice comparison requires verified merchant")
    items = catalog.get("products")
    if not isinstance(items, list) or len(items) > MAX_FULL_CATALOG_SCAN:
        raise PublishError("Unexpected catalog inventory")
    # Resolve duplicate identities before applying price or availability limits.
    # Contradictory variants cannot be silently promoted as the cheapest deal.
    records, identities = [], defaultdict(list)
    for row in items:
        kind = spice_kind(row)
        mass = mass_grams(row.get("title"))
        if not kind or mass is None or not 10 <= mass <= 2000:
            continue
        pid, url, ean = row.get("id"), row.get("source_url"), row.get("ean") or ""
        if row.get("merchant") != "NaMaximum.cz" or not isinstance(url, str):
            continue
        try:
            if not catalog_identity_matches_url(pid, url):
                continue
            affiliate = build_tracked_url(url, base, sample)
            if isinstance(row.get("price_czk"), bool):
                continue
            price = Decimal(str(row["price_czk"]))
            if not price.is_finite() or not 0 < price <= 1000000 or price != price.quantize(Decimal("0.01")):
                continue
        except (ValueError, PublishError, InvalidOperation, KeyError, TypeError):
            continue
        state = delivery_state(row)
        candidate = {"id": pid, "title": row["title"], "source_url": url,
                     "ean": ean, "price": price, "kind": kind, "mass": mass,
                     "unit_price": (price * 100 / mass).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                     "affiliate_url": affiliate,
                     "image": safe_image(row.get("image_url") or ""), "availability_state": state}
        for field in ("id", "ean", "source_url"):
            if candidate[field]:
                identities[(field, candidate[field])].append(len(records))
        records.append(candidate)
    bad = set()
    for indices in identities.values():
        signatures = {(records[i]["id"], records[i]["ean"], records[i]["source_url"],
                       records[i]["price"], records[i]["title"], records[i]["kind"],
                       records[i]["availability_state"], records[i]["mass"]) for i in indices}
        if len(signatures) > 1:
            bad.update(indices)
    grouped = {kind: {} for kind in GROUPS}
    for i, row in enumerate(records):
        if i in bad or row["price"] > PRICE_LIMIT or row["availability_state"] not in (
                "feed_stocked", "up_to_week", "unknown"):
            continue
        family = (urlsplit(row["source_url"]).path.rstrip("/"), row["mass"])
        prior = grouped[row["kind"]].get(family)
        if prior is None or (row["unit_price"], row["price"], row["id"]) < (prior["unit_price"], prior["price"], prior["id"]):
            grouped[row["kind"]][family] = row
    return {kind: sorted(rows.values(), key=lambda r: (r["unit_price"], r["price"], r["title"], r["id"]))
            for kind, rows in grouped.items()}


def category_nav(groups):
    """Show price minima only for the offers visitors can actually see."""
    tiles = []
    for kind, heading in GROUPS.items():
        rows = groups[kind][:3]
        if not rows:
            continue
        pack = min(row["price"] for row in rows)
        portion = min((row["price"] * 2 / row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for row in rows)
        unit = min(row["unit_price"] for row in rows)
        count = len(rows)
        count_label = "1 nabídka" if count == 1 else str(count) + " nabídky"
        tiles.append(
            '<a data-xfit-spice-kind="' + kind + '" data-google-vignette="false" href="#xfit-spice-compare-' + kind + '" '
            'style="display:block;box-sizing:border-box;min-width:0;min-height:132px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.45;">'
            '<strong style="display:block;color:#115e59;">' + heading + '</strong>'
            '<span style="display:block;margin:4px 0;font-size:.9em;">Balení od <strong data-xfit-pack-min="true">' + money(pack) + '</strong></span>'
            '<span style="display:block;font-size:.9em;">100 g od <strong data-xfit-unit-min="true">' + money(unit) + '</strong></span>'
            '<span style="display:block;color:#115e59;">2 g od <strong data-xfit-portion-min="true">' + money(portion) + '</strong></span>'
            '<span style="display:block;margin-top:6px;font-size:.85em;">' + count_label + ' <span aria-hidden="true">→</span></span></a>'
        )
    return ('<nav id="xfit-spice-nav" class="google-anno-skip" aria-label="Druhy koření" style="box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
            '<p style="margin:0 0 8px;"><strong>Vyberte druh koření a porovnejte ceny</strong></p>'
            '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:8px;max-width:100%;">' + ''.join(tiles) + '</div>'
            '<p style="margin:10px 0 0;font-size:.9em;">Minima platí pro zobrazené nabídky, nemusí patřit stejnému výrobku. Model 2 g je cenový přepočet, nikoli doporučené množství do receptu. Ceny bez dopravy; skutečný sklad neověřen.</p></nav>')


MODEL_PURCHASE_GRAMS = 50

def whole_pack_cost(row):
    packs = (MODEL_PURCHASE_GRAMS + row["mass"] - 1) // row["mass"]
    return packs, row["price"] * packs, packs * row["mass"] - MODEL_PURCHASE_GRAMS


def group_overview(rows, kind, start):
    """Compare exactly the selected packages; distinguish upfront and unit price."""
    minimum = min(row["price"] for row in rows)
    tiles = []
    for index, row in enumerate(rows, start):
        title = html.escape(row["title"])
        packs, checkout, remaining = whole_pack_cost(row)
        badge = (" · nejnižší cena balení ve výběru" if row["price"] == minimum else "")
        tiles.append(
            '<a data-xfit-spice-compare="' + str(index) + '" data-google-vignette="false" href="#xfit-spice-offer-' + str(index) +
            '" style="display:block;box-sizing:border-box;min-width:0;min-height:110px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong data-xfit-compare-title style="display:block;color:#115e59;">' + title + '</strong>'
            '<span data-xfit-compare-pack style="display:block;margin:4px 0;font-size:.9em;">' + str(row["mass"]) + ' g · ' + money(row["price"]) + ' za balení' + badge + '</span>'
            '<strong data-xfit-compare-unit style="display:block;font-size:1.2em;color:#115e59;">' + money(row["unit_price"]) + ' / 100 g výrobku</strong>'
            '<span data-xfit-compare-portion style="display:block;margin:4px 0;font-size:.9em;">2 g: '+money((row["price"]*2/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+'</span>'
            '<span data-xfit-compare-month style="display:block;font-size:.85em;">10 × 2 g: '+money((row["price"]*20/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (spotřebované množství)</span>'
            '<span data-xfit-spice-checkout style="display:block;font-size:.9em;font-weight:700;">Nákup alespoň 50 g: '+money(checkout)+'</span>'
            '<span data-xfit-spice-packs style="display:block;font-size:.85em;">Balení: '+str(packs)+' · zůstane '+str(remaining)+' g</span>'
            '<span style="display:block;font-size:.85em;color:#33453e;margin-top:4px;">Detail varianty <span aria-hidden="true">→</span></span></a>'
        )
    winner = min(range(len(rows)), key=lambda i: (whole_pack_cost(rows[i])[1], rows[i]["price"], i))
    best = rows[winner]
    return (
        '<section id="xfit-spice-compare-' + kind + '" class="google-anno-skip" aria-label="Rychlé cenové porovnání" style="scroll-margin-top:100px;box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
        '<p style="margin:0 0 8px;"><strong>' + str(len(rows)) + ' vybraných nabídek · od ' + money(rows[0]["unit_price"]) + ' za 100 g</strong></p>'
        '<p style="margin:0 0 12px;font-size:.9em;">' + GROUPS[kind] + ': model 10 × 2 g je cena spotřeby. Samostatný model nákupu alespoň 50 g počítá celá balení stejné varianty; nejde o doporučenou spotřebu. Bez dopravy.</p>'
        '<p data-xfit-spice-best-checkout style="padding:10px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><strong>Nejnižší útrata za alespoň 50 g v této skupině:</strong> <a data-google-vignette="false" href="#xfit-spice-offer-'+str(start+winner)+'">'+html.escape(best["title"])+'</a> · <strong data-xfit-spice-checkout-min>'+money(whole_pack_cost(best)[1])+'</strong>. Jen mezi zobrazenými variantami.</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;max-width:100%;box-sizing:border-box;">' + ''.join(tiles) + '</div></section>'
    )


def build_document(catalog, base, sample):
    from scripts.xfit_spice_editorial import INTRO, EDITORIAL
    groups=shortlist(catalog,base,sample)
    if sum(bool(rows) for rows in groups.values()) < 2:
        raise PublishError("Need at least two distinct culinary spice kinds with exact mass")
    parts=[INTRO,catalog_retrieval_notice(catalog),category_nav(groups)]
    n=0
    for kind,heading in GROUPS.items():
        if not groups[kind]:
            continue
        parts += ['<h2 id="xfit-spice-'+kind+'">'+heading+' – katalogové nabídky</h2>',
                  '<p>Porovnejte formu, hmotnost balení a etiketu. Cena není žebříček chuti.</p>']
        selected = groups[kind][:3]
        parts += [group_overview(selected, kind, n+1), '<div class="xfit-spice-card-grid google-anno-skip" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;max-width:100%;box-sizing:border-box;">']
        for item in selected:
            n+=1
            title=html.escape(item["title"])
            attr=html.escape(item["title"],quote=True)
            pic=('<p><img src="'+html.escape(item["image"],quote=True)+'" alt="'+attr+'" loading="lazy" width="120" height="120" style="display:block;margin:0 auto;width:120px;height:120px;max-width:100%;object-fit:contain;" /></p>' if item["image"] else "")
            parts.append('<article class="xfit-product-card" id="xfit-spice-offer-'+str(n)+'" style="display:flex;flex-direction:column;min-width:0;box-sizing:border-box;scroll-margin-top:100px;border:1px solid #b9d1c8;border-radius:12px;padding:12px;margin:0;background:#fff;color:#172d26;overflow-wrap:anywhere;">'
                '<h3 style="font-size:1.05rem;line-height:1.35;margin:0 0 8px;color:#172d26;">'+title+'</h3>'+pic+
                '<p><strong style="font-size:1.25em;color:#115e59;">'+money(item["price"])+'</strong> za balení '+str(item["mass"])+' g.</p>'
                '<p><strong>'+money(item["unit_price"])+'</strong> za 100 g výrobku. Model 2 g: '+money((item["price"]*2/item["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (pouhý cenový model).</p>'
                '<p>'+delivery_note(item)+'</p>'
                '<p><small>Partnerský odkaz · Xfit.cz může získat provizi · NaMaximum.cz · nová karta.</small></p>'
                '<p style="margin:auto 0 0;padding-top:8px;"><a href="'+html.escape(item["affiliate_url"],quote=True)+'" rel="sponsored nofollow noopener noreferrer" target="_blank" aria-label="Ověřit cenu a etiketu: '+attr+' (nová karta)" style="display:block;min-height:44px;box-sizing:border-box;padding:12px 10px;text-align:center;line-height:1.4;text-decoration:none;background-color:#116a70;color:#ffffff;border-radius:8px;font-weight:700;">Ověřit cenu a etiketu</a></p></article>')
        parts.append('</div><p><a data-google-vignette="false" href="#xfit-spice-compare-'+kind+'" style="display:inline-block;padding:12px 0;">Zpět na cenový přehled</a> · <a data-google-vignette="false" href="#xfit-spice-nav" style="display:inline-block;padding:12px 0;">Vybrat jiný druh</a></p>')
    parts.append(EDITORIAL)
    doc={"slug":SLUG,"title":"Koření na vaření: výběr podle jídla, srovnání cen a velikosti balení",
         "excerpt":"Jak vybrat koření na kuře, zeleninu, rýži i kaši, spočítat cenu receptu a vyhnout se zbytečně velkým balením. Skutečné katalogové nabídky.",
         "content":"\n".join(parts)}
    if check_document(doc,commercial=True)["word_count"] < 1800:
        raise PublishError("Spice guide must contain at least 1800 words")
    return doc

def prepare():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    base, sample = os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"]
    # Aggregate only; do not emit source rows, merchant URLs or campaign data.
    from collections import Counter
    coverage = Counter()
    for row in catalog["products"]:
        if folded(row.get("category") or "").strip() == "koreni":
            category = folded(row.get("category") or "")
            kind = spice_kind(row)
            mass = mass_grams(row.get("title"))
            coverage[(category, kind or "excluded", "mass_eligible" if mass is not None and 10 <= mass <= 2000 else "mass_excluded")] += 1
    print(json.dumps({"state": "SPICE_CATEGORY_SCREEN", "counts": [[*k,v] for k,v in sorted(coverage.items())], "wordpress_writes": 0}))
    groups = shortlist(catalog, base, sample)
    print(json.dumps({"state": "SPICE_SOURCE_COVERAGE", "eligible_families":
                      {kind: len(rows) for kind, rows in groups.items()},
                      "actual_stock_verified": False, "wordpress_writes": 0}))
    doc = build_document(catalog, base, sample)
    PREPARED.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"state": "SPICE_COMPARISON_PREPARED", "cards": check_document(doc)["product_cards"], "words": check_document(doc)["word_count"],
                      "wordpress_writes": 0}))


def apply():
    # Build once using the same actual feed; validate age again before POST.
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    source = json.loads(PREPARED.read_text(encoding="utf-8"))
    expected = build_document(catalog, os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"])
    if source != expected:
        raise PublishError("Prepared spice document drifted")
    doc = validate_document(source)
    base = normalized_base()
    matches = wp_request(base, "posts?" + urlencode({"slug": SLUG, "context": "edit", "status": "any", "per_page": 10,
                    "_fields": "id,slug,status,content,link,title"}))
    if not isinstance(matches, list) or len(matches) > 1:
        raise PublishError("Unexpected spice slug lookup")
    if matches:
        post = matches[0]
        raw = (post.get("content") or {}).get("raw", "")
        if (post.get("slug") != SLUG or post.get("status") != "publish"
                or post.get("link") != URL or not isinstance(raw, str) or MARKER not in raw
                or article_visible(raw)[0] != article_visible(doc["content"])[0]
                or editorial_links(raw) != editorial_links(doc["content"])):
            raise PublishError("Existing spice post differs; no rewrite or automatic retry")
        verify_public(URL, doc["title"], doc["content"])
        print(json.dumps({"state": "unchanged_public_verified", "post_id": post["id"], "slug": SLUG,
                          "url": URL, "public_site_modified": False}))
        return
    result = publish(doc, live=True, new_only=True)
    if result.get("state") != "live_verified" or result.get("url") != URL or result.get("slug") != SLUG:
        raise PublishError("Spice permalink or release proof mismatch; no retry")
    # Verify exact authenticated affiliate hrefs as well as visible body.
    post = wp_request(base, "posts/" + str(result["post_id"]) + "?context=edit&_fields=id,slug,status,content")
    raw = (post.get("content") or {}).get("raw")
    if post.get("id") != result["post_id"] or post.get("slug") != SLUG or not isinstance(raw, str) or editorial_links(raw) != editorial_links(doc["content"]):
        raise PublishError("Spice authenticated destination readback mismatch")
    print(json.dumps({"state": "PUBLIC_VERIFIED_NEW_POST", "post_id": result["post_id"], "slug": SLUG,
                      "url": URL, "new_posts": 1, "public_site_modified": True}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=("prepare", "apply"))
    args = parser.parse_args()
    try:
        (prepare if args.step == "prepare" else apply)()
    except (PublishError, ValueError, OSError, KeyError) as exc:
        # Never echo URLs or private feed rows.
        print("XFIT_SPICE_RELEASE_BLOCKED: " + type(exc).__name__)
        raise SystemExit(2)
