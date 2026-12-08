"""Catalog-bound breakfast porridge choices, exact pack mass and model portion cost."""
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

SLUG = "xfit-os-snidane-instantni-kase-porovnani"
URL = "https://xfit.cz/" + SLUG + "/"
CATALOG = Path("reports/private-greenmedical-catalog.json")
PREPARED = Path("reports/private-porridge-comparison.json")
GROUPS = {
    "rice": "Rýžové kaše",
    "oat": "Ovesné kaše a vločky",
    "buckwheat": "Pohankové kaše",
    "millet": "Jáhlové kaše",
    "corn": "Kukuřičné kaše",
    "barley": "Ječné kaše",
    "protein": "Kaše označené jako proteinové",
}
PRICE_LIMIT = Decimal("1500")

def porridge_kind(row):
    title = folded(row.get("title") or "")
    category = folded(row.get("category") or "")
    if category.strip() not in ("snidanove kase", "cerealni kase", "ovesne vlocky", "vlocky"):
        return None
    if re.search(r"\b(?:tycink\w*|bar|mouk\w*|flour|napoj\w*|kapsl\w*|tablet\w*|aroma|balicek|multipack|vzorek|sample|set|\d+\s*ks)\b", title):
        return None
    if not re.search(r"\b(?:kas[ei]|porridge|vlock\w*|oats)\b", title):
        return None
    if re.search(r"\b(?:protein\w*|bilkovin\w*)\b",title):
        return "protein"
    kinds = [kind for kind, pattern in {
        "rice": r"\b(?:rice|ryzov\w*)\b",
        "oat": r"\b(?:oats?|ovesn\w*)\b",
        "buckwheat": r"\b(?:buckwheat|pohank\w*)\b",
        "millet": r"\b(?:millet|jahl\w*|psenov\w*)\b",
        "corn": r"\b(?:corn|kukuric\w*)\b",
        "barley": r"\b(?:barley|jecn\w*)\b",
    }.items() if re.search(pattern,title)]
    return kinds[0] if len(kinds)==1 else None


def shortlist(catalog, base, sample):
    if catalog.get("merchant") != "namaximum.cz" or catalog.get("merchant_match") is not True:
        raise PublishError("Porridge comparison requires verified merchant")
    items = catalog.get("products")
    if not isinstance(items, list) or len(items) > MAX_FULL_CATALOG_SCAN:
        raise PublishError("Unexpected catalog inventory")
    # Resolve duplicate identities before applying price or availability limits.
    # Contradictory variants cannot be silently promoted as the cheapest deal.
    records, identities = [], defaultdict(list)
    for row in items:
        kind = porridge_kind(row)
        mass = mass_grams(row.get("title"))
        if not kind or mass is None or not 100 <= mass <= 5000:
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
        family = urlsplit(row["source_url"]).path.rstrip("/")
        prior = grouped[row["kind"]].get(family)
        if prior is None or (row["unit_price"], row["price"], row["id"]) < (prior["unit_price"], prior["price"], prior["id"]):
            grouped[row["kind"]][family] = row
    return {kind: sorted(rows.values(), key=lambda r: (r["unit_price"], r["price"], r["title"], r["id"]))
            for kind, rows in grouped.items()}


