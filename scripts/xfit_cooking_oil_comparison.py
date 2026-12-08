"""Catalog-bound edible oil sprays, exact declared volume and model recipe cost."""
import argparse
import html
import json
import os
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlsplit, urlencode
from scripts.xfit_select import folded, MAX_FULL_CATALOG_SCAN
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

SLUG = "xfit-os-oleje-ve-spreji-porovnani"
URL = "https://xfit.cz/" + SLUG + "/"
CATALOG = Path("reports/private-greenmedical-catalog.json")
PREPARED = Path("reports/private-cooking_oil-comparison.json")
GROUPS = {
    "olive": "Olivové oleje ve spreji",
    "coconut": "Kokosové oleje ve spreji",
    "avocado": "Avokádové oleje ve spreji",
    "rapeseed": "Řepkové oleje ve spreji",
    "sunflower": "Slunečnicové oleje ve spreji",
}
PRICE_LIMIT = Decimal("1500")

def volume_ml(title):
    t=folded(title or "")
    if re.search(r"\b(?:multipack|balicek|set|\d+\s*ks)\b|\d+\s*[x×]\s*\d+|\d+\s*(?:ml|l)\s*[+x×]",t):
        return None
    matches=re.findall(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(ml|l)\b",t)
    if len(matches)!=1:
        return None
    n,unit=matches[0]
    value=Decimal(n.replace(",", "."))*(1000 if unit=="l" else 1)
    return int(value) if 50<=value<=2000 and value==value.to_integral_value() else None

def cooking_oil_kind(row):
    title=folded(row.get("title") or "")
    category=folded(row.get("category") or "")
    if category.strip()!="oleje ve spreji":
        return None
    if not re.search(r"\b(?:sprej\w*|spray\w*)\b",title) or not re.search(r"\b(?:olej\w*|oil)\b",title):
        return None
    if re.search(r"\b(?:magnes\w*|horcik\w*|masaz\w*|kosmet\w*|mct|cbd|konop\w*|smes\w*|blend|mix|set|balicek|multipack)\b",title):
        return None
    kinds=[k for k,p in {
        "olive":r"\b(?:oliv\w*|olive)\b",
        "coconut":r"\b(?:kokos\w*|coconut)\b",
        "avocado":r"\b(?:avokad\w*|avocado)\b",
        "rapeseed":r"\b(?:repk\w*|rapeseed|canola)\b",
        "sunflower":r"\b(?:slunecnic\w*|sunflower)\b",
    }.items() if re.search(p,title)]
    return kinds[0] if len(kinds)==1 else None


def shortlist(catalog, base, sample):
    if catalog.get("merchant") != "namaximum.cz" or catalog.get("merchant_match") is not True:
        raise PublishError("Cooking oil comparison requires verified merchant")
    items = catalog.get("products")
    if not isinstance(items, list) or len(items) > MAX_FULL_CATALOG_SCAN:
        raise PublishError("Unexpected catalog inventory")
    # Resolve duplicate identities before applying price or availability limits.
    # Contradictory variants cannot be silently promoted as the cheapest deal.
    records, identities = [], defaultdict(list)
    for row in items:
        kind = cooking_oil_kind(row)
        mass = volume_ml(row.get("title"))
        if not kind or mass is None or not 50 <= mass <= 2000:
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
                     "ean": ean, "price": price, "kind": kind, "volume": mass,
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
                       records[i]["availability_state"], records[i]["volume"]) for i in indices}
        if len(signatures) > 1:
            bad.update(indices)
    grouped = {kind: {} for kind in GROUPS}
    for i, row in enumerate(records):
        if i in bad or row["price"] > PRICE_LIMIT or row["availability_state"] not in (
                "feed_stocked", "up_to_week", "unknown"):
            continue
        family = (urlsplit(row["source_url"]).path.rstrip("/"), row["volume"])
        prior = grouped[row["kind"]].get(family)
        if prior is None or (row["unit_price"], row["price"], row["id"]) < (prior["unit_price"], prior["price"], prior["id"]):
            grouped[row["kind"]][family] = row
    return {kind: sorted(rows.values(), key=lambda r: (r["unit_price"], r["price"], r["title"], r["id"]))
            for kind, rows in grouped.items()}


