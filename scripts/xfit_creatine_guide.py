#!/usr/bin/env python3
"""Safe, idempotent Xfit creatine guide built from authenticated NaMaximum feed.

Never invent products, use Heureka CPC links, expose secrets or publish
without a matching real sample Affial product deeplink.
"""
import argparse
import html
import json
import os
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, parse_qs, urlencode, urlsplit, urlunsplit

from scripts.xfit_affil_deeplink import affiliate_signature, classify_product_link
from scripts.xfit_select import select_offers, choose_price_scenarios
from scripts.xfit_click_metadata import card_click_attributes
from scripts.xfit_budget_choices import budget_choices, money
from scripts.xfit_price_tradeoff import price_tradeoff
from scripts.xfit_model_portions import model_portion_intro, model_portion_line
from scripts.xfit_availability import delivery_note
from scripts.xfit_quick_pick import quick_pick
from scripts.xfit_catalog_retrieval import (verified_catalog_fetch_time,
                                            catalog_retrieval_notice)
from scripts.wp_publish import (MARKER, PublishError, normalized_base, plain,
                                publish, verify_public, wp_request, existing_content)

SLUG = "xfit-os-kreatin-poradce"
EXAMPLE_PATH = "/kategorie/kreatin/creatine-creapure"
EXAMPLE_VARIANT = "392"
AFFIL_KEYS = ("utm_medium", "utm_campaign", "utm_source", "a_aid", "a_bid")
# Limited, non-personal click-origin pilot. PAP documents that data1/data2
# can reach the commission report; actual Affial credit remains unproven until
# the account's click and commission exports corroborate it.
CREATINE_PILOT_PARAMS = (("data1", "xfit"), ("data2", "creatine"))
ALLOWED_PRODUCT_PARAMS = {"variant"}
PRODUCT_HOSTS = {"namaximum.cz", "www.namaximum.cz"}
IMAGE_HOSTS = {"greenmedical.bwcdn.net"}
MONOHYDRATE_TERMS = ("monohydr", "creapure")
BLOCK_UNCOMPARABLE = ("capsul", "kapsl", "tablet", "pre workout", "pre-workout",
                      "matrix", "complex", "komplex", "mix", "blend")

def validate_example(base, sample):
    """Requires exact real exemplar, so a guessed commercial URL never ships."""
    result = classify_product_link(base, sample)
    if result.get("scheme") != "merchant_direct_query":
        raise PublishError("Approved product-link sample uses an unsupported tracking scheme")
    p = urlsplit(sample)
    q = parse_qs(p.query)
    # Dynamic-link generators may rewrite the canonical product route and
    # omit variant=392. The essential proof is a NON-HOMEPAGE NaMaximum
    # product with the same campaign attribution IDs as the base link.
    if p.port is not None or p.path.rstrip("/") in ("", "/") or p.path.startswith("//"):
        raise PublishError("Affiliate sample must be a normal HTTPS product route")
    if q.get("utm_medium") not in (["affiliate"], []):
        raise PublishError("Affiliate sample uses unexpected traffic medium")
    # Sample direct-query tracking params must correspond to base campaign.
    affiliate_signature(base)
    return True

