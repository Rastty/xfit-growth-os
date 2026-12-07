"""Catalog-bound whole nuts and seeds, exact pack and recipe cost."""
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

SLUG = "xfit-os-orechy-a-seminka-porovnani"
URL = "https://xfit.cz/" + SLUG + "/"
CATALOG = Path("reports/private-greenmedical-catalog.json")
PREPARED = Path("reports/private-nuts_seeds-comparison.json")
GROUPS = {
    "almond": "Mandle",
    "cashew": "Kešu",
    "walnut": "Vlašské ořechy",
    "hazelnut": "Lískové ořechy",
    "pecan": "Pekanové ořechy",
    "macadamia": "Makadamové ořechy",
    "peanut": "Arašídy",
    "pistachio": "Pistáciová jádra",
    "chia": "Chia semínka",
    "pumpkin": "Dýňová semínka loupaná",
    "sunflower": "Slunečnicová semínka",
    "hemp": "Konopná semínka loupaná",
    "flax": "Lněná semínka",
}
PRICE_LIMIT = Decimal("1500")

def nuts_seeds_kind(row):
    title = folded(row.get("title") or "")
    category = folded(row.get("category") or "")
    if category.strip() != "orechy a seminka":
        return None
    if re.search(r"\b(?:masl\w*|butter|tahini|past\w*|krem\w*|olej\w*|oil|prasek|prask\w*|powder\w*|mouk\w*|flour|protein\w*|kapsl\w*|tablet\w*|mix|smes\w*|balicek|multipack|vzorek|set|\d+\s*ks|neloupan\w*|skorap\w*|in-shell)\b", title):
        return None
    # Compare named species, not mixtures, supplements or pastes.
    # Require explicit edible kernels for pistachio, pumpkin and hemp.
    kinds = [kind for kind, pattern in {
        "almond": r"\b(?:mandl\w*|almonds?)\b",
        "cashew": r"\b(?:kesu|cashews?)\b",
        "walnut": r"\b(?:vlassk\w* orech\w*|walnuts?)\b",
        "hazelnut": r"\b(?:liskov\w* orech\w*|hazelnuts?)\b",
        "pecan": r"\b(?:pekan\w*|pecans?)\b",
        "macadamia": r"\b(?:makadam\w*|macadamia\w*)\b",
        "peanut": r"\b(?:arasid\w*|peanuts?)\b",
        "pistachio": r"\b(?:pistaci\w*|pistachio\w*)\b",
        "chia": r"\bchia\b",
        "pumpkin": r"\b(?:dynov\w*|pumpkin)\b",
        "sunflower": r"\b(?:slunecnic\w*|sunflower)\b",
        "hemp": r"\b(?:konopn\w*|hemp)\b",
        "flax": r"\b(?:lnen\w*|flaxseed\w*|linseed\w*)\b",
    }.items() if re.search(pattern,title)]
    if len(kinds)!=1:
        return None
    if kinds[0] in ("pistachio","pumpkin","hemp") and not re.search(r"\b(?:jadr\w*|loupan\w*|kernels?|hulled|shelled)\b",title):
        return None
    return kinds[0]


def shortlist(catalog, base, sample):
    if catalog.get("merchant") != "namaximum.cz" or catalog.get("merchant_match") is not True:
        raise PublishError("Nuts and seeds comparison requires verified merchant")
    items = catalog.get("products")
    if not isinstance(items, list) or len(items) > MAX_FULL_CATALOG_SCAN:
        raise PublishError("Unexpected catalog inventory")
    # Resolve duplicate identities before applying price or availability limits.
    # Contradictory variants cannot be silently promoted as the cheapest deal.
    records, identities = [], defaultdict(list)
    for row in items:
        kind = nuts_seeds_kind(row)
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


