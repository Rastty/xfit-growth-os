"""Catalog-bound breakfast sweetener choices, exact pack mass and model portion cost."""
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

SLUG = "xfit-os-erythritol-xylitol-sladidla-na-peceni"
URL = "https://xfit.cz/" + SLUG + "/"
CATALOG = Path("reports/private-greenmedical-catalog.json")
PREPARED = Path("reports/private-sweetener-comparison.json")
GROUPS = {
    "erythritol": "Erythritol (erytritol)",
    "xylitol": "Xylitol (březový cukr)",
    "maltitol": "Maltitol",
    "erythritol-stevia": "Směsi erythritolu a stévie",
}
PRICE_LIMIT = Decimal("1500")

def sweetener_kind(row):
    title = folded(row.get("title") or "")
    category = " ".join(re.findall(r"[a-z0-9]+", folded(row.get("category") or "")))
    if category not in ("praskove sladidla", "praskova sladidla", "nahrady cukru", "sladidla", "zdrave potraviny"):
        return None
    if re.search(r"\b(?:kapk\w*|drops|tekut\w*|sirup\w*|tablet\w*|kapsl\w*|set|balicek|multipack|vzorek|sample|sukraloz\w*|sucralose|aspartam\w*|sacharin\w*|acesulfam\w*|sorbitol|mannitol)\b", title):
        return None
    kinds = [kind for kind, pattern in {
        "erythritol": r"\b(?:erythritol\w*|erytritol\w*)\b",
        "xylitol": r"\b(?:xylitol\w*|brezov\w* cuk\w*)\b",
        "maltitol": r"\bmaltitol\w*\b",
    }.items() if re.search(pattern,title)]
    stevia = bool(re.search(r"\b(?:stevi\w*|steviol\w*)\b",title))
    if kinds == ["erythritol"] and stevia:
        return "erythritol-stevia"
    if stevia or re.search(r"\b(?:smes\w*|blend|mix)\b", title):
        return None
    return kinds[0] if len(kinds)==1 else None