def build_tracked_url(source_url, base, sample, *, source_context=None):
    validate_example(base, sample)
    if source_context not in (None, "creatine"):
        raise PublishError("Unsupported affiliate origin context")
    product = urlsplit(source_url)
    if (product.scheme != "https" or product.hostname not in PRODUCT_HOSTS or
        product.username or product.password or product.fragment or
        product.port is not None or not product.path or
        product.path.rstrip("/") in ("", "/") or product.path.startswith("//")):
        raise PublishError("Invalid exact product destination")
    # Avoid merchant-homepage CTAs, nonstandard ports and broken/ambiguous
    # product variants; a tracked link must still resolve to ONE actual offer.
    source_params = parse_qsl(product.query, keep_blank_values=True)
    if (any(k not in ALLOWED_PRODUCT_PARAMS or not v for k, v in source_params)
            or len(source_params) > 1):
        raise PublishError("Ambiguous URL parameters in product feed")
    bp = urlsplit(base)
    base_params = parse_qs(bp.query)
    if source_context == "creatine" and ("data1" in base_params or "data2" in base_params):
        raise PublishError("Affial base already has origin tags; refuse to overwrite")
    outgoing = source_params + [(k, base_params[k][0]) for k in AFFIL_KEYS]
    if source_context == "creatine":
        outgoing += list(CREATINE_PILOT_PARAMS)
    link = urlunsplit(("https", product.netloc, product.path, urlencode(outgoing), ""))
    # Validate effective tracking/signature exactly as sample.
    if classify_product_link(base, link).get("scheme") != "merchant_direct_query":
        raise PublishError("Generated product link failed affiliate signature check")
    return link

def safe_image(src):
    p = urlsplit(src or "")
    if p.scheme == "https" and p.hostname in IMAGE_HOSTS and not p.username and not p.password:
        return src
    return None

def shortlist(catalog, base, sample, budget=1500):
    # Filter the entire feed for comparable monohydrate products BEFORE ranking.
    # Previously the cheapest twenty general creatine offers could crowd out
    # relevant powder variants and falsely yield an empty selection.
    eligible = [
        o for o in catalog.get("products", [])
        if any(t in (o.get("title") or "").casefold() for t in MONOHYDRATE_TERMS)
        and not any(t in (o.get("title") or "").casefold() for t in BLOCK_UNCOMPARABLE)
    ]
    # Compare the complete bounded eligible feed BEFORE selecting six
    # published cards: top 150 on unit price can hide the lowest upfront pack.
    items = select_offers({"products": eligible}, "creatine", max_price=budget,
                          min_mass_g=200, limit=None)
    images_by_id = {}
    for source_item in catalog.get("products", []):
        # Match the first source row as the former next(...) image lookup did.
        images_by_id.setdefault(str(source_item.get("id")),
                                source_item.get("image_url"))
    candidates=[]
    for p in items:
        try:
            url = build_tracked_url(p["source_url"], base, sample,
                                    source_context="creatine")
        except (PublishError, ValueError):
            continue
        image=safe_image(images_by_id.get(p["id"]) or "")
        candidates.append({**p, "tracked_url":url,"image":image})
    # Group flavors of the SAME powder at the same mass.
    # Without this, the cheapest 6 results were all 1 kg flavor variants.
    families={}
    for p in candidates:
        key=(urlsplit(p["source_url"]).path.rstrip("/"),p["mass_g"])
        natural=any(term in p["title"].casefold() for term in
                    ("natural","neochucen","bez příchutě","bez prichute","unflavored"))
        if key not in families:
            families[key]=(natural,p)
        else:
            prior_natural, prior=families[key]
            # A more expensive unflavored option must not replace the
            # actual cheapest eligible flavor within the same source
            # product family and package mass. Only prefer unflavored on
            # an exact pack-price tie; never use affiliate commission.
            if (p["price_czk"] < prior["price_czk"]
                    or (p["price_czk"] == prior["price_czk"]
                        and natural and not prior_natural)):
                families[key]=(natural,p)
    result=[p for _,p in families.values()]
    result.sort(key=lambda p:(p["price_per_100g_powder_czk"],p["price_czk"],p["title"]))
    if len(result) < 2:
        raise PublishError("Not enough distinct creatine product/mass families; refuse repeated flavor offers")
    return choose_price_scenarios(result, limit=6)[0]

MODEL_MASS = 300

def model_checkout(offer):
    """Compare equal powder mass consumed with purchasing whole packages."""
    mass = offer["mass_g"]
    price = Decimal(str(offer["price_czk"]))
    packs = (MODEL_MASS + mass - 1) // mass
    portion = (price * 3 / mass).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    consumed = (price * MODEL_MASS / mass).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return portion, consumed, packs, price * packs, packs * mass - MODEL_MASS