def category_nav(groups):
    """Two clear food families; minima refer only to visible offers."""
    sections = []
    seed_kinds = {"chia", "pumpkin", "sunflower", "hemp", "flax"}
    for label, seeds in (("Ořechy a arašídy", False), ("Semínka", True)):
        tiles = []
        for kind, heading in GROUPS.items():
            rows = groups[kind][:3]
            if not rows or (kind in seed_kinds) != seeds:
                continue
            pack = min(row["price"] for row in rows)
            unit = min(row["unit_price"] for row in rows)
            portion = min((row["price"] * 10 / row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for row in rows)
            count = len(rows)
            count_label = "1 nabídka" if count == 1 else str(count) + " nabídky"
            tiles.append(
                '<a data-xfit-nuts-kind="' + kind + '" data-google-vignette="false" href="#xfit-nuts-compare-' + kind + '" '
                'style="display:block;box-sizing:border-box;min-width:0;min-height:110px;padding:10px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
                '<strong style="display:block;color:#115e59;">' + heading + '</strong>'
                '<span style="display:block;margin:4px 0;font-size:.85em;">Balení od <strong data-xfit-pack-min="true">' + money(pack) + '</strong></span>'
                '<span style="display:block;font-size:.85em;">100 g od <strong data-xfit-unit-min="true">' + money(unit) + '</strong></span>'
                '<span style="display:block;font-size:.9em;color:#115e59;">10 g od <strong data-xfit-portion-min="true">' + money(portion) + '</strong></span>'
                '<span style="display:block;margin-top:4px;font-size:.82em;">' + count_label + ' <span aria-hidden="true">→</span></span></a>'
            )
        if tiles:
            sections.append('<div role="group" aria-label="' + label + '"><p style="margin:12px 0 6px;"><strong>' + label + '</strong></p>'
                '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,140px),1fr));gap:8px;max-width:100%;">' + ''.join(tiles) + '</div></div>')
    return ('<nav id="xfit-nuts-nav" class="google-anno-skip" aria-label="Druhy ořechů a semínek" style="scroll-margin-top:100px;box-sizing:border-box;max-width:100%;margin:12px 0;padding:10px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
            '<p style="margin:0;"><strong>Vyberte surovinu a rozpočet na recept</strong></p>' + ''.join(sections) +
            '<p style="margin:10px 0 0;font-size:.9em;">Minima jsou ze zobrazených nabídek a nemusí patřit stejnému výrobku. Model 10 g je přísada do receptu, nikoli doporučená dávka. Ceny z jednoho obchodu bez dopravy; skutečný sklad není potvrzen.</p></nav>')


RECIPE_MASS = 300

def whole_pack_cost(row):
    """Cost of buying at least 300 g of a single displayed variant."""
    packs = (RECIPE_MASS + row["mass"] - 1) // row["mass"]
    return packs, packs * row["price"], packs * row["mass"] - RECIPE_MASS


def group_overview(rows, kind, start):
    """Compare exactly the selected packages; distinguish upfront and unit price."""
    minimum = min(row["price"] for row in rows)
    tiles = []
    for index, row in enumerate(rows, start):
        title = html.escape(row["title"])
        packs, checkout, remaining = whole_pack_cost(row)
        badge = (" · nejnižší cena balení ve výběru" if row["price"] == minimum else "")
        tiles.append(
            '<a data-xfit-nuts-compare="' + str(index) + '" data-google-vignette="false" href="#xfit-nuts-offer-' + str(index) +
            '" style="display:block;box-sizing:border-box;min-width:0;min-height:110px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong data-xfit-compare-title style="display:block;color:#115e59;">' + title + '</strong>'
            '<span data-xfit-compare-pack style="display:block;margin:4px 0;font-size:.9em;">' + str(row["mass"]) + ' g · ' + money(row["price"]) + ' za balení' + badge + '</span>'
            '<strong data-xfit-compare-unit style="display:block;font-size:1.2em;color:#115e59;">' + money(row["unit_price"]) + ' / 100 g výrobku</strong>'
            '<span data-xfit-compare-portion style="display:block;margin:4px 0;font-size:.9em;">10 g: '+money((row["price"]*10/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+'</span>'
            '<span data-xfit-compare-yield style="display:block;font-size:.85em;">Celých přídavků po 10 g: '+str(row["mass"]//10)+'</span>'
            '<span data-xfit-recipe-consumption style="display:block;font-size:.85em;">300 g spotřeby: '+money((row["price"]*RECIPE_MASS/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+'</span>'
            '<strong data-xfit-recipe-checkout style="display:block;font-size:.9em;">Nákup alespoň 300 g: '+money(checkout)+'</strong>'
            '<span data-xfit-recipe-packs style="display:block;font-size:.85em;">Balení: '+str(packs)+' · zůstane '+str(remaining)+' g</span>'
            '<span style="display:block;font-size:.85em;color:#33453e;margin-top:4px;">Detail varianty <span aria-hidden="true">→</span></span></a>'
        )
    winner = min(range(len(rows)), key=lambda i: (whole_pack_cost(rows[i])[1], rows[i]["price"], i))
    best = rows[winner]
    return (
        '<section id="xfit-nuts-compare-' + kind + '" class="google-anno-skip" aria-label="Rychlé cenové porovnání" style="scroll-margin-top:100px;box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
        '<p style="margin:0 0 8px;"><strong>' + str(len(rows)) + ' vybraných nabídek · od ' + money(rows[0]["unit_price"]) + ' za 100 g</strong></p>'
        '<p style="margin:0 0 12px;font-size:.9em;">'+GROUPS[kind]+': model 30 přídavků po 10 g, nikoli doporučená dávka. Spotřeba je poměrná cena; nákup počítá celá balení stejné varianty bez dopravy a dalších surovin.</p>'
        '<p data-xfit-recipe-best style="padding:10px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><strong>Nejnižší útrata za alespoň 300 g:</strong> <a data-google-vignette="false" href="#xfit-nuts-offer-'+str(start+winner)+'">'+html.escape(best["title"])+'</a> · <strong data-xfit-recipe-min>'+money(whole_pack_cost(best)[1])+'</strong>. Pouze ze zobrazených variant tohoto druhu; ověřte složení.</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;max-width:100%;box-sizing:border-box;">' + ''.join(tiles) + '</div></section>'
    )


def build_document(catalog, base, sample):
    groups=shortlist(catalog,base,sample)
    if len({urlsplit(row['source_url']).path.rstrip('/') for rows in groups.values() for row in rows}) < 2:
        raise PublishError("Need two distinct eligible food families with exact mass")
    parts=[
        '<p><strong>Jak vybrat ořechy a semínka?</strong> Zvolte konkrétní druh podle chuti a použití, ověřte složení a teprve poté porovnejte gramáž a cenu. Pokud máte doma vyhovující surovinu, nepotřebujete další. Níže najdete katalogové nabídky s cenou balení, 100 g a modelového přídavku 10 g do jídla.</p>',
        catalog_retrieval_notice(catalog),
        '<p><strong>Rozsah:</strong> katalog jednoho prodejce NaMaximum.cz; ceny bez dopravy a poplatků. Porovnáváme vždy stejný pojmenovaný druh, nikoli výživovou hodnotu různých druhů. Pražené, solené a ochucené varianty se mohou lišit; čtěte úplný název a etiketu. Pasty, směsi, prášky, doplňky a nejasná balení nezahrnujeme. Deset gramů je pouze výpočet ceny, nikoli doporučená denní dávka.</p>',
        category_nav(groups),
        '<h2>Jak rozhodnout mezi malým a velkým balením</h2>',
        '<p>Modelově: 200 g za 80 Kč znamená 40 Kč za 100 g a 4 Kč za 10 g. Balení 500 g za 150 Kč vychází na 30 Kč za 100 g a 3 Kč za 10 g. Větší balení se vyplatí jen tehdy, když ho spotřebujete. Čísla jsou modelové příklady, nikoli ceny aktuálních produktů.</p>',
    ]
    n=0
    for kind,heading in GROUPS.items():
        if not groups[kind]:
            continue
        parts += ['<h2 id="xfit-nuts-'+kind+'">'+heading+' – katalogové nabídky</h2>',
                  '<p>Porovnejte gramáž a cenu; ověřte způsob zpracování, přidanou sůl, ochucení a složení konkrétní varianty.</p>']
        selected = groups[kind][:3]
        parts += [group_overview(selected, kind, n+1), '<div class="xfit-nuts-card-grid google-anno-skip" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;max-width:100%;box-sizing:border-box;">']
        for item in selected:
            n+=1
            title=html.escape(item["title"])
            attr=html.escape(item["title"],quote=True)
            pic=('<p><img src="'+html.escape(item["image"],quote=True)+'" alt="'+attr+'" loading="lazy" width="120" height="120" style="display:block;margin:0 auto;width:120px;height:120px;max-width:100%;object-fit:contain;" /></p>' if item["image"] else "")
            parts.append('<article class="xfit-product-card" id="xfit-nuts-offer-'+str(n)+'" style="display:flex;flex-direction:column;min-width:0;box-sizing:border-box;scroll-margin-top:100px;border:1px solid #b9d1c8;border-radius:12px;padding:12px;margin:0;background:#fff;color:#172d26;overflow-wrap:anywhere;">'
                '<h3 style="font-size:1.05rem;line-height:1.35;margin:0 0 8px;color:#172d26;">'+title+'</h3>'+pic+
                '<p><strong style="font-size:1.25em;color:#115e59;">'+money(item["price"])+'</strong> za balení '+str(item["mass"])+' g.</p>'
                '<p><strong>'+money(item["unit_price"])+'</strong> za 100 g výrobku. Modelový přídavek 10 g: '+money((item["price"]*10/item["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (bez dalších surovin).</p>'
                '<p>'+delivery_note(item)+'</p>'
                '<p><small>Partnerský odkaz · Xfit.cz může získat provizi · NaMaximum.cz · nová karta.</small></p>'
                '<p style="margin:auto 0 0;padding-top:8px;"><a href="'+html.escape(item["affiliate_url"],quote=True)+'" rel="sponsored nofollow noopener noreferrer" target="_blank" aria-label="Ověřit cenu a etiketu: '+attr+' (nová karta)" style="display:block;min-height:44px;box-sizing:border-box;padding:12px 10px;text-align:center;line-height:1.4;text-decoration:none;background-color:#116a70;color:#ffffff;border-radius:8px;font-weight:700;">Ověřit cenu a etiketu</a></p></article>')
        parts.append('</div><p><a data-google-vignette="false" href="#xfit-nuts-compare-'+kind+'" style="display:inline-block;padding:12px 0;">Zpět na cenový přehled</a> · <a data-google-vignette="false" href="#xfit-nuts-nav" style="display:inline-block;padding:12px 0;">Vybrat jiný druh</a></p>')
    parts += [
        '<h2>Co zkontrolovat na etiketě před nákupem</h2>',
        '<ul><li>Nejdříve alergeny: arašídy jsou luštěniny a patří mezi zvlášť označované alergeny. Vybrané skořápkové plody a sezam se také označují samostatně. Při alergii zkontrolujte i upozornění na možný křížový kontakt. Jiný druh není automaticky bezpečný.</li><li>Rozlište přírodní, pražené, solené a ochucené výrobky. Zkontrolujte sůl, případný přidaný olej a cukr v seznamu přísad. Název natural ani fotografie samy nedokládají složení.</li><li>U celých semen rozlišujte loupanou a neloupanou variantu. Nelze porovnávat cenu jedlých jader s hmotností skořápek. U pistácií, dýně a konopí vyžadujeme výslovné označení jader nebo loupání; u jiných druhů zkontrolujte etiketu.</li><li>Ověřte čistou hmotnost, datum minimální trvanlivosti, způsob skladování a konečnou cenu včetně dopravy.</li></ul>',
        '<h2>Jak vybrat ořechy podle použití</h2>',
        '<p><strong>Do kaše a jogurtu:</strong> můžete nasekat mandle, kešu nebo vlašské ořechy. Pokud chcete jemnější konzistenci, zvolte jinou formu, například již doma používané máslo. U hotových směsí zkontrolujte, zda jsou ochucené a zda se hodí k vašemu receptu. Pokud nespotřebujete velké balení, je menší praktičtější i při vyšší ceně za 100 g.</p>',
        '<p><strong>Do slaných jídel:</strong> dýňová a slunečnicová semínka lze použít jako posypku, arašídy či kešu zase do omáček podle receptu. U solených výrobků přizpůsobte další solení. Ochucená varianta se nemusí hodit tam, kde potřebujete neutrální surovinu.</p>',
        '<p><strong>Na cestu:</strong> vyzkoušejte přenosnou krabičku a množství, které odpovídá vašemu jídlu. Balení o hmotnosti půl kilogramu není jedna porce. Ořechy a semínka jsou energeticky vydatné potraviny; pro přesný výpočet použijte hodnotu na etiketě, nikoli obecný údaj pro všechny druhy.</p>',
        '<h2>Jak používat chia, lněná a konopná semínka</h2>',
        '<p>Chia přidávejte podle návodu do dostatečně vlhkého pokrmu; nepolykejte suchou lžíci semínek následovanou douškem vody. Při obtížích s polykáním se poraďte s odborníkem. U lněných semínek zkontrolujte doporučený způsob přípravy a případné pokyny k tepelnému zpracování. Konopná loupaná semínka lze podle etikety použít například do kaše nebo salátu. Nejde o léčebné použití ani povinnost kombinovat několik druhů najednou.</p>',
        '<p>Pro běžnou snídani nepotřebujete speciální superpotraviny. Vyberte surovinu, kterou skutečně používáte. Doma můžete začít s jedním druhem a podle chuti ho střídat. Pokud vám vyhovují běžné potraviny ze supermarketu, objednávka není nutná. Para ořechy nejsou v tomto výběru zahrnuty; přepočet ceny není návod ke konzumaci.</p>',
        '<h2>Jak spočítat cenu a množství pro recept</h2>',
        '<p>Nejdříve vynásobte cenu za 100 g skutečnou hmotností přísady a vydělte stem. Například 15 g ořechů při modelové ceně 40 Kč za 100 g stojí 6 Kč. Když stejnou přísadu použijete do čtyř snídaní, stojí dohromady 24 Kč. Další suroviny a doprava se počítají zvlášť. Nezaměňujte modelový přídavek na kartách za denní doporučení.</p>',
        '<p>Chcete-li porovnat bílkoviny, vynásobte údaj z etikety na 100 g skutečnou hmotností a vydělte stem. Modelově 10 g výrobku s 20 g bílkovin na 100 g poskytne 2 g bílkovin. Ořechy ani semínka proto nelze zaměňovat za stejnou gramáž proteinového prášku. Rozhoduje celý jídelníček a chuť; žádný jednotlivý výrobek není podmínkou fitness výsledků.</p>',
        '<p>Pro konkrétní snídani se hodí <a href="https://xfit.cz/xfit-os-snidane-instantni-kase-porovnani/">srovnání instantních kaší</a>, <a href="https://xfit.cz/xfit-os-arasidova-a-orechova-masla/">porovnání ořechových másel</a> nebo <a href="https://xfit.cz/jaky-typ-proteinu-si-vybrat-pro-pripravu-proteinovych-snacku-a-napoju/">recepty na proteinové svačiny</a>. Všechny lze připravit z vhodných potravin, které už máte.</p>',
        '<h2>Skladování a časté otázky</h2>',
        '<h3>Vyplatí se velké balení?</h3><p>Jen když ho spotřebujete podle pokynů výrobce. Po otevření dodržujte podmínky skladování, použijte čistou dobře uzavřenou nádobu a nevystavujte ji vlhkosti a teplu. Při známkách znehodnocení výrobek nepoužívejte. Neprodlužujte trvanlivost podle obecného internetového návodu.</p>',
        '<h3>Jsou pražené ořechy lepší než nepražené?</h3><p>Neexistuje univerzální vítěz pro každý recept. Rozhoduje chuť, forma zpracování, složení a případná přidaná sůl. Porovnejte stejnou surovinu, nikoli pouze cenu či marketingový název.</p>',
        '<h3>Jak vybírat při alergii?</h3><p>Neřiďte se cenovým pořadím ani podobností názvů. Ověřte úplnou etiketu a informace výrobce; v případě nejistoty výrobek nekupujte. S individuálním výběrem při potvrzené alergii pomůže zdravotník.</p>',
        '<h3>Musím jíst semínka každý den?</h3><p>Ne. Vybírejte podle celkového jídelníčku a toho, co vám vyhovuje. Ceny za 10 g slouží pouze ke srovnání nákladů na recept.</p>',
        '<h2>Jak vzniká srovnání</h2>',
        '<p>Vycházíme z aktuálně načteného XML katalogu jediného prodejce, jednoznačného názvu a deklarované hmotnosti balení. Vyřazujeme nejasná balení, konfliktní identifikátory a známou nedostupnost. V každém pojmenovaném druhu zobrazujeme nejvýše tři produktové rodiny podle ceny za 100 g. Není to laboratorní ani chuťový test ani srovnání celého trhu. O označování alergenů informuje <a href="https://food.ec.europa.eu/food-safety/campaign-2026/allergies_en">Evropská komise</a>; její <a href="https://food.ec.europa.eu/food-safety/labelling-and-nutrition/food-information-consumers-legislation/nutrition-labelling_en">pravidla nutričních údajů</a> pomáhají porovnat etikety. Partnerské odkazy jsou označeny u nabídek; Xfit.cz může získat provizi.</p>',
    ]
    doc={"slug":SLUG,"title":"Ořechy a semínka: srovnání cen, druhů a velikostí balení",
         "excerpt":"Mandle, kešu, chia, dýňová a další semínka: výběr podle druhu, skutečné katalogové ceny za balení a 100 g a praktické použití v receptech.",
         "content":"\n".join(parts)}
    check_document(doc,commercial=True)
    return doc

def prepare():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    base, sample = os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"]
    groups = shortlist(catalog, base, sample)
    print(json.dumps({"state": "NUTS_SEEDS_SOURCE_COVERAGE", "eligible_families":
                      {kind: len(rows) for kind, rows in groups.items()},
                      "actual_stock_verified": False, "wordpress_writes": 0}))
    doc = build_document(catalog, base, sample)
    PREPARED.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"state": "NUTS_SEEDS_COMPARISON_PREPARED", "cards": check_document(doc)["product_cards"],
                      "wordpress_writes": 0}))


def apply():
    # Build once using the same actual feed; validate age again before POST.
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    source = json.loads(PREPARED.read_text(encoding="utf-8"))
    expected = build_document(catalog, os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"])
    if source != expected:
        raise PublishError("Prepared nuts_seeds document drifted")
    doc = validate_document(source)
    base = normalized_base()
    matches = wp_request(base, "posts?" + urlencode({"slug": SLUG, "context": "edit", "status": "any", "per_page": 10,
                    "_fields": "id,slug,status,content,link,title"}))
    if not isinstance(matches, list) or len(matches) > 1:
        raise PublishError("Unexpected nuts_seeds slug lookup")
    if matches:
        post = matches[0]
        raw = (post.get("content") or {}).get("raw", "")
        if (post.get("slug") != SLUG or post.get("status") != "publish"
                or post.get("link") != URL or not isinstance(raw, str) or MARKER not in raw
                or article_visible(raw)[0] != article_visible(doc["content"])[0]
                or editorial_links(raw) != editorial_links(doc["content"])):
            raise PublishError("Existing nuts_seeds post differs; no rewrite or automatic retry")
        verify_public(URL, doc["title"], doc["content"])
        print(json.dumps({"state": "unchanged_public_verified", "post_id": post["id"], "slug": SLUG,
                          "url": URL, "public_site_modified": False}))
        return
    result = publish(doc, live=True, new_only=True)
    if result.get("state") != "live_verified" or result.get("url") != URL or result.get("slug") != SLUG:
        raise PublishError("Nuts and seeds permalink or release proof mismatch; no retry")
    # Verify exact authenticated affiliate hrefs as well as visible body.
    post = wp_request(base, "posts/" + str(result["post_id"]) + "?context=edit&_fields=id,slug,status,content")
    raw = (post.get("content") or {}).get("raw")
    if post.get("id") != result["post_id"] or post.get("slug") != SLUG or not isinstance(raw, str) or editorial_links(raw) != editorial_links(doc["content"]):
        raise PublishError("Nuts and seeds authenticated destination readback mismatch")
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
        print("XFIT_NUTS_SEEDS_RELEASE_BLOCKED: " + type(exc).__name__)
        raise SystemExit(2)
