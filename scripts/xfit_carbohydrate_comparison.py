"""Catalog-bound breakfast carbohydrate choices, exact pack mass and model portion cost."""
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

SLUG = "xfit-os-maltodextrin-dextroza-sacharidy-porovnani"
URL = "https://xfit.cz/" + SLUG + "/"
CATALOG = Path("reports/private-greenmedical-catalog.json")
PREPARED = Path("reports/private-carbohydrate-comparison.json")
GROUPS = {
    "maltodextrin": "Maltodextrin",
    "dextrose": "Dextróza (glukóza)",
    "fructose": "Fruktóza",
}
PRICE_LIMIT = Decimal("1500")

def carbohydrate_kind(row):
    title = folded(row.get("title") or "")
    category = " ".join(re.findall(r"[a-z0-9]+", folded(row.get("category") or "")))
    if category != "jednoduche rychle sacharidy":
        return None
    if re.search(r"\b(?:gel\w*|tycink\w*|bar|kapsl\w*|tablet\w*|napoj\w*|gainer\w*|protein\w*|kofein\w*|caffeine|elektrolyt\w*|electrolyte\w*|smes\w*|blend|mix|set|balicek|multipack|vzorek|sample|ribose|riboz\w*|palatinoz\w*|isomaltuloz\w*)\b", title):
        return None
    kinds = [kind for kind, pattern in {
        "maltodextrin": r"\bmaltodextrin\b",
        "dextrose": r"\b(?:dextroz\w*|dextrose|glukoz\w*|glucose|hroznov\w* cuk\w*)\b",
        "fructose": r"\b(?:fruktoz\w*|fructose)\b",
    }.items() if re.search(pattern,title)]
    return kinds[0] if len(kinds)==1 else None


def shortlist(catalog, base, sample):
    if catalog.get("merchant") != "namaximum.cz" or catalog.get("merchant_match") is not True:
        raise PublishError("Carbohydrate comparison requires verified merchant")
    items = catalog.get("products")
    if not isinstance(items, list) or len(items) > MAX_FULL_CATALOG_SCAN:
        raise PublishError("Unexpected catalog inventory")
    # Resolve duplicate identities before applying price or availability limits.
    # Contradictory variants cannot be silently promoted as the cheapest deal.
    records, identities = [], defaultdict(list)
    for row in items:
        kind = carbohydrate_kind(row)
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
        family = (urlsplit(row["source_url"]).path.rstrip("/"), row["mass"])
        prior = grouped[row["kind"]].get(family)
        if prior is None or (row["unit_price"], row["price"], row["id"]) < (prior["unit_price"], prior["price"], prior["id"]):
            grouped[row["kind"]][family] = row
    return {kind: sorted(rows.values(), key=lambda r: (r["unit_price"], r["price"], r["title"], r["id"]))
            for kind, rows in grouped.items()}


MODEL_PURCHASE_MASS = 1000

def whole_pack_cost(row):
    """Same-product package count, cost and remainder for a price-only model."""
    packs = (MODEL_PURCHASE_MASS + row["mass"] - 1) // row["mass"]
    return packs, packs * row["price"], packs * row["mass"] - MODEL_PURCHASE_MASS