def comparison_overview(chosen):
    """Same selected variants as full cards; no new merchant destinations."""
    rows = []
    lowest_pack_price = min(offer['price_czk'] for offer in chosen)
    for i, offer in enumerate(chosen, 1):
        portion, consumed, packs, checkout, remaining = model_checkout(offer)
        title = html.escape(offer["title"])
        price = f'{offer["price_czk"]:,.2f}'.replace(",", "\u00a0").replace(".", ",")
        unit = f'{offer["price_per_100g_powder_czk"]:,.2f}'.replace(",", "\u00a0").replace(".", ",")
        rows.append(
            '<a data-xfit-creatine-compare="'+str(i)+'" href="#xfit-offer-'+str(i)+'" data-google-vignette="false" '
            'style="display:block;min-width:0;box-sizing:border-box;min-height:110px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong style="display:block;color:#115e59;">'+title+'</strong>'
            '<span style="display:block;margin:4px 0;font-size:.9em;">'+str(offer["mass_g"])+' g · '+price+' Kč za balení</span>'
            '<strong style="display:block;font-size:1.15em;color:#115e59;">'+unit+' Kč / 100 g prášku</strong>'
            '<span data-xfit-creatine-portion style="display:block;margin:6px 0;font-size:.9em;">3 g prášku: '+money(portion)+'</span>'
            '<span data-xfit-creatine-consumed style="display:block;font-size:.85em;">300 g spotřeby: '+money(consumed)+'</span>'
            '<span data-xfit-creatine-checkout style="display:block;font-size:.9em;font-weight:700;">Nákup alespoň 300 g: '+money(checkout)+'</span>'
            '<span data-xfit-creatine-packs style="display:block;font-size:.85em;">Balení: '+str(packs)+' · zůstane '+str(remaining)+' g</span>'
            + ('<span data-xfit-lowest-pack="true" style="display:block;font-size:.85em;font-weight:700;color:#115e59;margin-top:4px;">Nejnižší cena balení ve výběru</span>' if offer["price_czk"] == lowest_pack_price else '') +
            '<span style="display:block;font-size:.85em;margin-top:4px;color:#33453e;">Detail varianty <span aria-hidden="true">→</span></span></a>'
        )
    checkout_index = min(range(len(chosen)), key=lambda i: (model_checkout(chosen[i])[3], chosen[i]["price_czk"], i))
    best = chosen[checkout_index]
    return (
        '<section id="xfit-creatine-compare" class="google-anno-skip" aria-label="Rychlé porovnání všech balení" style="box-sizing:border-box;max-width:100%;margin:16px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
        '<h2 style="margin:0 0 8px;font-size:1.3rem;line-height:1.3;color:#172d26;">Všechna balení na jednom místě</h2>'
        '<p style="margin:0 0 12px;font-size:.9em;">'+str(len(chosen))+' vybraných nabídek z jednoho obchodu, seřazeno podle ceny za 100 g prášku. Cena bez dopravy; nejde o srovnání čistoty ani kvality.</p>'
        '<p style="margin:0 0 12px;font-size:.9em;"><strong>Model 300 g = 100 × 3 g prášku.</strong> Pouze srovnání nákladů, nikoli doporučené dávkování, délka užívání, potřeba nakoupit zásobu ani údaj o čistém kreatinu. Cena spotřeby je poměrná; při nákupu zaplatíte celá balení. Zbytek je nespotřebované množství, ne nutně odpad.</p>'
        '<p data-xfit-creatine-lowest-checkout style="padding:10px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><strong>Nejnižší útrata za celá balení pro model 300 g:</strong> <a data-google-vignette="false" href="#xfit-offer-'+str(checkout_index+1)+'">'+html.escape(best["title"])+'</a> · <strong data-xfit-creatine-checkout-min>'+money(model_checkout(best)[3])+'</strong> bez dopravy. Jen mezi zobrazenými variantami.</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;max-width:100%;box-sizing:border-box;">'+''.join(rows)+'</div>'
        '<p style="margin:10px 0 0;"><a href="#xfit-vyber-podle-rozpoctu" style="display:block;min-height:44px;box-sizing:border-box;padding:10px 12px;background:#115e59;color:#fff;border-radius:8px;text-decoration:none;font-weight:700;">Vybrat podle maximálního rozpočtu <span aria-hidden="true">→</span></a></p></section>'
    )