def shortlist(catalog, base, sample):
    if catalog.get("merchant") != "namaximum.cz" or catalog.get("merchant_match") is not True:
        raise PublishError("Sweetener comparison requires verified merchant")
    items = catalog.get("products")
    if not isinstance(items, list) or len(items) > MAX_FULL_CATALOG_SCAN:
        raise PublishError("Unexpected catalog inventory")
    # Resolve duplicate identities before applying price or availability limits.
    # Contradictory variants cannot be silently promoted as the cheapest deal.
    records, identities = [], defaultdict(list)
    for row in items:
        kind = sweetener_kind(row)
        mass = mass_grams(row.get("title"))
        if not kind or mass is None or not 50 <= mass <= 5000:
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
        portion = min((row["price"] * 10 / row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for row in rows)
        unit = min(row["unit_price"] for row in rows)
        count = len(rows)
        count_label = "1 nabídka" if count == 1 else str(count) + " nabídky"
        tiles.append(
            '<a data-xfit-sweetener-kind="' + kind + '" data-google-vignette="false" href="#xfit-sweetener-compare-' + kind + '" '
            'style="display:block;box-sizing:border-box;min-width:0;min-height:132px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.45;">'
            '<strong style="display:block;color:#115e59;">' + heading + '</strong>'
            '<span style="display:block;margin:4px 0;font-size:.9em;">Balení od <strong data-xfit-pack-min="true">' + money(pack) + '</strong></span>'
            '<span style="display:block;font-size:.9em;">100 g od <strong data-xfit-unit-min="true">' + money(unit) + '</strong></span>'
            '<span style="display:block;color:#115e59;">10 g od <strong data-xfit-portion-min="true">' + money(portion) + '</strong></span>'
            '<span style="display:block;margin-top:6px;font-size:.85em;">' + count_label + ' <span aria-hidden="true">→</span></span></a>'
        )
    return ('<nav id="xfit-sweetener-nav" class="google-anno-skip" aria-label="Druhy sladidel" style="box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
            '<p style="margin:0 0 8px;"><strong>Vyberte druh sladidla a porovnejte ceny</strong></p>'
            '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:8px;max-width:100%;">' + ''.join(tiles) + '</div>'
            '<p style="margin:10px 0 0;font-size:.9em;">Minima platí pro zobrazené nabídky, nemusí patřit stejnému výrobku. Model 10 g je pouze cenový přepočet, nikoli dávka ani stejná sladivost. Ceny bez dopravy; skutečný sklad neověřen.</p></nav>')


MODEL_PURCHASE_GRAMS = 500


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
            '<a data-xfit-sweetener-compare="' + str(index) + '" data-google-vignette="false" href="#xfit-sweetener-offer-' + str(index) +
            '" style="display:block;box-sizing:border-box;min-width:0;min-height:110px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong data-xfit-compare-title style="display:block;color:#115e59;">' + title + '</strong>'
            '<span data-xfit-compare-pack style="display:block;margin:4px 0;font-size:.9em;">' + str(row["mass"]) + ' g · ' + money(row["price"]) + ' za balení' + badge + '</span>'
            '<strong data-xfit-compare-unit style="display:block;font-size:1.2em;color:#115e59;">' + money(row["unit_price"]) + ' / 100 g výrobku</strong>'
            '<span data-xfit-compare-portion style="display:block;margin:4px 0;font-size:.9em;">10 g: '+money((row["price"]*10/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+'</span>'
            '<span data-xfit-compare-month style="display:block;font-size:.85em;">10 × 10 g: '+money((row["price"]*100/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (spotřebované množství)</span>'
            '<span data-xfit-sweetener-checkout style="display:block;font-size:.9em;font-weight:700;">Nákup alespoň 500 g: '+money(checkout)+'</span>'
            '<span data-xfit-sweetener-packs style="display:block;font-size:.85em;">Balení: '+str(packs)+' · zůstane '+str(remaining)+' g</span>'
            '<span style="display:block;font-size:.85em;color:#33453e;margin-top:4px;">Detail varianty <span aria-hidden="true">→</span></span></a>'
        )
    winner = min(range(len(rows)), key=lambda i: (whole_pack_cost(rows[i])[1], rows[i]["price"], i))
    best = rows[winner]
    return (
        '<section id="xfit-sweetener-compare-' + kind + '" class="google-anno-skip" aria-label="Rychlé cenové porovnání" style="scroll-margin-top:100px;box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
        '<p style="margin:0 0 8px;"><strong>' + str(len(rows)) + ' vybraných nabídek · od ' + money(rows[0]["unit_price"]) + ' za 100 g</strong></p>'
        '<p style="margin:0 0 12px;font-size:.9em;">' + GROUPS[kind] + ': 10 × 10 g je cena spotřeby. Nákup alespoň 500 g počítá celá balení stejného výrobku, nikoli stejnou sladivost či doporučenou spotřebu. Bez dopravy.</p>'
        '<p data-xfit-sweetener-best-checkout style="padding:10px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><strong>Nejnižší útrata za alespoň 500 g v této skupině:</strong> <a data-google-vignette="false" href="#xfit-sweetener-offer-'+str(start+winner)+'">'+html.escape(best["title"])+'</a> · <strong data-xfit-sweetener-checkout-min>'+money(whole_pack_cost(best)[1])+'</strong>. Jen mezi zobrazenými variantami.</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;max-width:100%;box-sizing:border-box;">' + ''.join(tiles) + '</div></section>'
    )


def build_document(catalog, base, sample):
    groups=shortlist(catalog,base,sample)
    if sum(bool(rows) for rows in groups.values()) < 2:
        raise PublishError("Need two distinct eligible food families with exact mass")
    parts=[
        '<p><strong>Čím nahradit cukr při pečení?</strong> Nejprve zvažte méně sladký recept, který funguje bez nové suroviny. Pokud potřebujete sladidlo, vybírejte podle toho, zda recept vyžaduje objem cukru, jaké má výrobek složení a jaký poměr náhrady doporučuje výrobce. Erythritol, xylitol, maltitol a směsi se stévií nejsou automaticky zaměnitelné.</p>',
        catalog_retrieval_notice(catalog),
        '<p><strong>Rozsah:</strong> katalog jediného prodejce NaMaximum.cz; ceny bez dopravy. Srovnáváme výhradně cenu hmotnosti konkrétního výrobku, nikoli stejnou sladivost, kalorie nebo bezpečnou dávku. Druh určujeme podle názvu; úplné složení a vhodnost pro pečení ověřte na etiketě.</p>',
        '<nav class="google-anno-skip" aria-label="Rychlá volba" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:8px;margin:12px 0;"><a data-google-vignette="false" href="#xfit-sweetener-no-buy" style="display:block;min-height:44px;padding:12px;border:1px solid #b9d1c8;border-radius:8px;color:#115e59;">Nejdřív bez nákupu</a><a data-google-vignette="false" href="#xfit-sweetener-recipe" style="display:block;min-height:44px;padding:12px;border:1px solid #b9d1c8;border-radius:8px;color:#115e59;">Jak přepočítat recept</a><a data-google-vignette="false" href="#xfit-sweetener-nav" style="display:block;min-height:44px;padding:12px;border:1px solid #b9d1c8;border-radius:8px;color:#115e59;">Porovnat nabídky</a></nav>',
        category_nav(groups),
        '<h2>Jak číst cenové přepočty</h2>',
        '<p>Modelově: 500 g za 150 Kč znamená 30 Kč za 100 g a 3 Kč za 10 g. Kilogram za 240 Kč znamená 24 Kč za 100 g a 2,40 Kč za 10 g. Jde o výpočet ceny stejné hmotnosti, nikoli náhrady stejného množství cukru. Kupte větší balení jen tehdy, pokud víte, že ho využijete.</p>',
    ]
    n=0
    for kind,heading in GROUPS.items():
        if not groups[kind]:
            continue
        parts += ['<h2 id="xfit-sweetener-'+kind+'">'+heading+' – katalogové nabídky</h2>',
                  '<p>Porovnejte hmotnost balení, cenu a úplnou etiketu. Nejde o pořadí podle sladivosti ani vhodnosti pro zdraví.</p>']
        selected = groups[kind][:3]
        parts += [group_overview(selected, kind, n+1), '<div class="xfit-sweetener-card-grid google-anno-skip" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;max-width:100%;box-sizing:border-box;">']
        for item in selected:
            n+=1
            title=html.escape(item["title"])
            attr=html.escape(item["title"],quote=True)
            pic=('<p><img src="'+html.escape(item["image"],quote=True)+'" alt="'+attr+'" loading="lazy" width="120" height="120" style="display:block;margin:0 auto;width:120px;height:120px;max-width:100%;object-fit:contain;" /></p>' if item["image"] else "")
            parts.append('<article class="xfit-product-card" id="xfit-sweetener-offer-'+str(n)+'" style="display:flex;flex-direction:column;min-width:0;box-sizing:border-box;scroll-margin-top:100px;border:1px solid #b9d1c8;border-radius:12px;padding:12px;margin:0;background:#fff;color:#172d26;overflow-wrap:anywhere;">'
                '<h3 style="font-size:1.05rem;line-height:1.35;margin:0 0 8px;color:#172d26;">'+title+'</h3>'+pic+
                '<p><strong style="font-size:1.25em;color:#115e59;">'+money(item["price"])+'</strong> za balení '+str(item["mass"])+' g.</p>'
                '<p><strong>'+money(item["unit_price"])+'</strong> za 100 g výrobku. Model 10 g: '+money((item["price"]*10/item["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (pouhý cenový model).</p>'
                '<p>'+delivery_note(item)+'</p>'
                '<p><small>Partnerský odkaz · Xfit.cz může získat provizi · NaMaximum.cz · nová karta.</small></p>'
                '<p style="margin:auto 0 0;padding-top:8px;"><a href="'+html.escape(item["affiliate_url"],quote=True)+'" rel="sponsored nofollow noopener noreferrer" target="_blank" aria-label="Ověřit cenu a etiketu: '+attr+' (nová karta)" style="display:block;min-height:44px;box-sizing:border-box;padding:12px 10px;text-align:center;line-height:1.4;text-decoration:none;background-color:#116a70;color:#ffffff;border-radius:8px;font-weight:700;">Ověřit cenu a etiketu</a></p></article>')
        parts.append('</div><p><a data-google-vignette="false" href="#xfit-sweetener-compare-'+kind+'" style="display:inline-block;padding:12px 0;">Zpět na cenový přehled</a> · <a data-google-vignette="false" href="#xfit-sweetener-nav" style="display:inline-block;padding:12px 0;">Vybrat jiný druh</a></p>')
    parts += [
        "<h2 id=\"xfit-sweetener-no-buy\">Kdy sladidlo nekupovat</h2>",
        "<p>Chcete-li jíst méně sladké, nemusíte kupovat alternativní prášek. U jogurtu, kaše nebo tvarohu můžete postupně snižovat množství doslazení a využít celé ovoce či koření podle chuti. U pečení volte ověřený recept s menším množstvím cukru, protože cukr má i technologickou úlohu. Pokud již máte doma vhodnou surovinu, využijte ji místo pořizování dalšího balení.</p>",
        "<p>WHO v doporučení z roku 2023 nedoporučuje nesacharidová sladidla jako strategii dlouhodobé kontroly hmotnosti nebo prevence chronických onemocnění. Toto doporučení se nevztahuje na cukerné alkoholy (polyoly) a není hodnocením toxikologické bezpečnosti jednotlivých látek. Žádné sladidlo zde neoznačujeme za prostředek hubnutí. <a href=\"https://www.who.int/news/item/15-05-2023-who-advises-not-to-use-non-sugar-sweeteners-for-weight-control-in-newly-released-guideline\">Vysvětlení WHO</a>.</p>",
        "<h2>Rozdíly mezi erythritolem, xylitolem, maltitolem a stévií</h2>",
        "<p><strong>Erythritol:</strong> cukerný alkohol. U některých receptů může ovlivnit vjem v ústech či krystalizaci. Ověřte, zda výrobce uvádí použití pro konkrétní typ těsta, a začněte receptem určeným pro tuto surovinu. Nepředpokládejte, že každý výrobek označený jako erythritol má stejnou strukturu či složení.</p>",
        "<p><strong>Xylitol:</strong> rovněž cukerný alkohol, někdy označený jako březový cukr. Název neprokazuje původ konkrétní šarže. Xylitol je pro psy nebezpečný: uchovávejte ho i hotové pokrmy mimo jejich dosah. Při podezření na požití kontaktujte ihned veterináře. <a href=\"https://www.fda.gov/consumers/consumer-updates/paws-xylitol-its-dangerous-dogs\">Upozornění FDA</a>.</p>",
        "<p><strong>Maltitol:</strong> další polyol. Při výběru zohledněte údaj výrobce o použití a celkové složení, ne pouze název sladidla. U všech polyolů může nadměrná konzumace vyvolat projímavé účinky; dodržujte upozornění na obalu a zohledněte individuální toleranci.</p>",
        "<p><strong>Stévie a směsi:</strong> koncentrované steviol-glykosidy se liší od směsí s objemovou složkou. Čisté koncentrované prášky zde neporovnáváme. Směs erythritolu a stévie má vlastní skupinu, protože její poměr náhrady cukru se může výrazně lišit od samotného erythritolu. Použijte pouze poměr uvedený pro konkrétní výrobek.</p>",
        "<h2 id=\"xfit-sweetener-recipe\">Jak přepočítat cenu náhrady cukru v receptu</h2>",
        "<p>Nejdříve najděte na etiketě nebo v návodu výrobce deklarovaný poměr náhrady. Pokud není uveden, nepředpokládejte stejnou hmotnost ani sladivost. Následující příklady jsou výhradně aritmetické, nikoli skutečné poměry použití jednotlivých druhů.</p>",
        "<div class=\"google-anno-skip\" style=\"display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:10px;\"><div style=\"padding:12px;border:1px solid #b9d1c8;border-radius:10px;\"><h3>Model A: objemová náhrada</h3><p>500 g za 150 Kč. Pokud návod výslovně vyžaduje 80 g produktu na daný recept, zaplatíte 24 Kč za spotřebované množství.</p></div><div style=\"padding:12px;border:1px solid #b9d1c8;border-radius:10px;\"><h3>Model B: jiná směs</h3><p>250 g za 150 Kč. Pokud návod pro tentýž recept vyžaduje 20 g, zaplatíte 12 Kč. Dražší cena za 100 g tedy sama o sobě neznamená dražší recept.</p></div></div>",
        "<p><strong>Vzorec:</strong> cena balení ÷ gramáž balení × množství použité podle návodu. K výsledku přičtěte další suroviny, které recept vyžaduje kvůli odlišnému objemu. Při srovnání různých směsí nestačí jen cena na kilogram. Nezapomeňte na dopravu, pokud objednáváte pouze jedno balení.</p>",
        "<h2>Pečení: co cukr dělá kromě sladké chuti</h2>",
        "<p>Cukr ovlivňuje strukturu, vlhkost, barvu a objem některých těst. Nahrazení celé dávky jinou surovinou může změnit výsledek. U piškotu, sušenek nebo kynutého těsta se požadavky liší. Nečekejte, že všechny recepty půjdou upravit stejným poměrem. Pro první pokus je nejjednodušší recept vytvořený pro konkrétní alternativu.</p>",
        "<p>Pracujte s malou zkušební várkou. Zapište si použité množství, konzistenci před pečením, dobu a teplotu podle receptu a výsledek po vychladnutí. Při další přípravě měňte vždy jen jednu vlastnost, abyste poznali, co způsobilo rozdíl. Tím snižujete riziko vyhozeného těsta i nákupu příliš velkého balení.</p>",
        "<p>Jestliže hledáte praktickou inspiraci, vyzkoušejte <a href=\"https://xfit.cz/7-kreativnich-fitness-receptu-na-ovesne-susenky-vyzkousejte-nove-kombinace/\">ovesné sušenky</a> nebo <a href=\"https://xfit.cz/xfit-os-snidane-instantni-kase-porovnani/\">snídaňové kaše</a>. U každého receptu respektujte původní postup, pokud není alternativní surovina výslovně vyzkoušena. Tento poradce není výsledkem vlastního fyzického testování receptů ani sladidel.</p>",
        "<h2>Kontrola etikety před nákupem</h2>",
        "<ol><li>Zkontrolujte úplné složení, zejména zda jde o jednu složku nebo směs. Název není důkaz čistoty.</li><li>Vyhledejte poměr náhrady cukru, použití v teplých pokrmech a upozornění výrobce. Koncentrovaný výrobek neměřte jako běžný cukr.</li><li>Rozlišujte cukry, celkové sacharidy a případné polyoly v nutriční tabulce. Nepřisuzujte označení bez cukru automaticky nulovou energetickou hodnotu celého receptu.</li><li>Přečtěte skladování, trvanlivost a upozornění. Uchovávejte sladidla mimo dosah dětí a zvířat.</li><li>Porovnejte celkovou cenu po dopravě a zvažte, zda skutečně potřebujete nové balení.</li></ol>",
        "<p>U potravin s více než 10 % přidaných polyolů stanovuje evropské nařízení upozornění na možné projímavé účinky při nadměrné konzumaci. Sledujte konkrétní výrobek a jeho pokyny. Při zdravotních omezeních, těhotenství, diabetu nebo výběru potravin pro děti řešte vhodnost individuálně s odborníkem; zde neuvádíme doporučené dávky. <a href=\"https://eur-lex.europa.eu/eli/reg/2011/1169/oj\">Nařízení EU 1169/2011, příloha III</a>.</p>",
        "<h2>Časté otázky</h2>",
        "<h3>Je nejlevnější erythritol automaticky nejlepší?</h3><p>Ne. Záleží na potřebném množství podle receptu, složení, výsledku při přípravě a dopravě. Cena za hmotnost je pouze jeden parametr.</p>",
        "<h3>Je směs se stévií zaměnitelná s erythritolem?</h3><p>Ne automaticky. Ověřte poměr náhrady konkrétní směsi a vliv na strukturu receptu. Nepřepočítávejte čisté koncentráty podle hmotnosti běžného cukru.</p>",
        "<h3>Musím kupovat sladidla kvůli fitness jídelníčku?</h3><p>Ne. Méně sladký recept, celé ovoce a běžné potraviny mohou být praktickým řešením bez speciálního doplňku.</p>",
        "<h3>Jak dlouho vydrží balení?</h3><p>Podle etikety, podmínek skladování a reálné spotřeby. Levnější velké balení nemusí být úsporou, pokud je nevyužijete.</p>",
        "<h2>Jak vzniká srovnání a odborné zdroje</h2>",
        "<p>Pracujeme s čerstvě načteným XML katalogem jediného prodejce. Zahrnujeme pouze výslovně pojmenované druhy a jednoznačnou hmotnost, odmítáme konfliktní identifikátory, známou nedostupnost, koncentrované varianty a nejasné směsi. V každé skupině zobrazujeme nejvýše tři kombinace rodiny a gramáže podle ceny za 100 g výrobku. Údaje nejsou test sladivosti ani ověření živého skladu. Xfit.cz může získat provizi z označených partnerských odkazů; výběr neurčuje provize.</p>",
        "<p>Další odborné informace: <a href=\"https://www.who.int/publications/i/item/9789240073616\">WHO, doporučení k nesacharidovým sladidlům (2023)</a>; <a href=\"https://food.ec.europa.eu/food-safety/labelling-and-nutrition/food-information-consumers-legislation/nutrition-labelling_en\">Evropská komise, nutriční značení</a>; <a href=\"https://xfit.cz/ctyri-zaludne-zdroje-cukru/\">jak správně číst obsah cukru v potravinách</a>.</p>",
    ]
    doc={"slug":SLUG,"title":"Erythritol, xylitol a sladidla na pečení: výběr a srovnání cen",
         "excerpt":"Jak vybrat sladidlo na pečení, kdy stačí méně sladký recept, porovnat balení a spočítat cenu skutečné náhrady cukru.",
         "content":"\n".join(parts)}
    check_document(doc,commercial=True)
    return doc

def prepare():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    base, sample = os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"]
    # Aggregate only; do not emit source rows, merchant URLs or campaign data.
    from collections import Counter
    coverage = Counter()
    for row in catalog["products"]:
        if re.search(r"\b(?:erythritol\w*|erytritol\w*|xylitol\w*|maltitol\w*|brezov\w* cuk\w*)\b", folded(row.get("title") or "")):
            category = folded(row.get("category") or "")
            kind = sweetener_kind(row)
            mass = mass_grams(row.get("title"))
            coverage[(category, kind or "excluded", "mass_eligible" if mass is not None and 50 <= mass <= 5000 else "mass_excluded")] += 1
    print(json.dumps({"state": "SWEETENER_CATEGORY_SCREEN", "counts": [[*k,v] for k,v in sorted(coverage.items())], "wordpress_writes": 0}))
    groups = shortlist(catalog, base, sample)
    print(json.dumps({"state": "SWEETENER_SOURCE_COVERAGE", "eligible_families":
                      {kind: len(rows) for kind, rows in groups.items()},
                      "actual_stock_verified": False, "wordpress_writes": 0}))
    doc = build_document(catalog, base, sample)
    PREPARED.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"state": "SWEETENER_COMPARISON_PREPARED", "cards": check_document(doc)["product_cards"],
                      "wordpress_writes": 0}))


def apply():
    # Build once using the same actual feed; validate age again before POST.
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    source = json.loads(PREPARED.read_text(encoding="utf-8"))
    expected = build_document(catalog, os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"])
    if source != expected:
        raise PublishError("Prepared sweetener document drifted")
    doc = validate_document(source)
    base = normalized_base()
    matches = wp_request(base, "posts?" + urlencode({"slug": SLUG, "context": "edit", "status": "any", "per_page": 10,
                    "_fields": "id,slug,status,content,link,title"}))
    if not isinstance(matches, list) or len(matches) > 1:
        raise PublishError("Unexpected sweetener slug lookup")
    if matches:
        post = matches[0]
        raw = (post.get("content") or {}).get("raw", "")
        if (post.get("slug") != SLUG or post.get("status") != "publish"
                or post.get("link") != URL or not isinstance(raw, str) or MARKER not in raw
                or article_visible(raw)[0] != article_visible(doc["content"])[0]
                or editorial_links(raw) != editorial_links(doc["content"])):
            raise PublishError("Existing sweetener post differs; no rewrite or automatic retry")
        verify_public(URL, doc["title"], doc["content"])
        print(json.dumps({"state": "unchanged_public_verified", "post_id": post["id"], "slug": SLUG,
                          "url": URL, "public_site_modified": False}))
        return
    result = publish(doc, live=True, new_only=True)
    if result.get("state") != "live_verified" or result.get("url") != URL or result.get("slug") != SLUG:
        raise PublishError("Sweetener permalink or release proof mismatch; no retry")
    # Verify exact authenticated affiliate hrefs as well as visible body.
    post = wp_request(base, "posts/" + str(result["post_id"]) + "?context=edit&_fields=id,slug,status,content")
    raw = (post.get("content") or {}).get("raw")
    if post.get("id") != result["post_id"] or post.get("slug") != SLUG or not isinstance(raw, str) or editorial_links(raw) != editorial_links(doc["content"]):
        raise PublishError("Sweetener authenticated destination readback mismatch")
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
        print("XFIT_SWEETENER_RELEASE_BLOCKED: " + type(exc).__name__)
        raise SystemExit(2)