def category_nav(groups):
    """Show price minima only for the offers visitors can actually see."""
    tiles = []
    for kind, heading in GROUPS.items():
        rows = groups[kind][:3]
        if not rows:
            continue
        pack = min(row["price"] for row in rows)
        portion = min((row["price"] * 30 / row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for row in rows)
        unit = min(row["unit_price"] for row in rows)
        checkout = min(whole_pack_cost(row)[1] for row in rows)
        count = len(rows)
        count_label = "1 nabídka" if count == 1 else str(count) + " nabídky"
        tiles.append(
            '<a data-xfit-carbohydrate-kind="' + kind + '" data-google-vignette="false" href="#xfit-carbohydrate-compare-' + kind + '" '
            'style="display:block;box-sizing:border-box;min-width:0;min-height:132px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.45;">'
            '<strong style="display:block;color:#115e59;">' + heading + '</strong>'
            '<span style="display:block;margin:4px 0;font-size:.9em;">Balení od <strong data-xfit-pack-min="true">' + money(pack) + '</strong></span>'
            '<span style="display:block;font-size:.9em;">100 g od <strong data-xfit-unit-min="true">' + money(unit) + '</strong></span>'
            '<span style="display:block;color:#115e59;">30 g od <strong data-xfit-portion-min="true">' + money(portion) + '</strong></span>'
            '<span style="display:block;font-size:.9em;">Nákup alespoň 1 kg od <strong data-xfit-checkout-nav-min="true">' + money(checkout) + '</strong></span>'
            '<span style="display:block;margin-top:6px;font-size:.85em;">' + count_label + ' <span aria-hidden="true">→</span></span></a>'
        )
    return ('<nav id="xfit-carbohydrate-nav" class="google-anno-skip" aria-label="Druhy sacharidových prášků" style="box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
            '<p style="margin:0 0 8px;"><strong>Vyberte druh sacharidů a porovnejte cenu</strong></p>'
            '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:8px;max-width:100%;">' + ''.join(tiles) + '</div>'
            '<p style="margin:10px 0 0;font-size:.9em;">Minima platí pro zobrazené nabídky, nemusí patřit stejnému výrobku. Model 30 g a nákup alespoň 1 kg jsou pouze cenové scénáře, nikoli doporučená spotřeba ani ověřený obsah sacharidů. Ceny bez dopravy; skutečný sklad neověřen.</p></nav>')


def group_overview(rows, kind, start):
    """Compare exactly the selected packages; distinguish upfront and unit price."""
    minimum = min(row["price"] for row in rows)
    tiles = []
    for index, row in enumerate(rows, start):
        title = html.escape(row["title"])
        packs, checkout, remaining = whole_pack_cost(row)
        badge = (" · nejnižší cena balení ve výběru" if row["price"] == minimum else "")
        tiles.append(
            '<a data-xfit-carbohydrate-compare="' + str(index) + '" data-google-vignette="false" href="#xfit-carbohydrate-offer-' + str(index) +
            '" style="display:block;box-sizing:border-box;min-width:0;min-height:110px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong data-xfit-compare-title style="display:block;color:#115e59;">' + title + '</strong>'
            '<span data-xfit-compare-pack style="display:block;margin:4px 0;font-size:.9em;">' + str(row["mass"]) + ' g · ' + money(row["price"]) + ' za balení' + badge + '</span>'
            '<strong data-xfit-compare-unit style="display:block;font-size:1.2em;color:#115e59;">' + money(row["unit_price"]) + ' / 100 g výrobku</strong>'
            '<span data-xfit-compare-portion style="display:block;margin:4px 0;font-size:.9em;">30 g: '+money((row["price"]*30/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+'</span>'
            '<span data-xfit-compare-month style="display:block;font-size:.85em;">10 × 30 g: '+money((row["price"]*300/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (spotřebované množství)</span>'
            '<span data-xfit-carb-checkout style="display:block;font-weight:700;font-size:.9em;">Nákup alespoň 1 kg: '+money(checkout)+'</span>'
            '<span data-xfit-carb-packs style="display:block;font-size:.85em;">Balení: '+str(packs)+' · zůstane '+str(remaining)+' g</span>'
            '<span style="display:block;font-size:.85em;color:#33453e;margin-top:4px;">Detail varianty <span aria-hidden="true">→</span></span></a>'
        )
    winner = min(range(len(rows)), key=lambda i: (whole_pack_cost(rows[i])[1], rows[i]["price"], i))
    best = rows[winner]
    return (
        '<section id="xfit-carbohydrate-compare-' + kind + '" class="google-anno-skip" aria-label="Rychlé cenové porovnání" style="scroll-margin-top:100px;box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
        '<p style="margin:0 0 8px;"><strong>' + str(len(rows)) + ' vybraných nabídek · od ' + money(rows[0]["unit_price"]) + ' za 100 g</strong></p>'
        '<p style="margin:0 0 12px;font-size:.9em;">10 × 30 g: cena spotřeby. Pro modelový nákup alespoň 1 kg počítáme celá balení stejného výrobku. Model není dávkování; různé druhy sacharidů nesrovnáváme podle účinku. Bez dopravy.</p>'
        '<p data-xfit-carb-best-checkout style="padding:10px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><strong>Nejnižší útrata za alespoň 1 kg v této skupině:</strong> <a data-google-vignette="false" href="#xfit-carbohydrate-offer-'+str(start+winner)+'">'+html.escape(best["title"])+'</a> · <strong data-xfit-carb-checkout-min>'+money(whole_pack_cost(best)[1])+'</strong>. Jen mezi zobrazenými variantami.</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;max-width:100%;box-sizing:border-box;">' + ''.join(tiles) + '</div></section>'
    )


def build_document(catalog, base, sample):
    groups=shortlist(catalog,base,sample)
    if sum(bool(rows) for rows in groups.values()) < 2:
        raise PublishError("Need two distinct eligible food families with exact mass")
    parts=[
        '<p><strong>Maltodextrin nebo dextróza na sport?</strong> Pro krátký rekreační trénink většinou nepotřebujete speciální sacharidový prášek. Při dlouhé a náročné vytrvalostní aktivitě může být praktickou součástí plánovaného příjmu energie. Nejdříve rozhodněte, zda jej vůbec potřebujete, potom srovnejte cenu, složení a toleranci.</p>',
        catalog_retrieval_notice(catalog),
        '<p><strong>Rozsah:</strong> katalog jednoho prodejce NaMaximum.cz; ceny bez dopravy a poplatků. Porovnáváme hmotnost výrobku, nikoli laboratorně ověřené množství sacharidů. Z názvu neodvozujeme čistotu, glykemický index, obsah elektrolytů ani vhodnost pro konkrétního člověka.</p>',
        '<div class="google-anno-skip" style="border:1px solid #b9d1c8;border-radius:12px;padding:12px;background:#f4f9f6;color:#172d26;"><p style="margin:0 0 8px;"><strong>Nejdříve si vyberte situaci:</strong></p><nav aria-label="Výběr podle tréninku" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:8px;"><a data-google-vignette="false" href="#xfit-carb-short" style="display:block;min-height:44px;padding:12px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;color:#115e59;">Krátký trénink – bez nákupu</a><a data-google-vignette="false" href="#xfit-carb-endurance" style="display:block;min-height:44px;padding:12px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;color:#115e59;">Dlouhá zátěž – plán příjmu</a><a data-google-vignette="false" href="#xfit-carbohydrate-nav" style="display:block;min-height:44px;padding:12px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;color:#115e59;">Porovnat balení a ceny</a></nav></div>',
        category_nav(groups),
        '<h2>Jak rozhodnout mezi malým a velkým balením</h2>',
        '<p>Modelově: 500 g za 100 Kč vychází na 20 Kč za 100 g a 6 Kč za 30 g. Kilogram za 160 Kč vychází na 16 Kč za 100 g a 4,80 Kč za 30 g. Menší balení může být lepší pro vyzkoušení tolerance. Příklady nejsou aktuálními nabídkami ani návodem k dávkování.</p>',
    ]
    n=0
    for kind,heading in GROUPS.items():
        if not groups[kind]:
            continue
        parts += ['<h2 id="xfit-carbohydrate-'+kind+'">'+heading+' – katalogové nabídky</h2>',
                  '<p>Porovnejte hmotnost balení, cenu a úplnou etiketu. Nejde o pořadí podle sportovního účinku.</p>']
        selected = groups[kind][:3]
        parts += [group_overview(selected, kind, n+1), '<div class="xfit-carbohydrate-card-grid google-anno-skip" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;max-width:100%;box-sizing:border-box;">']
        for item in selected:
            n+=1
            title=html.escape(item["title"])
            attr=html.escape(item["title"],quote=True)
            pic=('<p><img src="'+html.escape(item["image"],quote=True)+'" alt="'+attr+'" loading="lazy" width="120" height="120" style="display:block;margin:0 auto;width:120px;height:120px;max-width:100%;object-fit:contain;" /></p>' if item["image"] else "")
            parts.append('<article class="xfit-product-card" id="xfit-carbohydrate-offer-'+str(n)+'" style="display:flex;flex-direction:column;min-width:0;box-sizing:border-box;scroll-margin-top:100px;border:1px solid #b9d1c8;border-radius:12px;padding:12px;margin:0;background:#fff;color:#172d26;overflow-wrap:anywhere;">'
                '<h3 style="font-size:1.05rem;line-height:1.35;margin:0 0 8px;color:#172d26;">'+title+'</h3>'+pic+
                '<p><strong style="font-size:1.25em;color:#115e59;">'+money(item["price"])+'</strong> za balení '+str(item["mass"])+' g.</p>'
                '<p><strong>'+money(item["unit_price"])+'</strong> za 100 g suchého výrobku. Model 30 g: '+money((item["price"]*30/item["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (bez dalších surovin).</p>'
                '<p>'+delivery_note(item)+'</p>'
                '<p><small>Partnerský odkaz · Xfit.cz může získat provizi · NaMaximum.cz · nová karta.</small></p>'
                '<p style="margin:auto 0 0;padding-top:8px;"><a href="'+html.escape(item["affiliate_url"],quote=True)+'" rel="sponsored nofollow noopener noreferrer" target="_blank" aria-label="Ověřit cenu a etiketu: '+attr+' (nová karta)" style="display:block;min-height:44px;box-sizing:border-box;padding:12px 10px;text-align:center;line-height:1.4;text-decoration:none;background-color:#116a70;color:#ffffff;border-radius:8px;font-weight:700;">Ověřit cenu a etiketu</a></p></article>')
        parts.append('</div><p><a data-google-vignette="false" href="#xfit-carbohydrate-compare-'+kind+'" style="display:inline-block;padding:12px 0;">Zpět na cenový přehled</a> · <a data-google-vignette="false" href="#xfit-carbohydrate-nav" style="display:inline-block;padding:12px 0;">Vybrat jiný druh</a></p>')
    parts += [
        "<h2 id=\"xfit-carb-short\">Kdy sacharidový prášek vůbec nepotřebujete</h2>",
        "<p>Pokud jdete na běžný trénink v posilovně, krátký běh nebo procházku, často postačí normální jídlo a voda podle potřeby. Prášek není podmínkou růstu svalů, hubnutí ani dobré kondice. Jestli vám vyhovuje svačina před sportem a běžné jídlo po něm, nezačínejte nákupem doplňku.</p>",
        "<p>Nejdříve si ujasněte, co vám v praxi chybí: nestíháte se najíst, při dlouhé aktivitě nemáte kde koupit jídlo, nebo jen hledáte levnější formu stejné suroviny? V prvních dvou případech může být praktická přenosná svačina či sportovní nápoj. V posledním případě porovnejte také obyčejné potraviny a cenu dopravy.</p>",
        "<h2 id=\"xfit-carb-endurance\">Sacharidy při delším běhu, cyklistice a sportu</h2>",
        "<p>Australský institut sportu (AIS) rozlišuje příjem sacharidů podle délky a náročnosti zátěže. Pro vytrvalostní výkon trvající přibližně jednu až dvě a půl hodiny uvádí orientační rozpětí 30–60 g sacharidů za hodinu. Není to univerzální dávka výrobku ani povinnost pro rekreační aktivitu. Pro kratší lehký pohyb často není zvláštní doplňování potřebné.</p>",
        "<p>Plán pro dlouhý závod zkoušejte při tréninku, ne poprvé v den závodu. Zohledněte jídlo, pití, intenzitu, podmínky, možnosti občerstvení a vlastní zažívání. Pro velmi dlouhé výkony či vyšší příjem se obraťte na sportovního nutričního specialistu; vyšší množství není automaticky lepší. <a href=\"https://www.ausport.gov.au/ais/nutrition/supplements/group_a/sports-foods2/sports-drink/how-and-when-do-i-use-it\">Doporučení AIS pro sportovní nápoje</a>.</p>",
        "<h2>Maltodextrin, dextróza a fruktóza: jaký je rozdíl?</h2>",
        "<p><strong>Maltodextrin:</strong> směs kratších řetězců vznikajících štěpením škrobu. Označení DE popisuje vlastnost zpracování, ale samo neposkytuje spolehlivý návod k načasování příjmu nebo předpovědi krevního cukru. Neberte číslo DE jako automatické pořadí kvality. Zkontrolujte původ suroviny, přísady a návod výrobce.</p>",
        "<p><strong>Dextróza:</strong> označení glukózy, jednoduchého cukru. Název neposkytuje záruku, že výrobek obsahuje přesně 100 g sacharidů na 100 g prášku; například různé formy mohou zahrnovat vodu. Pro srovnání potřebujete výživovou tabulku konkrétní varianty.</p>",
        "<p><strong>Fruktóza:</strong> další jednoduchý cukr. Není automaticky zdravější než běžný cukr. Ve sportovní výživě může být součástí kombinovaných zdrojů sacharidů, ale samostatná fruktóza není univerzální náhradou všech ostatních zdrojů. Tolerance se liší. Nezaměňujte čistý prášek s ovocem, které obsahuje další složky.</p>",
        "<p>Všechny tři skupiny zde řadíme samostatně, protože jejich použití se může lišit. Nesrovnáváme je podle domnělé rychlosti vstřebávání, údajných účinků na svaly nebo slibů výrobce. Začínáte-li s vytrvalostní výživou, můžete nejprve vyzkoušet běžné jídlo či hotový sportovní nápoj s jasnou etiketou.</p>",
        "<h2>Jak přepočítat cenu skutečných sacharidů</h2>",
        "<p>Na kartách vidíte cenu 100 g výrobku, nikoli cenu 100 g čistých sacharidů. Pokud etiketa uvádí například 90 g sacharidů na 100 g, pak 30 g výrobku obsahuje 27 g sacharidů. Pro modelových 30 g skutečných sacharidů by bylo potřeba 33,33 g takového výrobku. Toto je pouze aritmetický příklad, ne doporučení ke konzumaci.</p>",
        "<div class=\"google-anno-skip\" style=\"padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#f4f9f6;color:#172d26;\"><p><strong>Model A:</strong> 1 kg za 180 Kč, 90 g sacharidů na 100 g. Cena 100 g výrobku je 18 Kč; cena 100 g sacharidů 20 Kč.</p><p><strong>Model B:</strong> 1 kg za 210 Kč, 100 g sacharidů na 100 g. Cena 100 g sacharidů je 21 Kč.</p><p>Vzorec: cena balení ÷ celkové gramy sacharidů × 100. U obou příkladů ověřte, zda etiketa skutečně uvádí příslušné množství; nejde o hodnoty zobrazených výrobků.</p></div>",
        "<p>Započítejte poštovné. Pokud objednáte jediné balení za 180 Kč s dopravou za 80 Kč, zaplatíte celkem 260 Kč. U kilogramu s 90% obsahem sacharidů je to přibližně 28,89 Kč za 100 g sacharidů. Výsledek se může výrazně lišit od samotné ceny prášku.</p>",
        "<h2>Praktický checklist před nákupem a použitím</h2>",
        "<ol><li>Zapište si zamýšlený sport, délku aktivity a běžně dostupné jídlo. Pokud nemáte konkrétní důvod k nákupu, nic nekupujte.</li><li>Na etiketě zkontrolujte celkové sacharidy, z toho cukry, složení, alergeny a doporučený způsob přípravy. Prášek není automaticky kompletní sportovní nápoj s elektrolyty.</li><li>Ověřte gramáž a cenu konkrétní varianty, náklady dopravy, skladování a trvanlivost. Nevybírejte velké balení, pokud nevíte, zda vám vyhovuje.</li><li>Řiďte se návodem výrobce a nepřekračujte jeho omezení. Nezkoušejte neznámou kombinaci během závodu. Pro soutěžní sport ověřte také riziko kontaminace a pravidla antidopingu.</li></ol>",
        "<p>Při diabetu, poruchách metabolismu, dietních omezeních nebo zažívacích problémech neberte obecný článek jako individuální doporučení. Změny příjmu sacharidů při sportu řešte s odborníkem, který zná váš zdravotní stav a léčbu. Průvodce je určen dospělým a není návodem k léčbě.</p>",
        "<h2>Co dalšího má smysl pořídit?</h2>",
        "<p>Vodu můžete nosit v běžné vhodné láhvi; pokud žádnou nemáte, podívejte se na <a href=\"https://xfit.cz/xfit-os-sejkry-a-sportovni-lahve/\">srovnání sportovních lahví a šejkrů</a>. Zdroje sacharidů pro každodenní jídelníček najdete i v běžných obilovinách, pečivu nebo ovoci. Pokud řešíte snídani, použijte <a href=\"https://xfit.cz/xfit-os-snidane-instantni-kase-porovnani/\">porovnání kaší a vloček</a>. Nejsou náhradou individuálního plánu závodu.</p>",
        "<h2>Časté otázky</h2>",
        "<h3>Je maltodextrin nutný po posilování?</h3><p>Ne. Při běžném tréninku může postačovat normální jídlo. Potřeba rychlého doplnění sacharidů závisí mimo jiné na celkovém tréninkovém plánu a čase do další zátěže.</p>",
        "<h3>Je dextróza totéž co sportovní iontový nápoj?</h3><p>Ne. Samostatný zdroj sacharidů nemusí obsahovat elektrolyty. Ověřte kompletní složení nápoje i vlastní potřebu tekutin.</p>",
        "<h3>Kolik stojí deset modelových přídavků?</h3><p>Při 30 g výrobku na jedno modelové použití jde o 300 g. Vynásobte cenu 100 g třemi. Nejde o nákup celých balení ani doporučený počet použití.</p>",
        "<h3>Vyplatí se nejlevnější kilogram?</h3><p>Pouze pokud vám výrobek svým složením a tolerancí vyhovuje a spotřebujete jej. Zohledněte dostupnost potřebné varianty a celkovou cenu po dopravě.</p>",
        "<h2>Metodika a zdroje</h2>",
        "<p>Pracujeme s čerstvým XML katalogem jednoho prodejce, explicitním druhem a jednoznačnou hmotností. Vyřazujeme nejasná balení, směsi více druhů, konfliktní identifikátory a známou nedostupnost. V každé skupině zobrazujeme nejvýše tři kombinace rodiny a gramáže podle ceny za 100 g výrobku. Jde o výběr cen, nikoli fyzický test ani celý trh. Partnerské odkazy jsou označeny a Xfit.cz může získat provizi.</p>",
        "<p>Odborný kontext poskytuje <a href=\"https://www.ausport.gov.au/ais/nutrition/supplements/group_a/sports-foods2/sports-drink\">Australian Institute of Sport: sportovní nápoje</a> a <a href=\"https://pmc.ncbi.nlm.nih.gov/articles/PMC6628334/\">přehled výživy vytrvalostních sportovců (2019)</a>. Pro výpočet z etiket viz <a href=\"https://food.ec.europa.eu/food-safety/labelling-and-nutrition/food-information-consumers-legislation/nutrition-labelling_en\">pravidla nutričního značení Evropské komise</a>.</p>",
    ]
    doc={"slug":SLUG,"title":"Maltodextrin, dextróza a fruktóza na sport: výběr a srovnání cen",
         "excerpt":"Kdy potřebujete sacharidy při sportu, kdy stačí jídlo a voda, jak srovnat maltodextrin, dextrózu a fruktózu podle balení a ceny 100 g.",
         "content":"\n".join(parts)}
    check_document(doc,commercial=True)
    return doc

def prepare():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    base, sample = os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"]
    groups = shortlist(catalog, base, sample)
    print(json.dumps({"state": "CARBOHYDRATE_SOURCE_COVERAGE", "eligible_families":
                      {kind: len(rows) for kind, rows in groups.items()},
                      "actual_stock_verified": False, "wordpress_writes": 0}))
    doc = build_document(catalog, base, sample)
    PREPARED.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"state": "CARBOHYDRATE_COMPARISON_PREPARED", "cards": check_document(doc)["product_cards"],
                      "wordpress_writes": 0}))


def apply():
    # Build once using the same actual feed; validate age again before POST.
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    source = json.loads(PREPARED.read_text(encoding="utf-8"))
    expected = build_document(catalog, os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"])
    if source != expected:
        raise PublishError("Prepared carbohydrate document drifted")
    doc = validate_document(source)
    base = normalized_base()
    matches = wp_request(base, "posts?" + urlencode({"slug": SLUG, "context": "edit", "status": "any", "per_page": 10,
                    "_fields": "id,slug,status,content,link,title"}))
    if not isinstance(matches, list) or len(matches) > 1:
        raise PublishError("Unexpected carbohydrate slug lookup")
    if matches:
        post = matches[0]
        raw = (post.get("content") or {}).get("raw", "")
        if (post.get("slug") != SLUG or post.get("status") != "publish"
                or post.get("link") != URL or not isinstance(raw, str) or MARKER not in raw
                or article_visible(raw)[0] != article_visible(doc["content"])[0]
                or editorial_links(raw) != editorial_links(doc["content"])):
            raise PublishError("Existing carbohydrate post differs; no rewrite or automatic retry")
        verify_public(URL, doc["title"], doc["content"])
        print(json.dumps({"state": "unchanged_public_verified", "post_id": post["id"], "slug": SLUG,
                          "url": URL, "public_site_modified": False}))
        return
    result = publish(doc, live=True, new_only=True)
    if result.get("state") != "live_verified" or result.get("url") != URL or result.get("slug") != SLUG:
        raise PublishError("Carbohydrate permalink or release proof mismatch; no retry")
    # Verify exact authenticated affiliate hrefs as well as visible body.
    post = wp_request(base, "posts/" + str(result["post_id"]) + "?context=edit&_fields=id,slug,status,content")
    raw = (post.get("content") or {}).get("raw")
    if post.get("id") != result["post_id"] or post.get("slug") != SLUG or not isinstance(raw, str) or editorial_links(raw) != editorial_links(doc["content"]):
        raise PublishError("Carbohydrate authenticated destination readback mismatch")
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
        print("XFIT_CARBOHYDRATE_RELEASE_BLOCKED: " + type(exc).__name__)
        raise SystemExit(2)