def build_document(catalog, base, sample):
    chosen = shortlist(catalog, base, sample)
    bits = [
      '<p><strong>Jak vybrat kreatin bez zbytečného přeplácení?</strong> '
      '<a href="#xfit-need" style="display:inline-block;padding:12px 0;">'
      'Ověřit potřebu bez nákupu</a>. '
      'Pro většinu zdravých dospělých, kteří pravidelně silově nebo intenzivně trénují, '
      'je často nejpraktičtější volbou kreatin monohydrát. '
      'Tento přehled srovnává nabídky podle ceny a hmotnosti balení, '
      'nikoli podle marketingových superlativů.</p>',
      catalog_retrieval_notice(catalog),
      '<p><strong>Zdravotní omezení:</strong> Při známém onemocnění ledvin či jater '
      'nebo nejasných krevních testech výběr nejdřív proberte s lékařem. '
      'Pokud kreatin nepotřebujete, nemusíte kupovat nic.</p>',
      '<p><strong>Rozpočet a doprava:</strong> Uvedené ceny a rozpočtové limity '
      'zahrnují pouze cenu balení, bez dopravy a případných poplatků za platbu. '
      'Konečnou částku ověřte v košíku prodejce. '
      'Pokud by překročila váš rozpočet, nemusíte nákup dokončit ani přidávat '
      'další zboží jen kvůli dopravě zdarma.</p>',
      '<p><strong>Rozsah srovnání:</strong> Vybíráme pouze z katalogu '
      'jediného prodejce, NaMaximum.cz, nikoli z celého trhu. '
      'Pořadí podle ceny není nezávislý test kvality ani účinnosti. '
      'Před nákupem můžete porovnat stejné balení i u jiných prodejců.</p>',
      quick_pick(chosen, product_kind="creatine"),
      comparison_overview(chosen),
      '<nav aria-label="Rychlá navigace poradcem"><ul style="padding-left:24px;">'
      '<li><a href="#xfit-need" style="display:inline-block;padding:12px 0;">'
      'Potřebuji vůbec doplněk?</a></li>'
      '<li><a href="#xfit-vyber-podle-rozpoctu" style="display:inline-block;padding:12px 0;">'
      'Vybrat podle rozpočtu</a></li>'
      '<li><a href="#xfit-offers" style="display:inline-block;padding:12px 0;">'
      'Porovnat balení a ceny</a></li></ul></nav>',
      '<p><strong>Jak používat výběr:</strong> Porovnejte cenu za 100 g prášku, '
      'velikost balení a celkovou cenu. Nezaměňujte cenu za 100 g výrobku '
      's přesnou cenou za 100 g čistého kreatinu – čistotu konkrétních '
      'výrobků ověřujte na obalu. Ceny a dostupnost se mohou měnit.</p>',
      '<h2>Než koupíte kreatin: tři rychlé otázky</h2>',
      '<details id="xfit-need" open><summary style="min-height:44px;box-sizing:border-box;padding:12px 0;"><strong>Začínám cvičit. Potřebuji ho hned?</strong></summary>'
      '<p>Ne. Pravidelný trénink, dostatek jídla, spánek a realistický plán mají přednost. '
      'Pokud zatím nevíte, co vám schází, začněte průvodcem '
      '<a href="https://xfit.cz/xfit-os-doplnky-pro-zacatecniky/">doplňky stravy pro začátečníky</a>. '
      'Úplně dobrá volba je dnes nekoupit nic.</p></details>',
      '<details><summary style="min-height:44px;box-sizing:border-box;padding:12px 0;"><strong>Trénuji silově a chci vybrat jednoduchý produkt</strong></summary>'
      '<p>Pokud jste zdravý dospělý a kreatin pro vás dává smysl, '
      'porovnejte monohydrát podle skutečného složení, ceny a velikosti balení. '
      'Zde jsou produkty seřazené podle ceny za 100 g baleného prášku, '
      'nikoli podle výše provize.</p></details>',
      '<details><summary style="min-height:44px;box-sizing:border-box;padding:12px 0;"><strong>Mám obavy o ledviny, játra nebo krevní testy</strong></summary>'
      '<p>Nejdříve si ověřte, co se skutečně ví. '
      '<a href="https://xfit.cz/kreatin-a-jeho-vliv-na-ledviny-a-jatra/">'
      'Průvodce kreatinem, ledvinami a játry</a> vysvětluje rozdíl mezi '
      'kreatinem a kreatininem, výsledky studií a kdy řešit nález s lékařem. '
      'Při známém onemocnění ledvin či jater nebo nejasných testech vybírejte '
      'doplněk až po individuální zdravotní konzultaci.</p></details>',
      price_tradeoff(chosen, product_kind="creatine"),
      budget_choices(chosen, (500, 1000, 1500), product_kind="creatine"),
      '<h2 id="xfit-offers">Kreatin monohydrát – přehled ověřených produktových nabídek</h2>',
      '<p><em>Obsahuje affiliate odkazy na NaMaximum.cz přes síť Affial. '
      'Pokud přes odkaz nakoupíte, Xfit.cz může získat provizi. '
      'Řazení je podle ceny za 100 g baleného prášku, nikoli výše provize.</em></p>',
      '<p><strong>Vybrané možnosti:</strong> odlišné výrobky nebo gramáže, ne šest příchutí téhož balení.</p>',
      '<p><strong>Dostupnost:</strong> z XML vyřazujeme výslovně nedostupné '
      'nabídky, předobjednávky a produkty s uvedenou expedicí delší než 7 dní. '
      'U nabídky bez doložené dostupnosti to výslovně uvádíme. '
      'Údaj z katalogu není živou rezervací; stav ověřte v obchodě.</p>',
        model_portion_intro("creatine"),
      '<div class="xfit-product-cards" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:12px;max-width:100%;box-sizing:border-box;">'
    ]
    lowest_pack_price = min(offer["price_czk"] for offer in chosen)
    for i,offer in enumerate(chosen):
        disclosure_id="xfit-creatine-partner-"+str(i+1)
        title=html.escape(offer["title"])
        href=html.escape(offer["tracked_url"],quote=True)
        # Preserve the selector's precision so the displayed prices explain
        # the ranking; format decimal and thousands separators for Czech readers.
        price=f'{offer["price_czk"]:,.2f}'.replace(",", "\u00a0").replace(".", ",")
        unit=f'{offer["price_per_100g_powder_czk"]:,.2f}'.replace(",", "\u00a0").replace(".", ",")
        label="Nejnižší jednotková cena ve výběru" if i==0 else "Alternativa podle ceny a velikosti balení"
        if offer["price_czk"] == lowest_pack_price:
            label = (label + " · Nejnižší cena balení ve výběru" if i == 0 else
                     "Nejnižší cena balení ve výběru")
        image=('<p><img src="'+html.escape(offer["image"],quote=True)+
               '" alt="'+title+'" loading="lazy" width="120" height="120" style="display:block;margin:0 auto;max-width:100%;width:120px;height:120px;object-fit:contain;" /></p>'
               if offer["image"] else "")
        bits.append('<article class="xfit-product-card" id="xfit-offer-'+str(i+1)+'" style="display:flex;flex-direction:column;min-width:0;box-sizing:border-box;scroll-margin-top:100px;border:1px solid #b9d1c8;'
            'border-radius:12px;padding:12px;margin:0;background:#ffffff;color:#172d26;overflow-wrap:anywhere;">'
            '<h3 style="font-size:1.05rem;line-height:1.35;margin:0 0 8px;color:#172d26;">'+title+'</h3>'+image+
            '<p><strong>'+label+'</strong></p>'
            '<p><strong style="font-size:1.3em;color:#115e59;">Cena: '+price+' Kč</strong> · Balení: '+
            str(offer["mass_g"])+' g</p>'
            '<p><strong>Cena za 100 g prášku: '+unit+' Kč</strong></p>'
            '<p data-xfit-availability="'+offer["availability_state"]+'">'+
            delivery_note(offer)+'</p>'
            +model_portion_line(offer, "creatine")+
            '<p><small id="'+disclosure_id+'">Partnerský odkaz · Xfit.cz může získat provizi. '
            'Cena bez dopravy a poplatků. NaMaximum.cz · nová karta</small></p>'
            '<p style="margin:auto 0 0;padding-top:8px;"><a'+card_click_attributes(offer["id"], "creatine")+' href="'+href+'" rel="sponsored nofollow noopener noreferrer" '
            'aria-label="Ověřit cenu a dostupnost produktu '+html.escape(offer["title"],quote=True)+' na NaMaximum.cz (nová karta)" '
            'aria-describedby="'+disclosure_id+'" '
            'target="_blank" style="display:block;padding:12px 10px;min-height:44px;box-sizing:border-box;text-align:center;line-height:1.4;'
            'background-color:#116a70;color:#ffffff;text-decoration:none;font-weight:700;'
            'border-radius:8px;">Ověřit cenu a dostupnost</a></p>'
            '<p><a href="#xfit-vyber-podle-rozpoctu" '
            'style="display:inline-block;padding:12px 0;">'
            'Zpět k výběru podle rozpočtu</a></p>'
            '</article>')
    bits += [
      '</div>',
      '<h2>Kdy má kreatin smysl?</h2>',
      '<p>Kreatin monohydrát patří k nejlépe prozkoumaným sportovním doplňkům. '
      'Podle odborných přehledů může při pravidelném tréninku zlepšovat výkon '
      'při opakovaných krátkých intenzivních výkonech. Nejde ale o náhradu tréninku, '
      'odpočinku a běžné stravy.</p>',
      '<h2>Co zkontrolovat před nákupem</h2>',
      '<ul><li><strong>Složení:</strong> zda jde opravdu o monohydrát bez zbytečných směsí.</li>'
      '<li><strong>Gramáž:</strong> větší balení nemusí být vždy nejvýhodnější.</li>'
      '<li><strong>Cena za 100 g:</strong> srovnání zde používá hmotnost celého prášku.</li>'
      '<li><strong>Informace výrobce:</strong> deklarovaná čistota, dávkování a upozornění.</li></ul>',
      '<h2>Časté otázky</h2><h3>Je Creapure automaticky nejlepší?</h3>',
      '<p>Creapure je značka suroviny. Při rozhodování záleží také na '
      'deklarovaném složení, transparentnosti výrobce a ceně. '
      'Samotný název na obalu není důkazem lepšího výkonu než u '
      'jiných kvalitních monohydrátů.</p>',
      '<h3>Kolik kreatinu užívat?</h3>',
      '<p>Ve výzkumu sportovní výkonnosti se často používá dlouhodobý '
      'příjem přibližně 3–5 g kreatin monohydrátu denně u zdravých dospělých. '
      'Konkrétní užívání se musí řídit zdravotním stavem a informacemi '
      'na výrobku; při onemocnění ledvin nebo jiné zdravotní nejistotě '
      'je vhodné poradit se s lékařem.</p>',
      '<p><strong>Nejste si jistí, zda zvolit kreatin, nebo protein?</strong> '
      '<a href="https://xfit.cz/xfit-os-kreatin-nebo-protein/">'
      'Otevřete praktický rozhodovací pomocník</a> – zahrnuje i možnost '
      'nekoupit žádný doplněk.</p>',
      '<p><strong>Související průvodce:</strong> '
      '<a href="https://xfit.cz/xfit-os-protein-guide/">Jak vybrat protein</a>.</p>',
      '<h2>Zdroje a metodika</h2>',
      '<p>Informace o použití kreatinu vycházejí z odborných souhrnů '
      '<a href="https://ods.od.nih.gov/factsheets/ExerciseAndAthleticPerformance-HealthProfessional/">'
      'NIH Office of Dietary Supplements</a> a '
      '<a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC5469049/">'
      'stanoviska ISSN ke kreatinu</a>. '
      'Ceny pocházejí z produktového XML NaMaximum; z nabídky jsou vyřazeny '
      'kapsle, tablety, nejednoznačné směsi a výrobky bez rozpoznatelné gramáže. '
      'Proklik je affiliate, ale pořadí neurčuje provize.</p>',
      '<p><small>Informativní výběr pro dospělé; nejedná se o individuální '
      'zdravotní doporučení. Ceny a dostupnost ověřte v obchodě.</small></p>'
    ]
    return {
      "slug": SLUG,
      "title": "Jak vybrat kreatin: srovnání cen a balení monohydrátu",
      "excerpt": "Kreatin monohydrát: přehled nabídek NaMaximum, gramáže, ceny za 100 g a praktická kritéria výběru. Přehledná metodika a transparentní affiliate odkazy.",
      "content": "\n".join(bits),
    }