MODEL_PURCHASE_ML = 150


def whole_pack_cost(row):
    packs = (MODEL_PURCHASE_ML + row["volume"] - 1) // row["volume"]
    return packs, row["price"] * packs, packs * row["volume"] - MODEL_PURCHASE_ML


def displayed_rows(rows):
    if not rows:
        return []
    key = lambda row: (row["unit_price"], row["price"], row["title"], row["id"])
    ranked = sorted(rows, key=key)
    cheapest = min(rows, key=lambda row: (row["price"], row["unit_price"], row["id"]))
    checkout = min(rows, key=lambda row: (whole_pack_cost(row)[1], row["price"], row["id"]))
    selected = []
    for row in [ranked[0], cheapest, checkout] + ranked:
        if row not in selected:
            selected.append(row)
        if len(selected) == 3:
            break
    return sorted(selected, key=key)


def category_nav(groups):
    """Visible offer minima only; volume is a label claim, not a measured spray."""
    tiles = []
    for kind, heading in GROUPS.items():
        rows = displayed_rows(groups[kind])
        if not rows:
            continue
        pack = min(row["price"] for row in rows)
        unit = min(row["unit_price"] for row in rows)
        portion = min((row["price"] * 5 / row["volume"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for row in rows)
        count = len(rows)
        count_label = "1 nabídka" if count == 1 else str(count) + " nabídky"
        tiles.append(
            '<a data-xfit-oil-kind="' + kind + '" data-google-vignette="false" href="#xfit-oil-compare-' + kind + '" '
            'style="display:block;box-sizing:border-box;min-width:0;min-height:120px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong style="display:block;color:#115e59;">' + heading + '</strong>'
            '<span style="display:block;margin:4px 0;font-size:.88em;">Balení od <strong data-xfit-pack-min="true">' + money(pack) + '</strong></span>'
            '<span style="display:block;font-size:.9em;">100 ml od <strong data-xfit-unit-min="true">' + money(unit) + '</strong></span>'
            '<span style="display:block;color:#115e59;">5 ml od <strong data-xfit-portion-min="true">' + money(portion) + '</strong></span>'
            '<span style="display:block;margin-top:4px;font-size:.88em;">Nákup alespoň 150 ml od <strong data-xfit-oil-checkout-nav>'+money(min(whole_pack_cost(row)[1] for row in rows))+'</strong></span>'
            '<span style="display:block;margin-top:6px;font-size:.85em;">' + count_label + ' <span aria-hidden="true">→</span></span></a>'
        )
    return ('<nav id="xfit-oil-nav" aria-label="Druhy olejů ve spreji" style="scroll-margin-top:100px;box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
            '<p style="margin:0 0 8px;"><strong>Vyberte druh oleje a porovnejte náklady</strong></p>'
            '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:8px;max-width:100%;">' + ''.join(tiles) + '</div>'
            '<p style="margin:10px 0 0;font-size:.9em;">Minima jsou ze zobrazených variant a nemusí patřit stejnému výrobku. Model 5 ml není množství jednoho stisku. Nákup alespoň 150 ml počítá celá balení stejné varianty. Ceny z jednoho obchodu bez dopravy; skutečný sklad není potvrzen.</p>'
            '<p style="margin:10px 0 0;"><strong>Alternativa bez nákupu:</strong> běžný olej z domácnosti a štětec na chladné nádobí. Pro srovnání použijte cenu stejného objemu.</p></nav>')


def group_overview(rows, kind, start):
    """Compare exactly the selected packages; distinguish upfront and unit price."""
    minimum = min(row["price"] for row in rows)
    tiles = []
    for index, row in enumerate(rows, start):
        title = html.escape(row["title"])
        packs, checkout, remaining = whole_pack_cost(row)
        badge = (" · nejnižší cena balení ve výběru" if row["price"] == minimum else "")
        tiles.append(
            '<a data-xfit-oil-compare="' + str(index) + '" data-google-vignette="false" href="#xfit-oil-offer-' + str(index) +
            '" style="display:block;box-sizing:border-box;min-width:0;min-height:110px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong data-xfit-compare-title style="display:block;color:#115e59;">' + title + '</strong>'
            '<span data-xfit-compare-pack style="display:block;margin:4px 0;font-size:.9em;">' + str(row["volume"]) + ' ml · ' + money(row["price"]) + ' za balení' + badge + '</span>'
            '<strong data-xfit-compare-unit style="display:block;font-size:1.2em;color:#115e59;">' + money(row["unit_price"]) + ' / 100 ml obsahu</strong>'
            '<span data-xfit-compare-portion style="display:block;margin:4px 0;font-size:.9em;">5 ml: '+money((row["price"]*5/row["volume"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+'</span>'
            '<span data-xfit-compare-batch style="display:block;font-size:.85em;">150 ml: '+money((row["price"]*150/row["volume"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (modelová spotřeba)</span>'
            '<span data-xfit-oil-checkout style="display:block;font-weight:700;">Nákup alespoň 150 ml: '+money(checkout)+'</span>'
            '<span data-xfit-oil-packs style="display:block;font-size:.85em;">Balení: '+str(packs)+' · zůstane '+str(remaining)+' ml</span>'
            '<span style="display:block;font-size:.85em;color:#33453e;margin-top:4px;">Detail varianty <span aria-hidden="true">→</span></span></a>'
        )
    winner = min(range(len(rows)), key=lambda i: (whole_pack_cost(rows[i])[1], rows[i]["price"], rows[i]["id"]))
    best = rows[winner]
    return (
        '<section id="xfit-oil-compare-' + kind + '" aria-label="Rychlé cenové porovnání" style="scroll-margin-top:100px;box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
        '<p style="margin:0 0 8px;"><strong>' + str(len(rows)) + ' vybraných nabídek · od ' + money(rows[0]["unit_price"]) + ' za 100 ml</strong></p>'
        '<p style="margin:0 0 12px;font-size:.9em;">' + GROUPS[kind] + ': 150 ml = 30 × 5 ml je cena spotřeby; nákup alespoň 150 ml zahrnuje celá balení stejné varianty. Nejde o doporučenou spotřebu. Bez dopravy.</p>'
        '<p data-xfit-oil-best-checkout style="padding:10px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><strong>Nejnižší útrata za alespoň 150 ml v této skupině:</strong> <a data-google-vignette="false" href="#xfit-oil-offer-'+str(start+winner)+'">'+html.escape(best["title"])+'</a> · <strong data-xfit-oil-checkout-min>'+money(whole_pack_cost(best)[1])+'</strong>. Mezi zobrazenými variantami.</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;max-width:100%;box-sizing:border-box;">' + ''.join(tiles) + '</div></section>'
    )


def build_document(catalog, base, sample):
    groups=shortlist(catalog,base,sample)
    if len({(urlsplit(row['source_url']).path.rstrip('/'),row['volume']) for rows in groups.values() for row in rows}) < 2:
        raise PublishError("Need two distinct eligible food families with exact volume")
    parts=[
        '<p><strong>Olej ve spreji vybírejte podle druhu oleje, použití a čistého objemu.</strong> Sprej může usnadnit rovnoměrné nanášení, ale nezaručuje nižší spotřebu. Pokud vám stačí obyčejný olej a lžička nebo štětec, nový výrobek nepotřebujete. Níže porovnáváme ceny balení, 100 ml a modelového použití 5 ml.</p>',
        catalog_retrieval_notice(catalog),
        '<p><strong>Rozsah:</strong> katalog jednoho prodejce NaMaximum.cz; ceny bez dopravy a poplatků. Skupiny určujeme podle názvu, nikoli laboratorní analýzy. Ochucené a neochucené varianty se mohou lišit; ověřte přesné složení a čistý objem oleje na etiketě. 5 ml je pouze model pro výpočet ceny, nikoli doporučená dávka nebo naměřené množství jednoho stisku.</p>',
        category_nav(groups),
        '<h2>Jak rozhodnout mezi malým a velkým balením</h2>',
        '<p>Modelově: 200 ml za 120 Kč znamená 60 Kč za 100 ml a 3 Kč za 5 ml. Balení 400 ml za 180 Kč vychází na 45 Kč za 100 ml a 2,25 Kč za 5 ml. Vyšší cena balení tak nemusí znamenat dražší použití. Příklady nejsou cenami aktuálních nabídek a předpokládají stejný čistý objem jedlého obsahu.</p>',
    ]
    n=0
    for kind,heading in GROUPS.items():
        if not groups[kind]:
            continue
        parts += ['<h2 id="xfit-oil-'+kind+'">'+heading+' – katalogové nabídky</h2>',
                  '<p>Porovnejte čistý objem a cenu; ověřte přesnou příchuť, složení, doporučené použití a bezpečnostní pokyny.</p>']
        selected = displayed_rows(groups[kind])
        parts += [group_overview(selected, kind, n+1), '<div class="xfit-oil-card-grid" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;max-width:100%;box-sizing:border-box;">']
        for item in selected:
            n+=1
            title=html.escape(item["title"])
            attr=html.escape(item["title"],quote=True)
            pic=('<p><img src="'+html.escape(item["image"],quote=True)+'" alt="'+attr+'" loading="lazy" width="120" height="120" style="display:block;margin:0 auto;width:120px;height:120px;max-width:100%;object-fit:contain;" /></p>' if item["image"] else "")
            parts.append('<article class="xfit-product-card" id="xfit-oil-offer-'+str(n)+'" style="display:flex;flex-direction:column;min-width:0;box-sizing:border-box;scroll-margin-top:100px;border:1px solid #b9d1c8;border-radius:12px;padding:12px;margin:0;background:#fff;color:#172d26;overflow-wrap:anywhere;">'
                '<h3 style="font-size:1.05rem;line-height:1.35;margin:0 0 8px;color:#172d26;">'+title+'</h3>'+pic+
                '<p><strong style="font-size:1.25em;color:#115e59;">'+money(item["price"])+'</strong> za balení '+str(item["volume"])+' ml.</p>'
                '<p><strong>'+money(item["unit_price"])+'</strong> za 100 ml obsahu. Modelové použití 5 ml: '+money((item["price"]*5/item["volume"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (bez dalších surovin).</p>'
                '<p>'+delivery_note(item)+'</p>'
                '<p><small>Partnerský odkaz · Xfit.cz může získat provizi · NaMaximum.cz · nová karta.</small></p>'
                '<p style="margin:auto 0 0;padding-top:8px;"><a href="'+html.escape(item["affiliate_url"],quote=True)+'" rel="sponsored nofollow noopener noreferrer" target="_blank" aria-label="Ověřit cenu a etiketu: '+attr+' (nová karta)" style="display:block;min-height:44px;box-sizing:border-box;padding:12px 10px;text-align:center;line-height:1.4;text-decoration:none;background-color:#116a70;color:#ffffff;border-radius:8px;font-weight:700;">Ověřit cenu a etiketu</a></p></article>')
        parts.append('</div><p><a data-google-vignette="false" href="#xfit-oil-compare-'+kind+'" style="display:inline-block;padding:12px 0;">Zpět na cenový přehled</a> · <a data-google-vignette="false" href="#xfit-oil-nav" style="display:inline-block;padding:12px 0;">Vybrat jiný druh</a></p>')
    parts += [
        '<h2>Co zkontrolovat na etiketě před nákupem</h2>',
        '<ul><li>Ověřte čistý objem potraviny, nikoli jen velikost nádoby. Pokud je deklarována pouze hmotnost v gramech, neporovnávejte ji s mililitry bez doložené hustoty. Na kartách používáme objem z názvu katalogu, který je potřeba potvrdit na etiketě.</li><li>Zkontrolujte úplné složení, případné směsi olejů, aromata, emulgátory a alergeny. Název spreje neznamená automaticky čistý olej ani nepřítomnost alergenů.</li><li>Ověřte, zda výrobce uvádí použití za studena nebo pro tepelnou úpravu. Dodržujte návod k použití, skladování a bezpečnostní varování konkrétní nádoby.</li><li>Započítejte dopravu, skutečnou spotřebu a zbytky v obalu. Neodvozujte počet dávek z ceny nebo objemu, jestliže výrobce neuvádí množství na stisk.</li></ul>',
        '<h2>Olivový, kokosový nebo avokádový olej?</h2>',
        '<p>Olivový olej může dobře doplnit zeleninu a slaná jídla, zejména pokud vám vyhovuje jeho chuť. Kokosový olej může měnit aroma pokrmu podle zpracování. Avokádový olej se používá v různých kuchyňských úpravách podle etikety. Ochucený sprej vybírejte podle konkrétního receptu, ne pouze podle nejnižší ceny. Není nutné mít každý druh; běžný olej může stačit.</p>',
        '<p>Pro rozhodování o výživě porovnávejte údaje na stejné množství, včetně celkového tuku a nasycených mastných kyselin. Samotné označení fitness, extra virgin nebo sprej není zárukou vhodnosti pro každého. Nepoužíváme tvrzení o hubnutí, spalování tuku ani o nulové energii.</p>',
        '<h2>Jak používat sprej bezpečně</h2>',
        '<p>Nejdříve si přečtěte návod výrobce. Aplikujte olej na chladné nádobí mimo zdroje zapálení a plamen; nikdy nestříkejte přímo do rozpálené trouby, na horký povrch či hořící plotýnku. Tlakovou nádobu chraňte před horkem a nepropichujte ji. Odstup, poloha nádoby a povolené použití závisí na konkrétním obalu. U air fryer nebo nepřilnavého nádobí zkontrolujte také pokyny výrobce spotřebiče.</p>',
        '<p>Pokud potřebujete pouze vytřít formu nebo pánev, vyzkoušejte obyčejný olej a vhodný kuchyňský štětec. Olej nejprve odměřte do malé misky a naneste na chladný povrch. Je to snadno kontrolovatelná alternativa bez dalšího speciálního balení. Pokud máte doma použitelný olej a náčiní, další nákup není potřeba.</p>',
        '<h2>Kolik opravdu stojí použití oleje v receptu?</h2>',
        '<p>Cenu za 100 ml vynásobte skutečným objemem použitým v receptu a vydělte stem. Při modelové ceně 60 Kč za 100 ml stojí 5 ml tři koruny a 10 ml šest korun. Jestliže neznáte objem na jeden stisk, nemůžete přesně určit cenu stisku. Nepředpokládejte, že krátké stříknutí vždy odpovídá 1 ml.</p>',
        '<p>Pro srovnání s obyčejným olejem v láhvi použijte stejnou jednotku a objem. Například modelová láhev 500 ml za 100 Kč vychází na 1 Kč za 5 ml. Sprej 200 ml za 120 Kč vychází na 3 Kč za stejný objem. Sprej může být pohodlnější, ale cenově výhodnější je jen za konkrétních podmínek spotřeby. Jde o výpočet, nikoli tržní ceny či test sprejů.</p>',
        '<p>Pro další suroviny do domácích jídel využijte <a href="https://xfit.cz/xfit-os-snidane-instantni-kase-porovnani/">porovnání kaší</a>, <a href="https://xfit.cz/xfit-os-orechy-a-seminka-porovnani/">ořechů a semínek</a> nebo <a href="https://xfit.cz/jaky-typ-proteinu-si-vybrat-pro-pripravu-proteinovych-snacku-a-napoju/">praktické recepty na svačiny</a>.</p>',
        '<h2>Časté otázky</h2>',
        '<h3>Je olej ve spreji bez kalorií?</h3><p>Neodvozujte energii z velikosti stisku ani reklamního názvu. Přečtěte si údaje o energii a tuku na etiketě, podle skutečného množství v receptu.</p>',
        '<h3>Vyplatí se větší sprej?</h3><p>Pokud jej spotřebujete podle pokynů výrobce, může být levnější na 100 ml. Jinak zvažte menší balení nebo již doma používaný olej. Neskladujte tlakovou nádobu v blízkosti sporáku.</p>',
        '<h3>Musím kupovat olej ve spreji na fitness vaření?</h3><p>Ne. Obyčejný olej, odměrka a vhodný štětec mohou splnit stejnou praktickou úlohu.</p>',
        '<h3>Jak poznám vhodnost pro pečení?</h3><p>Podle pokynů výrobce konkrétního výrobku a nádobí. Typ oleje ani marketingové označení nejsou samy o sobě dostatečným návodem k použití.</p>',
        '<h2>Jak vzniká srovnání</h2>',
        '<p>Vycházíme z aktuálně načteného XML katalogu jediného prodejce, jednoznačného názvu potravinářského spreje a deklarovaného objemu. Vyřazujeme nejasná balení, kosmetické spreje, konfliktní identifikátory a známou nedostupnost. V každém pojmenovaném druhu zobrazujeme nejvýše tři varianty podle ceny za 100 ml, z odlišných kombinací produktové rodiny a objemu. Není to laboratorní test ani srovnání celého trhu. O údajích na obalech informuje <a href="https://food.ec.europa.eu/food-safety/campaign-2026/labelling_en">Evropská komise</a> a její <a href="https://food.ec.europa.eu/food-safety/labelling-and-nutrition/food-information-consumers-legislation/nutrition-labelling_en">pravidla nutričního značení</a>. Partnerské odkazy jsou označeny u nabídek; Xfit.cz může získat provizi.</p>',
    ]
    doc={"slug":SLUG,"title":"Olej ve spreji na vaření: srovnání cen a výběr podle druhu",
         "excerpt":"Olivový, kokosový a další oleje ve spreji: skutečné katalogové ceny, objem balení, cena za 100 ml a modelové použití 5 ml.",
         "content":"\n".join(parts)}
    check_document(doc,commercial=True)
    return doc

def prepare():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    base, sample = os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"]
    groups = shortlist(catalog, base, sample)
    print(json.dumps({"state": "COOKING_OIL_SOURCE_COVERAGE", "eligible_families":
                      {kind: len(rows) for kind, rows in groups.items()},
                      "actual_stock_verified": False, "wordpress_writes": 0}))
    doc = build_document(catalog, base, sample)
    PREPARED.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"state": "COOKING_OIL_COMPARISON_PREPARED", "cards": check_document(doc)["product_cards"],
                      "wordpress_writes": 0}))


def apply():
    # Build once using the same actual feed; validate age again before POST.
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    source = json.loads(PREPARED.read_text(encoding="utf-8"))
    expected = build_document(catalog, os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"])
    if source != expected:
        raise PublishError("Prepared cooking_oil document drifted")
    doc = validate_document(source)
    base = normalized_base()
    matches = wp_request(base, "posts?" + urlencode({"slug": SLUG, "context": "edit", "status": "any", "per_page": 10,
                    "_fields": "id,slug,status,content,link,title"}))
    if not isinstance(matches, list) or len(matches) > 1:
        raise PublishError("Unexpected cooking_oil slug lookup")
    if matches:
        post = matches[0]
        raw = (post.get("content") or {}).get("raw", "")
        if (post.get("slug") != SLUG or post.get("status") != "publish"
                or post.get("link") != URL or not isinstance(raw, str) or MARKER not in raw
                or article_visible(raw)[0] != article_visible(doc["content"])[0]
                or editorial_links(raw) != editorial_links(doc["content"])):
            raise PublishError("Existing cooking_oil post differs; no rewrite or automatic retry")
        verify_public(URL, doc["title"], doc["content"])
        print(json.dumps({"state": "unchanged_public_verified", "post_id": post["id"], "slug": SLUG,
                          "url": URL, "public_site_modified": False}))
        return
    result = publish(doc, live=True, new_only=True)
    if result.get("state") != "live_verified" or result.get("url") != URL or result.get("slug") != SLUG:
        raise PublishError("Cooking oil permalink or release proof mismatch; no retry")
    # Verify exact authenticated affiliate hrefs as well as visible body.
    post = wp_request(base, "posts/" + str(result["post_id"]) + "?context=edit&_fields=id,slug,status,content")
    raw = (post.get("content") or {}).get("raw")
    if post.get("id") != result["post_id"] or post.get("slug") != SLUG or not isinstance(raw, str) or editorial_links(raw) != editorial_links(doc["content"]):
        raise PublishError("Cooking oil authenticated destination readback mismatch")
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
        print("XFIT_COOKING_OIL_RELEASE_BLOCKED: " + type(exc).__name__)
        raise SystemExit(2)
