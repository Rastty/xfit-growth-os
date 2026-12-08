"""Catalog-bound breakfast flour choices, exact pack mass and model portion cost."""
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

SLUG = "xfit-os-mandlova-kokosova-mouka-porovnani"
URL = "https://xfit.cz/" + SLUG + "/"
CATALOG = Path("reports/private-greenmedical-catalog.json")
PREPARED = Path("reports/private-flour-comparison.json")
GROUPS = {
    "almond": "Mandlová mouka",
    "coconut": "Kokosová mouka",
    "walnut": "Mouka z vlašských ořechů",
    "hemp": "Konopná mouka",
    "rice": "Rýžová mouka",
    "oat": "Ovesná mouka",
    "buckwheat": "Pohanková mouka",
    "chickpea": "Cizrnová mouka",
    "flax": "Lněná mouka",
    "pumpkin": "Dýňová mouka",
}
PRICE_LIMIT = Decimal("1500")

def flour_kind(row):
    title = folded(row.get("title") or "")
    category = " ".join(re.findall(r"[a-z0-9]+", folded(row.get("category") or "")))
    if category not in ("mouky", "mouka", "bezlepkove potraviny", "bezlepkove", "zdrave potraviny", "orechove mouky", "ostatni", "bio produkty", "mouky a smesi", "mouky a peceni", "mouky a vlocky"):
        return None
    if not re.search(r"\b(?:mouk\w*|flour)\b",title) or re.search(r"\b(?:protein\w*|extrakt\w*|extract\w*|kase|porridge|vlock\w*|kapsl\w*|tablet\w*|smes\w*|mix|blend|set|balicek|multipack|vzorek|sample)\b",title):
        return None
    kinds = [kind for kind, pattern in {
        "almond": r"\b(?:mandl\w*|almond)\b",
        "coconut": r"\b(?:kokos\w*|coconut)\b",
        "walnut": r"\b(?:vlassk\w* orech\w*|walnut)\b",
        "hemp": r"\b(?:konop\w*|hemp)\b",
        "rice": r"\b(?:ryz\w*|rice)\b",
        "oat": r"\b(?:oves\w*|oat)\b",
        "buckwheat": r"\b(?:pohank\w*|buckwheat)\b",
        "chickpea": r"\b(?:cizrnov\w*|chickpea)\b",
        "flax": r"\b(?:lnen\w*|flaxseed|linseed)\b",
        "pumpkin": r"\b(?:dynov\w*|pumpkin)\b",
    }.items() if re.search(pattern,title)]
    return kinds[0] if len(kinds)==1 else None