def publish_if_changed(doc):
    """Don't rewrite WP post unless actual copy or offer data changed."""
    base=normalized_base()
    rows=wp_request(base,"posts?slug="+SLUG+
        "&context=edit&status=any&per_page=10&_fields=id,slug,status,content,link")
    if not isinstance(rows,list):
        raise PublishError("Unexpected post lookup response")
    matches=[p for p in rows if p.get("slug")==SLUG]
    if len(matches)>1:
        raise PublishError("Duplicate guide slug: abort")
    full_content=MARKER+"\n"+doc["content"]
    if matches:
        p=matches[0]
        if MARKER not in existing_content(p):
            raise PublishError("Existing article does not belong to Xfit Growth OS")
        raw=(p.get("content") or {}).get("raw","")
        if p.get("status")=="publish" and raw.strip()==full_content.strip():
            # A previous POST can have succeeded while public cache stayed stale.
            # No new WP write here, but ALWAYS prove the public body is current.
            verify_public(p.get("link", ""), doc["title"], full_content)
            return {"state":"unchanged_public_verified","url":p.get("link"),"post_id":p.get("id")}
    from scripts.wp_publish import validate_document
    result=publish(validate_document(doc),live=True)
    return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--catalog",default="reports/private-greenmedical-catalog.json")
    ap.add_argument("--deploy",action="store_true")
    args=ap.parse_args()
    base=os.getenv("XFIT_AFFIL_DEFAULT_LINK","")
    sample=os.getenv("XFIT_AFFIL_SAMPLE_PRODUCT_LINK","")
    if not base or not sample:
        raise PublishError("Missing approved affiliate base or sample link secret")
    catalog=json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    if catalog.get("merchant")!="namaximum.cz" or not catalog.get("merchant_match"):
        raise PublishError("Merchant mismatch in XML; cannot build guide")
    verified_catalog_fetch_time(catalog, required=True)
    doc=build_document(catalog,base,sample)
    if not args.deploy:
        print(json.dumps({"state":"guide_dry_run","slug":SLUG,
             "chars":len(doc["content"]),"public_site_modified":False}))
        return
    result=publish_if_changed(doc)
    print(json.dumps({"state":result["state"],"url":result.get("url"),
        "post_id":result.get("post_id"),"public_site_modified":result["state"]=="live_verified"},
        ensure_ascii=False))

if __name__=="__main__":
    try:
        main()
    except (ValueError, PublishError, OSError, KeyError, json.JSONDecodeError) as e:
        print("XFIT_GUIDE_ERROR: "+type(e).__name__+(": "+str(e) if isinstance(e,PublishError) else ""),file=sys.stderr)
        sys.exit(2)