def category_nav(groups, has_basket=False):
    """Show price minima only for the offers visitors can actually see."""
    tiles = []
    for kind, heading in GROUPS.items():
        rows = groups[kind][:3]
        if not rows:
            continue
        pack = min(row["price"] for row in rows)
        portion = min((row["price"] * 50 / row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for row in rows)
        unit = min(row["unit_price"] for row in rows)
        count = len(rows)
        count_label = "1 nabídka" if count == 1 else str(count) + " nabídky"
        tiles.append(
            '<a data-xfit-porridge-kind="' + kind + '" data-google-vignette="false" href="#xfit-porridge-compare-' + kind + '" '
            'style="display:block;box-sizing:border-box;min-width:0;min-height:132px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.45;">'
            '<strong style="display:block;color:#115e59;">' + heading + '</strong>'
            '<span style="display:block;margin:4px 0;font-size:.9em;">Balení od <strong data-xfit-pack-min="true">' + money(pack) + '</strong></span>'
            '<span style="display:block;font-size:.9em;">100 g od <strong data-xfit-unit-min="true">' + money(unit) + '</strong></span>'
            '<span style="display:block;color:#115e59;">50 g od <strong data-xfit-portion-min="true">' + money(portion) + '</strong></span>'
            '<span style="display:block;margin-top:6px;font-size:.85em;">' + count_label + ' <span aria-hidden="true">→</span></span></a>'
        )
    return ('<nav id="xfit-porridge-nav" class="google-anno-skip" aria-label="Druhy kaší" style="box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
            '<p style="margin:0 0 8px;"><strong>Vyberte surovinu a porovnejte rozpočet na snídani</strong></p>'
            '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:8px;max-width:100%;">' + ''.join(tiles) + '</div>'
            '<p style="margin:10px 0 0;font-size:.9em;">Minima platí pro zobrazené nabídky, nemusí patřit stejnému výrobku. Model 50 g suché směsi bez mléka, ovoce a dopravy. Skutečný sklad není potvrzen. Máte-li doma vhodné vločky, nic dalšího kupovat nemusíte.</p>' + ('<p style="margin:8px 0 0;"><a data-google-vignette="false" href="#xfit-breakfast-basket" style="display:block;min-height:44px;box-sizing:border-box;padding:12px;border-radius:8px;background:#115e59;color:white;text-decoration:none;font-weight:700;">Spočítat společný nákup kaše a přísady →</a></p>' if has_basket else '') + '</nav>')


def whole_pack_cost(row):
    """Fixed 1.5 kg consumption model; repeat the same displayed package."""
    packs = (1500 + row["mass"] - 1) // row["mass"]
    return packs, row["price"] * packs, packs * row["mass"] - 1500


def group_overview(rows, kind, start):
    """Compare exactly the selected packages; distinguish upfront and unit price."""
    minimum = min(row["price"] for row in rows)
    tiles = []
    for index, row in enumerate(rows, start):
        title = html.escape(row["title"])
        packs, checkout, remaining = whole_pack_cost(row)
        badge = (" · nejnižší cena balení ve výběru" if row["price"] == minimum else "")
        tiles.append(
            '<a data-xfit-porridge-compare="' + str(index) + '" data-google-vignette="false" href="#xfit-porridge-offer-' + str(index) +
            '" style="display:block;box-sizing:border-box;min-width:0;min-height:110px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong data-xfit-compare-title style="display:block;color:#115e59;">' + title + '</strong>'
            '<span data-xfit-compare-pack style="display:block;margin:4px 0;font-size:.9em;">' + str(row["mass"]) + ' g · ' + money(row["price"]) + ' za balení' + badge + '</span>'
            '<strong data-xfit-compare-unit style="display:block;font-size:1.2em;color:#115e59;">' + money(row["unit_price"]) + ' / 100 g výrobku</strong>'
            '<span data-xfit-compare-portion style="display:block;margin:4px 0;font-size:.9em;">50 g: '+money((row["price"]*50/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+'</span>'
            '<span data-xfit-compare-month style="display:block;font-size:.85em;">30 × 50 g: '+money((row["price"]*1500/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (spotřebované množství)</span>'
            '<span data-xfit-porridge-checkout style="display:block;font-weight:700;font-size:.9em;">Nákup alespoň 1,5 kg: '+money(checkout)+'</span>'
            '<span data-xfit-porridge-packs style="display:block;font-size:.85em;">Balení: '+str(packs)+' · zůstane '+str(remaining)+' g</span>'
            '<span style="display:block;font-size:.85em;color:#33453e;margin-top:4px;">Detail varianty <span aria-hidden="true">→</span></span></a>'
        )
    winner = min(range(len(rows)), key=lambda i: (whole_pack_cost(rows[i])[1], rows[i]["price"], i))
    best = rows[winner]
    return (
        '<section id="xfit-porridge-compare-' + kind + '" class="google-anno-skip" aria-label="Rychlé cenové porovnání" style="scroll-margin-top:100px;box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
        '<p style="margin:0 0 8px;"><strong>' + str(len(rows)) + ' vybraných nabídek · od ' + money(rows[0]["unit_price"]) + ' za 100 g</strong></p>'
        '<p style="margin:0 0 12px;font-size:.9em;">' + GROUPS[kind] + ': 30 × 50 g je model ceny spotřeby; nákup alespoň 1,5 kg počítá celá balení stejného výrobku. Není to doporučená porce. Bez dopravy a dalších surovin.</p>'
        '<p data-xfit-porridge-best-checkout style="padding:10px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><strong>Nejnižší útrata za alespoň 1,5 kg v této skupině:</strong> <a data-google-vignette="false" href="#xfit-porridge-offer-'+str(start+winner)+'">'+html.escape(best["title"])+'</a> · <strong data-xfit-porridge-checkout-min>'+money(whole_pack_cost(best)[1])+'</strong>. Jen mezi zobrazenými variantami.</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;max-width:100%;box-sizing:border-box;">' + ''.join(tiles) + '</div></section>'
    )


def basket_line(row, grams):
    """Integer package count, exact checkout, rounded consumed cost."""
    packs = (grams + row["mass"] - 1) // row["mass"]
    return {"packs": packs, "checkout": row["price"] * packs,
            "left": packs * row["mass"] - grams,
            "consumed": (row["price"] * grams / row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)}


def breakfast_basket(groups, catalog, base, sample):
    from scripts.xfit_nuts_seeds_comparison import shortlist as seed_shortlist, GROUPS as SEED_GROUPS, URL as SEED_URL
    seeds = seed_shortlist(catalog, base, sample)
    # Choose a named non-protein porridge and named seed/nut in fixed editorial
    # order, not a purported nutrition/price ranking across dissimilar foods.
    grain = next((kind for kind in ("oat","rice","buckwheat","millet","corn","barley") if groups.get(kind)), None)
    topping = next((kind for kind in ("sunflower","pumpkin","almond","walnut","cashew") if seeds.get(kind)), None)
    if not grain or not topping:
        return ""
    grain_rows = groups[grain][:3]
    seed_rows = seeds[topping][:3]
    # Keep model and existing public advisor aligned to displayed eligible families.
    def line(rows, amount):
        winner = min(rows, key=lambda row: (basket_line(row,amount)["checkout"],row["price"],row["id"]))
        return winner, basket_line(winner,amount)
    def render_line(role, row, cost, amount):
        return ('<div data-xfit-basket-line="'+role+'" data-mass="'+str(row["mass"])+'" data-price="'+str(row["price"])+'" data-needed="'+str(amount)+'" '
                'style="padding:10px;border:1px solid #dbe5e2;border-radius:8px;overflow-wrap:anywhere;min-width:0;">'
                '<p style="margin:0 0 6px"><strong>'+html.escape(row["title"])+'</strong></p>'
                '<p style="margin:0">Balení '+str(row["mass"])+' g za '+money(row["price"])+' · potřebujete '+str(amount)+' g.</p>'
                '<p style="margin:6px 0 0">Počet balení: <strong data-xfit-basket-packs>'+str(cost["packs"])+'</strong> · výdaj: <strong data-xfit-basket-checkout>'+money(cost["checkout"])+'</strong> · zůstane <span data-xfit-basket-left>'+str(cost["left"])+'</span> g.</p>'
                '<p style="margin:4px 0 0">Cena spotřeby: <span data-xfit-basket-consumed>'+money(cost["consumed"])+'</span></p></div>')
    scenarios=[]
    for n in (5,30):
        g,gcost=line(grain_rows,50*n)
        s,scost=line(seed_rows,10*n)
        if g["id"]==s["id"] or g["source_url"]==s["source_url"] or (g.get("ean") and g["ean"]==s.get("ean")):
            return ""
        scenarios.append('<details data-xfit-basket-scenario="'+str(n)+'" style="border:1px solid #b9d1c8;border-radius:10px;padding:12px;margin:10px 0;background:#fff;">'
            '<summary style="cursor:pointer;min-height:44px;box-sizing:border-box;padding:8px 0;font-weight:700;color:#115e59;">'+str(n)+' příprav · obě suroviny za '+money(gcost["checkout"]+scost["checkout"])+'</summary>'
            '<p>Model '+str(n)+' × 50 g kaše a volitelně '+str(n)+' × 10 g přísady.</p>'
            '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:8px;">'+render_line("grain",g,gcost,50*n)+render_line("topping",s,scost,10*n)+'</div>'
            '<p>Jen kaše: <strong data-xfit-basket-grain-total>'+money(gcost["checkout"])+'</strong>. Kaše s přísadou: <strong data-xfit-basket-total>'+money(gcost["checkout"]+scost["checkout"])+'</strong>. Cena spotřebovaného množství obou: <strong data-xfit-basket-use-total>'+money(gcost["consumed"]+scost["consumed"])+'</strong> (součet částek zaokrouhlených na haléře).</p></details>')
    return ('<section id="xfit-breakfast-basket" class="google-anno-skip" style="box-sizing:border-box;max-width:100%;margin:16px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;overflow-wrap:anywhere;scroll-margin-top:100px;">'
        '<h3>Společný rozpočet na pět nebo třicet příprav</h3>'
        '<p>Model z aktuálně načteného katalogu jednoho prodejce: '+GROUPS[grain]+' a '+SEED_GROUPS[topping]+'. Pro každý rozsah vybíráme nejnižší výdaj za celá balení uvnitř zobrazených variant daného druhu. Nejde o doporučenou porci, nutričně nejlepší kombinaci ani srovnání celého trhu. Pokud máte přísadu doma, stačí případně koupit základ; pokud máte obě suroviny, nákup vynechte.</p>'
        +''.join(scenarios)+'<p>Bez mléka, ovoce, dopravy a dalších surovin. Nejde o nákupní košík obchodu; ověřte konkrétní etiketu, alergeny, cenu a dostupnost. Přehledy se mohou aktualizovat v různou dobu.</p>'
        '<a href="'+SEED_URL+'" data-google-vignette="false" style="display:block;min-height:44px;box-sizing:border-box;padding:12px;border:1px solid #115e59;border-radius:8px;background:#fff;color:#115e59;font-weight:700;text-decoration:none;">Porovnat ořechy a semínka podle druhu →</a></section>')


def build_document(catalog, base, sample):
    groups=shortlist(catalog,base,sample)
    if len({urlsplit(row['source_url']).path.rstrip('/') for rows in groups.values() for row in rows}) < 2:
        raise PublishError("Need two distinct eligible food families with exact mass")
    basket = breakfast_basket(groups,catalog,base,sample)
    parts=[
        '<p><strong>Jak vybrat instantní snídaňovou kaši?</strong> Nejdříve zvolte surovinu a zkontrolujte etiketu, pak porovnejte cenu suchého balení a modelové 50g porce. Pokud už máte doma vločky nebo jinou vhodnou obilovinu, nemusíte kupovat hotovou směs.</p>',
        catalog_retrieval_notice(catalog),
        '<p><strong>Rozsah:</strong> katalog jednoho prodejce NaMaximum.cz; ceny bez dopravy a poplatků. Skupiny určujeme podle názvu, nikoli laboratorní analýzy. Označení proteinová, rýžová nebo ovesná samo nepotvrzuje podíl suroviny, množství bílkovin, cukrů, vlákniny ani nepřítomnost alergenů.</p>',
        category_nav(groups,bool(basket)),
        '<h2>Jak rozhodnout mezi malým a velkým balením</h2>',
        '<p>Modelově: 500 g za 100 Kč vychází na 20 Kč za 100 g a 10 Kč za 50 g. Kilogram za 160 Kč vychází na 16 Kč za 100 g a 8 Kč za 50 g. Menší balení může být lepší pro vyzkoušení chuti, větší jen pokud ho spotřebujete. Nejde o ceny aktuálních produktů. Modelových 50 g není univerzální doporučená porce.</p>',
    ]
    n=0
    for kind,heading in GROUPS.items():
        if not groups[kind]:
            continue
        parts += ['<h2 id="xfit-porridge-'+kind+'">'+heading+' – katalogové nabídky</h2>',
                  '<p>Porovnejte cenu stejné hmotnosti suchého výrobku a ověřte jeho složení. Samostatnou skupinu proteinových směsí nehodnotíme jako výživově lepší.</p>' if kind=="protein" else '<p>Porovnejte cenu a velikost balení; ověřte skutečnou hlavní surovinu a způsob přípravy.</p>']
        selected = groups[kind][:3]
        parts += [group_overview(selected, kind, n+1), '<div class="xfit-porridge-card-grid google-anno-skip" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;max-width:100%;box-sizing:border-box;">']
        for item in selected:
            n+=1
            title=html.escape(item["title"])
            attr=html.escape(item["title"],quote=True)
            pic=('<p><img src="'+html.escape(item["image"],quote=True)+'" alt="'+attr+'" loading="lazy" width="120" height="120" style="display:block;margin:0 auto;width:120px;height:120px;max-width:100%;object-fit:contain;" /></p>' if item["image"] else "")
            parts.append('<article class="xfit-product-card" id="xfit-porridge-offer-'+str(n)+'" style="display:flex;flex-direction:column;min-width:0;box-sizing:border-box;scroll-margin-top:100px;border:1px solid #b9d1c8;border-radius:12px;padding:12px;margin:0;background:#fff;color:#172d26;overflow-wrap:anywhere;">'
                '<h3 style="font-size:1.05rem;line-height:1.35;margin:0 0 8px;color:#172d26;">'+title+'</h3>'+pic+
                '<p><strong style="font-size:1.25em;color:#115e59;">'+money(item["price"])+'</strong> za balení '+str(item["mass"])+' g.</p>'
                '<p><strong>'+money(item["unit_price"])+'</strong> za 100 g suchého výrobku. Modelová porce 50 g: '+money((item["price"]*50/item["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (bez dalších surovin).</p>'
                '<p>'+delivery_note(item)+'</p>'
                '<p><small>Partnerský odkaz · Xfit.cz může získat provizi · NaMaximum.cz · nová karta.</small></p>'
                '<p style="margin:auto 0 0;padding-top:8px;"><a href="'+html.escape(item["affiliate_url"],quote=True)+'" rel="sponsored nofollow noopener noreferrer" target="_blank" aria-label="Ověřit cenu a etiketu: '+attr+' (nová karta)" style="display:block;min-height:44px;box-sizing:border-box;padding:12px 10px;text-align:center;line-height:1.4;text-decoration:none;background-color:#116a70;color:#ffffff;border-radius:8px;font-weight:700;">Ověřit cenu a etiketu</a></p></article>')
        parts.append('</div><p><a data-google-vignette="false" href="#xfit-porridge-compare-'+kind+'" style="display:inline-block;padding:12px 0;">Zpět na cenový přehled</a></p>')
    if basket:
        parts.append(basket)
    parts += [
        '<h2>Co zkontrolovat na etiketě před nákupem</h2>',
        '<ul><li>Úplný seznam přísad, pořadí surovin a alergeny. Rýžová ani pohanková kaše automaticky neznamená bezlepkovou; při celiakii ověřte označení konkrétního výrobku.</li><li>Porovnejte bílkoviny, cukry, vlákninu, energii a sůl na stejných 100 g suchého produktu. Údaj o cukrech sám nerozlišuje přidaný a přirozeně přítomný cukr.</li><li>Zkontrolujte předepsaný způsob přípravy. Vločky mohou potřebovat vaření, instantní směsi se připravují podle návodu. Nezaměňujte hotovou kaši s hmotností suché směsi.</li><li>Ověřte čistou gramáž, datum minimální trvanlivosti, skladování a konečnou cenu s dopravou.</li></ul>',
        '<h2>Jak sestavit snídani podle svého cíle</h2>',
        '<p>Jednoduchý základ lze doplnit jogurtem, mlékem nebo vhodným rostlinným nápojem a ovocem podle chuti. Pokud potřebujete více bílkovin, nejprve zvažte běžné potraviny. Prášek není povinný. Ořechové máslo mění chuť a přidává energii, ale není rovnocennou náhradou proteinového prášku. U ochucené směsi si nejprve přečtěte složení, abyste zbytečně nepřidávali další sladidla.</p>',
        '<p>Praktické recepty a výpočet bílkovin na porci najdete v <a href="https://xfit.cz/jaky-typ-proteinu-si-vybrat-pro-pripravu-proteinovych-snacku-a-napoju/">průvodci proteinovými svačinami</a>. Pokud vybíráte další surovinu, využijte <a href="https://xfit.cz/xfit-os-arasidova-a-orechova-masla/">porovnání ořechových másel</a>. Nejsou potřeba pro každou snídani.</p>',
        '<h2>Rýžová, ovesná nebo pohanková: jak se liší při přípravě?</h2>',
        '<p><strong>Rýžová:</strong> může mít jemnou nebo hrubší konzistenci podle zpracování. Hodí se jako neutrální základ, pokud vám vyhovuje chuť; neodvozujte z názvu, že obsahuje pouze rýži. <strong>Ovesná:</strong> rozlišujte celé nebo jemné vločky a instantní směs. Množství tekutiny a doba přípravy se liší. <strong>Pohanková, jáhlová a kukuřičná:</strong> nabídnou jiné chutě a textury. Začněte malým balením, pokud je neznáte. <strong>Ječná:</strong> obsahuje lepek, je-li vyrobena z ječmene; není vhodná pro bezlepkovou dietu.</p>',
        '<p>Směsi s přidanou bílkovinnou složkou mohou být praktické, pokud vám vyhovuje jejich chuť a složení. Porovnejte je s náklady na běžnou kaši a samostatný jogurt. Model: 50 g směsi s deklarovanými 20 g bílkovin na 100 g dodá 10 g bílkovin; dalších 100 g skyru s 11 g na 100 g přidá 11 g. Nejde o hodnoty konkrétních nabídek.</p>',
        '<h2>Jak porovnat cenu celé snídaně</h2>',
        '<p>V ceně 50 g směsi není zahrnuto mléko, ovoce ani další suroviny. Modelově kaše za 8 Kč, jogurt za 15 Kč a ovoce za 7 Kč znamenají snídani za 30 Kč. U hotové směsi za 15 Kč porovnejte, co ještě budete přidávat; dražší základ nemusí automaticky znamenat dražší hotové jídlo. Zohledněte také poštovné. Pokud objednáváte jen jedno balení, přičtěte celou cenu dopravy, ne průměr z velké objednávky.</p>',
        '<p>Pro snadný výběr si napište tři údaje: kolik suché směsi spotřebujete týdně, co ještě do kaše přidáváte a kolik místa máte na skladování. Po otevření dodržujte podmínky výrobce; neporovnávejte úsporu za kilogram, pokud část balení obvykle vyhodíte. Pro první nákup je často rozumnější menší balení nebo obyčejné vločky ze supermarketu.</p>',
        '<h2>Časté otázky</h2><h3>Je proteinová kaše vždy výhodnější?</h3><p>Ne. Porovnejte skutečný obsah bílkovin a cenu, nikoli název výrobku. Pokud už máte vhodné suroviny, vlastní kombinace může vyhovovat lépe.</p><h3>Je instantní kaše totéž co vločky?</h3><p>Ne nutně. Rozdíl je ve zpracování, velikosti částic, přísadách a přípravě. Výživové údaje zkontrolujte na obalu.</p><h3>Kolik zaplatím za měsíc?</h3><p>Při modelové spotřebě 50 g denně jde za 30 dní o 1,5 kg suché směsi. Vynásobte cenu za 100 g patnácti, připočtěte doplňky, dopravu a případný odpad. Nemusíte jíst kaši každý den.</p>',
        '<h2>Jak vzniká srovnání</h2>',
        '<p>Vycházíme z aktuálně načteného XML katalogu jediného prodejce, jednoznačného názvu a deklarované hmotnosti balení. Vyřazujeme nejasná balení, konfliktní identifikátory a známou nedostupnost. V každé skupině zobrazujeme nejvýše tři produktové rodiny podle ceny za 100 g. Není to test chuti, výživových hodnot ani celého trhu. Cena za 100 g výrobku není cena za bílkoviny. O pravidlech nutričních údajů informuje <a href="https://food.ec.europa.eu/food-safety/labelling-and-nutrition/food-information-consumers-legislation/nutrition-labelling_en">Evropská komise</a>. Partnerské odkazy jsou označeny u nabídek; Xfit.cz může získat provizi.</p>',
    ]
    doc={"slug":SLUG,"title":"Instantní snídaňové kaše: srovnání cen a výběr podle suroviny",
         "excerpt":"Porovnejte rýžové, ovesné a další snídaňové kaše podle skutečných katalogových cen, velikosti balení a modelové porce 50 g.",
         "content":"\n".join(parts)}
    check_document(doc,commercial=True)
    return doc

def prepare():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    base, sample = os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"]
    groups = shortlist(catalog, base, sample)
    print(json.dumps({"state": "PORRIDGE_SOURCE_COVERAGE", "eligible_families":
                      {kind: len(rows) for kind, rows in groups.items()},
                      "actual_stock_verified": False, "wordpress_writes": 0}))
    doc = build_document(catalog, base, sample)
    PREPARED.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"state": "PORRIDGE_COMPARISON_PREPARED", "cards": check_document(doc)["product_cards"],
                      "wordpress_writes": 0}))


def apply():
    # Build once using the same actual feed; validate age again before POST.
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    source = json.loads(PREPARED.read_text(encoding="utf-8"))
    expected = build_document(catalog, os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"])
    if source != expected:
        raise PublishError("Prepared porridge document drifted")
    doc = validate_document(source)
    base = normalized_base()
    matches = wp_request(base, "posts?" + urlencode({"slug": SLUG, "context": "edit", "status": "any", "per_page": 10,
                    "_fields": "id,slug,status,content,link,title"}))
    if not isinstance(matches, list) or len(matches) > 1:
        raise PublishError("Unexpected porridge slug lookup")
    if matches:
        post = matches[0]
        raw = (post.get("content") or {}).get("raw", "")
        if (post.get("slug") != SLUG or post.get("status") != "publish"
                or post.get("link") != URL or not isinstance(raw, str) or MARKER not in raw
                or article_visible(raw)[0] != article_visible(doc["content"])[0]
                or editorial_links(raw) != editorial_links(doc["content"])):
            raise PublishError("Existing porridge post differs; no rewrite or automatic retry")
        verify_public(URL, doc["title"], doc["content"])
        print(json.dumps({"state": "unchanged_public_verified", "post_id": post["id"], "slug": SLUG,
                          "url": URL, "public_site_modified": False}))
        return
    result = publish(doc, live=True, new_only=True)
    if result.get("state") != "live_verified" or result.get("url") != URL or result.get("slug") != SLUG:
        raise PublishError("Porridge permalink or release proof mismatch; no retry")
    # Verify exact authenticated affiliate hrefs as well as visible body.
    post = wp_request(base, "posts/" + str(result["post_id"]) + "?context=edit&_fields=id,slug,status,content")
    raw = (post.get("content") or {}).get("raw")
    if post.get("id") != result["post_id"] or post.get("slug") != SLUG or not isinstance(raw, str) or editorial_links(raw) != editorial_links(doc["content"]):
        raise PublishError("Porridge authenticated destination readback mismatch")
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
        print("XFIT_PORRIDGE_RELEASE_BLOCKED: " + type(exc).__name__)
        raise SystemExit(2)