def shortlist(catalog, base, sample):
    if catalog.get("merchant") != "namaximum.cz" or catalog.get("merchant_match") is not True:
        raise PublishError("Flour comparison requires verified merchant")
    items = catalog.get("products")
    if not isinstance(items, list) or len(items) > MAX_FULL_CATALOG_SCAN:
        raise PublishError("Unexpected catalog inventory")
    # Resolve duplicate identities before applying price or availability limits.
    # Contradictory variants cannot be silently promoted as the cheapest deal.
    records, identities = [], defaultdict(list)
    for row in items:
        kind = flour_kind(row)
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
        portion = min((row["price"] * 50 / row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for row in rows)
        unit = min(row["unit_price"] for row in rows)
        count = len(rows)
        count_label = "1 nabídka" if count == 1 else str(count) + " nabídky"
        tiles.append(
            '<a data-xfit-flour-kind="' + kind + '" data-google-vignette="false" href="#xfit-flour-compare-' + kind + '" '
            'style="display:block;box-sizing:border-box;min-width:0;min-height:132px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.45;">'
            '<strong style="display:block;color:#115e59;">' + heading + '</strong>'
            '<span style="display:block;margin:4px 0;font-size:.9em;">Balení od <strong data-xfit-pack-min="true">' + money(pack) + '</strong></span>'
            '<span style="display:block;font-size:.9em;">100 g od <strong data-xfit-unit-min="true">' + money(unit) + '</strong></span>'
            '<span style="display:block;color:#115e59;">50 g od <strong data-xfit-portion-min="true">' + money(portion) + '</strong></span>'
            '<span style="display:block;margin-top:6px;font-size:.85em;">' + count_label + ' <span aria-hidden="true">→</span></span></a>'
        )
    return ('<nav id="xfit-flour-nav" class="google-anno-skip" aria-label="Druhy mouky" style="box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
            '<p style="margin:0 0 8px;"><strong>Vyberte druh mouky a porovnejte ceny</strong></p>'
            '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:8px;max-width:100%;">' + ''.join(tiles) + '</div>'
            '<p style="margin:10px 0 0;font-size:.9em;">Minima platí pro zobrazené nabídky, nemusí patřit stejnému výrobku. Model 50 g je jen cenový přepočet, nikoli poměr náhrady jiné mouky. Ceny bez dopravy; skutečný sklad neověřen.</p></nav>')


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
            '<a data-xfit-flour-compare="' + str(index) + '" data-google-vignette="false" href="#xfit-flour-offer-' + str(index) +
            '" style="display:block;box-sizing:border-box;min-width:0;min-height:110px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong data-xfit-compare-title style="display:block;color:#115e59;">' + title + '</strong>'
            '<span data-xfit-compare-pack style="display:block;margin:4px 0;font-size:.9em;">' + str(row["mass"]) + ' g · ' + money(row["price"]) + ' za balení' + badge + '</span>'
            '<strong data-xfit-compare-unit style="display:block;font-size:1.2em;color:#115e59;">' + money(row["unit_price"]) + ' / 100 g výrobku</strong>'
            '<span data-xfit-compare-portion style="display:block;margin:4px 0;font-size:.9em;">50 g: '+money((row["price"]*50/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+'</span>'
            '<span data-xfit-compare-month style="display:block;font-size:.85em;">10 × 50 g: '+money((row["price"]*500/row["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (spotřebované množství)</span>'
            '<span data-xfit-flour-checkout style="display:block;font-size:.9em;font-weight:700;">Nákup alespoň 500 g: '+money(checkout)+'</span>'
            '<span data-xfit-flour-packs style="display:block;font-size:.85em;">Balení: '+str(packs)+' · zůstane '+str(remaining)+' g</span>'
            '<span style="display:block;font-size:.85em;color:#33453e;margin-top:4px;">Detail varianty <span aria-hidden="true">→</span></span></a>'
        )
    winner = min(range(len(rows)), key=lambda i: (whole_pack_cost(rows[i])[1], rows[i]["price"], i))
    best = rows[winner]
    return (
        '<section id="xfit-flour-compare-' + kind + '" class="google-anno-skip" aria-label="Rychlé cenové porovnání" style="scroll-margin-top:100px;box-sizing:border-box;max-width:100%;margin:12px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
        '<p style="margin:0 0 8px;"><strong>' + str(len(rows)) + ' vybraných nabídek · od ' + money(rows[0]["unit_price"]) + ' za 100 g</strong></p>'
        '<p style="margin:0 0 12px;font-size:.9em;">' + GROUPS[kind] + ': 10 × 50 g je cena spotřeby. Nákup alespoň 500 g počítá celá balení stejného výrobku, nikoli doporučenou spotřebu. Bez dopravy.</p>'
        '<p data-xfit-flour-best-checkout style="padding:10px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><strong>Nejnižší útrata za alespoň 500 g v této skupině:</strong> <a data-google-vignette="false" href="#xfit-flour-offer-'+str(start+winner)+'">'+html.escape(best["title"])+'</a> · <strong data-xfit-flour-checkout-min>'+money(whole_pack_cost(best)[1])+'</strong>. Jen mezi zobrazenými variantami.</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;max-width:100%;box-sizing:border-box;">' + ''.join(tiles) + '</div></section>'
    )


def build_document(catalog, base, sample):
    groups=shortlist(catalog,base,sample)
    if sum(bool(rows) for rows in groups.values()) < 2:
        raise PublishError("Need two distinct eligible food families with exact mass")
    parts=[
        '<p><strong>Mandlová, kokosová nebo jiná mouka na pečení?</strong> Pokud běžná mouka vyhovuje vašemu receptu i jídelníčku, není důvod ji měnit. Chcete-li jinou chuť, strukturu nebo recept bez pšenice, nejdříve vyberte vhodný recept. Různé mouky nelze automaticky zaměnit ve stejném množství. Porovnejte pak cenu balení, gramáž, složení a náklady na skutečnou várku.</p>',
        catalog_retrieval_notice(catalog),
        '<p><strong>Rozsah:</strong> katalog jediného prodejce NaMaximum.cz; ceny bez dopravy. Druh mouky odvozujeme pouze z názvu, nikoli z laboratorního rozboru. Neověřujeme obsah bílkovin, alergenů ani lepku konkrétní šarže. Nejde o žebříček zdravotní vhodnosti ani vlastní test pečení.</p>',
        '<nav class="google-anno-skip" aria-label="Rychlá volba" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:8px;margin:12px 0;"><a data-google-vignette="false" href="#xfit-flour-no-buy" style="display:block;min-height:44px;padding:12px;border:1px solid #b9d1c8;border-radius:8px;color:#115e59;">Kdy běžná mouka stačí</a><a data-google-vignette="false" href="#xfit-flour-recipe" style="display:block;min-height:44px;padding:12px;border:1px solid #b9d1c8;border-radius:8px;color:#115e59;">Cena celé várky</a><a data-google-vignette="false" href="#xfit-flour-nav" style="display:block;min-height:44px;padding:12px;border:1px solid #b9d1c8;border-radius:8px;color:#115e59;">Porovnat balení</a></nav>',
        category_nav(groups),
        '<h2>Jak číst cenu mouky</h2>',
        '<p>Modelově: balení 250 g za 100 Kč vychází na 40 Kč za 100 g a 20 Kč za 50 g. Balení 500 g za 150 Kč vychází na 30 Kč za 100 g a 15 Kč za 50 g. Jde o cenu stejné hmotnosti, nikoli stejné funkce v receptu. Pokud novou surovinu jen zkoušíte, menší balení může snížit riziko nevyužitých zásob.</p>',
    ]
    n=0
    for kind,heading in GROUPS.items():
        if not groups[kind]:
            continue
        parts += ['<h2 id="xfit-flour-'+kind+'">'+heading+' – katalogové nabídky</h2>',
                  '<p>Porovnejte hmotnost balení, cenu a úplnou etiketu. Nejde o pořadí podle výživové hodnoty ani výsledku pečení.</p>']
        selected = groups[kind][:3]
        parts += [group_overview(selected, kind, n+1), '<div class="xfit-flour-card-grid google-anno-skip" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;max-width:100%;box-sizing:border-box;">']
        for item in selected:
            n+=1
            title=html.escape(item["title"])
            attr=html.escape(item["title"],quote=True)
            pic=('<p><img src="'+html.escape(item["image"],quote=True)+'" alt="'+attr+'" loading="lazy" width="120" height="120" style="display:block;margin:0 auto;width:120px;height:120px;max-width:100%;object-fit:contain;" /></p>' if item["image"] else "")
            parts.append('<article class="xfit-product-card" id="xfit-flour-offer-'+str(n)+'" style="display:flex;flex-direction:column;min-width:0;box-sizing:border-box;scroll-margin-top:100px;border:1px solid #b9d1c8;border-radius:12px;padding:12px;margin:0;background:#fff;color:#172d26;overflow-wrap:anywhere;">'
                '<h3 style="font-size:1.05rem;line-height:1.35;margin:0 0 8px;color:#172d26;">'+title+'</h3>'+pic+
                '<p><strong style="font-size:1.25em;color:#115e59;">'+money(item["price"])+'</strong> za balení '+str(item["mass"])+' g.</p>'
                '<p><strong>'+money(item["unit_price"])+'</strong> za 100 g výrobku. Model 50 g: '+money((item["price"]*50/item["mass"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+' (pouhý cenový model).</p>'
                '<p>'+delivery_note(item)+'</p>'
                '<p><small>Partnerský odkaz · Xfit.cz může získat provizi · NaMaximum.cz · nová karta.</small></p>'
                '<p style="margin:auto 0 0;padding-top:8px;"><a href="'+html.escape(item["affiliate_url"],quote=True)+'" rel="sponsored nofollow noopener noreferrer" target="_blank" aria-label="Ověřit cenu a etiketu: '+attr+' (nová karta)" style="display:block;min-height:44px;box-sizing:border-box;padding:12px 10px;text-align:center;line-height:1.4;text-decoration:none;background-color:#116a70;color:#ffffff;border-radius:8px;font-weight:700;">Ověřit cenu a etiketu</a></p></article>')
        parts.append('</div><p><a data-google-vignette="false" href="#xfit-flour-compare-'+kind+'" style="display:inline-block;padding:12px 0;">Zpět na cenový přehled</a> · <a data-google-vignette="false" href="#xfit-flour-nav" style="display:inline-block;padding:12px 0;">Vybrat jiný druh</a></p>')
    parts += [
        "<h2 id=\"xfit-flour-no-buy\">Kdy nepotřebujete kupovat alternativní mouku</h2>",
        "<p>Fitness jídelníček není podmíněný mandlovou či kokosovou moukou. Máte-li doma běžnou pšeničnou mouku nebo ovesné vločky a recept vám vyhovuje, využijte je. Do dobře fungujícího těsta nemusíte přidávat dražší surovinu jen kvůli názvu „fitness“. Celkový jídelníček posuzujte podle potravin, porcí a potřeb, nikoli podle jediné mouky.</p>",
        "<p>Pokud chcete pouze jemnější ovesnou strukturu, můžete rozmixovat vločky, které už máte doma. Výsledek nemusí odpovídat průmyslově mleté mouce a neřeší automaticky bezlepkovou dietu. Ovesná kaše, instantní směs a čistá mouka mají různé složení a použití; zaměňujte je pouze tam, kde to recept dovoluje.</p>",
        "<h2>Jaké druhy mouky dávají smysl pro konkrétní pečení</h2>",
        "<p><strong>Mandlová:</strong> hodí se do receptů, které počítají s mletými mandlemi, například některých sušenek nebo makronek. Odlišujte jemně mleté mandle od částečně odtučněných mouk; rozdílný obsah tuku a velikost částic mohou změnit výsledek. Výrobek není vhodný při alergii na mandle.</p>",
        "<p><strong>Kokosová:</strong> v receptu může výrazně ovlivnit hustotu těsta a potřebu tekutin. Nezaměňujte ji automaticky za strouhaný kokos ani za mandlovou mouku. Pro první pokus použijte recept, který uvádí přímo kokosovou mouku a množství tekutin a vajec nebo jiné pojivové složky.</p>",
        "<p><strong>Vlašské ořechy a konopí:</strong> mouky ze semínek nebo ořechů mohou mít výraznou chuť a odlišnou strukturu podle zpracování. Zkontrolujte, zda jde o mletou celou surovinu či mouku po lisování oleje. U ořechů je důležitá deklarace alergenů; konopná mouka zde znamená potravinu z výslovně označené mouky, nikoli extrakt nebo jiný výrobek.</p>",
        "<p><strong>Rýžová, ovesná a pohanková:</strong> uplatnění závisí na jemnosti mletí a konkrétním receptu. Rýžová mouka může být součástí směsi na těsto, pohanková dodá typickou chuť a ovesná se používá například v receptech na lívance. Nevyvozujte z botanického původu bezlepkový status balení. Pokud některý druh nemá v našem katalogu doloženou nabídku, uvádíme jej pouze pro orientaci.</p>",
        "<h2 id=\"xfit-flour-recipe\">Jak porovnat cenu skutečného receptu</h2>",
        "<p>Nejdříve si vyberte dvě funkční receptury se srovnatelným počtem hotových porcí. Nepřepočítávejte odlišné druhy mouky podle univerzálního poměru náhrady. U každé varianty zahrňte i vejce, olej, mléko, tekutinu, pojivo a další suroviny, které recept požaduje. Drahá mouka nemusí znamenat dražší várku, pokud je jí potřeba méně.</p>",
        "<div class=\"google-anno-skip\" style=\"display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:10px;\"><div style=\"padding:12px;border:1px solid #b9d1c8;border-radius:10px;\"><h3>Model A: 8 kusů</h3><p>150 g mouky z balení 500 g za 150 Kč = 45 Kč. Ostatní suroviny 35 Kč. Várka stojí 80 Kč, tedy 10 Kč za kus.</p></div><div style=\"padding:12px;border:1px solid #b9d1c8;border-radius:10px;\"><h3>Model B: 8 kusů</h3><p>50 g mouky z balení 250 g za 100 Kč = 20 Kč. Ostatní suroviny 44 Kč. Várka stojí 64 Kč, tedy 8 Kč za kus.</p></div></div>",
        "<p>Jde pouze o ilustrační rozpočet, ne o vyzkoušené recepty, zaručenou výtěžnost či poměr náhrady mouk. Vzorec ceny suroviny je cena balení × použité gramy ÷ gramy balení. Spotřebu rozdělte počtem skutečně upečených porcí. Pokud nakupujete ze zásob, zaplatíte méně než při nové objednávce všech celých balení. Při objednávce zohledněte dopravu.</p>",
        "<h2>Jak se rozhodnout podle etikety, nikoli podle slibu na obalu</h2>",
        "<p>V seznamu složek ověřte, zda výrobek obsahuje jedinou mouku, směs nebo další přísady. Výživové údaje porovnávejte na 100 g, ale celkový pokrm přepočítejte podle skutečně použitých surovin. Pokud hledáte více bílkovin, nevycházejte z názvu „proteinová“ nebo z toho, že je mouka z ořechů. Přepočítejte deklarované bílkoviny na množství použité v receptu.</p>",
        "<p>Označení „bez lepku“ podle prováděcího nařízení EU 828/2014 znamená nejvýše 20 mg lepku na kilogram potraviny prodávané konečnému spotřebiteli. U ovsa jsou navíc stanovené požadavky na prevenci kontaminace pšenicí, žitem a ječmenem. U celiakie používejte výrobky s odpovídajícím označením a kontrolujte i další ingredience a přípravu. <a href=\"https://food.ec.europa.eu/food-safety/labelling-and-nutrition/specific-groups/gluten-free-food_en\">Evropská komise: bezlepkové potraviny</a> a <a href=\"https://eur-lex.europa.eu/eli/reg_impl/2014/828/oj\">nařízení EU 828/2014</a>.</p>",
        "<p>Bezlepkový výrobek není automaticky vhodný pro každou alergii. Při alergii na ořechy, obiloviny či jinou složku kontrolujte deklarované alergeny a možné stopy podle individuálních doporučení. Z názvů a katalogových cen nelze určit vhodnost konkrétního výrobku pro zdravotní omezení.</p>",
        "<h2>Praktický postup pro první várku</h2>",
        "<ol><li>Zvolte recept, který přímo počítá s vybraným druhem mouky.</li><li>Zvažte suroviny a držte se uvedeného množství tekutin a pojiva; zpočátku neměňte všechny ingredience najednou.</li><li>Připravte menší várku a dodržte recept včetně pečení a vychladnutí.</li><li>Zapište si konzistenci těsta, počet hotových porcí a výslednou cenu. Až příště upravujte jednotlivé parametry.</li><li>Uschovejte zbytek mouky podle etikety v čisté, uzavřené nádobě. Zohledněte trvanlivost a případné pokyny pro skladování po otevření.</li></ol>",
        "<p>Pro běžnou přípravu se hodí <a href=\"https://xfit.cz/fitness-livance-zdrava-a-chutna-volba-pro-snidani/\">fitness lívance</a> a <a href=\"https://xfit.cz/7-kreativnich-fitness-receptu-na-ovesne-susenky-vyzkousejte-nove-kombinace/\">ovesné sušenky</a>. Zachovejte původní suroviny, pokud recept neuvádí jinou variantu. Na doslazení použijte postup z <a href=\"https://xfit.cz/xfit-os-erythritol-xylitol-sladidla-na-peceni/\">poradce sladidel</a> pouze tehdy, pokud je v konkrétním receptu vhodný. Změny nebyly fyzicky otestovány.</p>",
        "<h2>Časté otázky k výběru mouky</h2>",
        "<h3>Je nejlevnější kilogram vždy nejlepší?</h3><p>Ne. Rozhoduje vhodnost pro recept, množství, které spotřebujete, a celkový náklad. Větší balení nemá smysl, pokud většina zůstane nevyužitá.</p>",
        "<h3>Mohou se mandlová a kokosová mouka zaměnit 1:1?</h3><p>Ne automaticky. Vlastnosti jsou odlišné a recept musí počítat s použitou surovinou. Bez ověřeného poměru raději použijte odpovídající recept.</p>",
        "<h3>Stačí k bezlepkovému pečení název mouky?</h3><p>Nestačí. Zkontrolujte konkrétní označení, další suroviny i riziko kontaminace. Bezlepkovost nezaručuje ani naše cenové srovnání.</p>",
        "<h3>Potřebuji kupovat mouku, když mám doma vločky?</h3><p>Ne nutně. Rozmixované vločky fungují v některých receptech, ale jejich struktura se může od jemné mouky lišit. Vyzkoušejte postup určený pro vločky.</p>",
        "<h2>Metodika srovnání a zdroje</h2>",
        "<p>V čerstvém XML katalogu jediného prodejce vybíráme jednoznačné názvy mouk, gramáže a ceny konkrétních variant. Vyřazujeme směsi, proteinové prášky, konfliktní identifikátory a známou nedostupnost. V každé skupině zobrazujeme nejvýše tři varianty podle ceny za 100 g; cena nezahrnuje dopravu. Skutečný sklad ani složení šarže neověřujeme. Xfit.cz může získat provizi z označených partnerských odkazů, která neurčuje pořadí.</p>",
        "<p>Pro výživové údaje a seznam složek viz <a href=\"https://food.ec.europa.eu/food-safety/labelling-and-nutrition/food-information-consumers-legislation/nutrition-labelling_en\">Evropská komise: nutriční značení</a>. Informace o lepku viz výše uvedené nařízení. Toto je praktický nákupní průvodce, nikoli individuální zdravotní doporučení.</p>",
    ]
    doc={"slug":SLUG,"title":"Mandlová, kokosová a další mouky na pečení: výběr a srovnání cen",
         "excerpt":"Jak vybrat mouku na pečení, kdy stačí běžná mouka, jak porovnat balení a cenu celé várky. Mandlová, kokosová a další druhy.",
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
        if re.search(r"\b(?:mouk\w*|flour)\b", folded(row.get("title") or "")):
            category = folded(row.get("category") or "")
            kind = flour_kind(row)
            mass = mass_grams(row.get("title"))
            coverage[(category, kind or "excluded", "mass_eligible" if mass is not None and 50 <= mass <= 5000 else "mass_excluded")] += 1
    print(json.dumps({"state": "FLOUR_CATEGORY_SCREEN", "counts": [[*k,v] for k,v in sorted(coverage.items())], "wordpress_writes": 0}))
    groups = shortlist(catalog, base, sample)
    print(json.dumps({"state": "FLOUR_SOURCE_COVERAGE", "eligible_families":
                      {kind: len(rows) for kind, rows in groups.items()},
                      "actual_stock_verified": False, "wordpress_writes": 0}))
    doc = build_document(catalog, base, sample)
    PREPARED.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"state": "FLOUR_COMPARISON_PREPARED", "cards": check_document(doc)["product_cards"],
                      "wordpress_writes": 0}))


def apply():
    # Build once using the same actual feed; validate age again before POST.
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verified_catalog_fetch_time(catalog, required=True)
    source = json.loads(PREPARED.read_text(encoding="utf-8"))
    expected = build_document(catalog, os.environ["XFIT_AFFIL_DEFAULT_LINK"], os.environ["XFIT_AFFIL_SAMPLE_PRODUCT_LINK"])
    if source != expected:
        raise PublishError("Prepared flour document drifted")
    doc = validate_document(source)
    base = normalized_base()
    matches = wp_request(base, "posts?" + urlencode({"slug": SLUG, "context": "edit", "status": "any", "per_page": 10,
                    "_fields": "id,slug,status,content,link,title"}))
    if not isinstance(matches, list) or len(matches) > 1:
        raise PublishError("Unexpected flour slug lookup")
    if matches:
        post = matches[0]
        raw = (post.get("content") or {}).get("raw", "")
        if (post.get("slug") != SLUG or post.get("status") != "publish"
                or post.get("link") != URL or not isinstance(raw, str) or MARKER not in raw
                or article_visible(raw)[0] != article_visible(doc["content"])[0]
                or editorial_links(raw) != editorial_links(doc["content"])):
            raise PublishError("Existing flour post differs; no rewrite or automatic retry")
        verify_public(URL, doc["title"], doc["content"])
        print(json.dumps({"state": "unchanged_public_verified", "post_id": post["id"], "slug": SLUG,
                          "url": URL, "public_site_modified": False}))
        return
    result = publish(doc, live=True, new_only=True)
    if result.get("state") != "live_verified" or result.get("url") != URL or result.get("slug") != SLUG:
        raise PublishError("Flour permalink or release proof mismatch; no retry")
    # Verify exact authenticated affiliate hrefs as well as visible body.
    post = wp_request(base, "posts/" + str(result["post_id"]) + "?context=edit&_fields=id,slug,status,content")
    raw = (post.get("content") or {}).get("raw")
    if post.get("id") != result["post_id"] or post.get("slug") != SLUG or not isinstance(raw, str) or editorial_links(raw) != editorial_links(doc["content"]):
        raise PublishError("Flour authenticated destination readback mismatch")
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
        print("XFIT_FLOUR_RELEASE_BLOCKED: " + type(exc).__name__)
        raise SystemExit(2)
