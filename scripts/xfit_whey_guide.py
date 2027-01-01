#!/usr/bin/env python3
"""NaMaximum whey comparison for Xfit; independently updates a single owned WP page.

Prices are from real feed; ranking uses package powder mass, not protein grams.
Affiliate links are generated only if owner-supplied original sample validates.
"""
import argparse
import html
import json
import os
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlsplit
from scripts.xfit_creatine_guide import build_tracked_url, safe_image
from scripts.xfit_select import select_offers, choose_price_scenarios
from scripts.xfit_click_metadata import card_click_attributes
from scripts.xfit_budget_choices import budget_choices, money
from scripts.xfit_price_tradeoff import price_tradeoff
from scripts.xfit_model_portions import model_portion_intro, model_portion_line
from scripts.xfit_availability import delivery_note
from scripts.xfit_quick_pick import quick_pick
from scripts.xfit_catalog_retrieval import (verified_catalog_fetch_time,
                                            catalog_retrieval_notice)
from scripts.wp_publish import PublishError, normalized_base, MARKER, existing_content, wp_request, validate_document, publish, verify_public

SLUG = "xfit-os-syrovatkovy-protein-porovnani"
RISK_WORDS = ("mass gainer", "gain mass", "gainer", "kapsl", "tablet", "capsule", "protein bar", "tycink", "tyčink",
              "collagen", "kolagen", "creatine", "kreatin", "electrolyt", "elektrolyt", "pre-workout", "pre workout")
def kind_label(title):
    lower=title.casefold()
    if any(w in lower for w in ("isolate", "isolat", "izolat", "izolát", "wpi")):
        return "Pravděpodobně izolát – ověřit etiketu"
    if any(w in lower for w in ("koncentr", "concentr", "wpc")):
        return "Pravděpodobně koncentrát – ověřit etiketu"
    return "Typ ověřit na etiketě"

MODEL_MASS = 900

def model_checkout(offer):
    """Price of powder consumed vs actual purchase of whole packages."""
    mass = offer["mass_g"]
    price = Decimal(str(offer["price_czk"]))
    packs = (MODEL_MASS + mass - 1) // mass
    portion = (price * 30 / mass).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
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
            '<a data-xfit-whey-compare="'+str(i)+'" href="#xfit-offer-'+str(i)+'" data-google-vignette="false" '
            'style="display:block;min-width:0;box-sizing:border-box;min-height:110px;padding:12px;border:1px solid #b9d1c8;border-radius:10px;background:#fff;color:#172d26;text-decoration:none;overflow-wrap:anywhere;line-height:1.4;">'
            '<strong style="display:block;color:#115e59;">'+title+'</strong>'
            '<span style="display:block;margin:4px 0;font-size:.9em;">'+str(offer["mass_g"])+' g · '+price+' Kč za balení</span>'
            '<strong style="display:block;font-size:1.15em;color:#115e59;">'+unit+' Kč / 100 g prášku</strong>'
            '<span data-xfit-whey-portion style="display:block;margin:6px 0;font-size:.9em;">30 g prášku: '+money(portion)+'</span>'
            '<span data-xfit-whey-consumed style="display:block;font-size:.85em;">900 g spotřeby: '+money(consumed)+'</span>'
            '<span data-xfit-whey-checkout style="display:block;font-size:.9em;font-weight:700;">Nákup alespoň 900 g: '+money(checkout)+'</span>'
            '<span data-xfit-whey-packs style="display:block;font-size:.85em;">Balení: '+str(packs)+' · zůstane '+str(remaining)+' g</span>'
            + ('<span data-xfit-lowest-pack="true" style="display:block;font-size:.85em;font-weight:700;color:#115e59;margin-top:4px;">Nejnižší cena balení ve výběru</span>' if offer["price_czk"] == lowest_pack_price else '') +
            '<span style="display:block;font-size:.85em;margin-top:4px;color:#33453e;">Detail varianty <span aria-hidden="true">→</span></span></a>'
        )
    checkout_index = min(range(len(chosen)), key=lambda i: (model_checkout(chosen[i])[3], chosen[i]["price_czk"], i))
    best = chosen[checkout_index]
    _, _, pack_count, total, leftover = model_checkout(best)
    return (
        '<section id="xfit-whey-compare" class="google-anno-skip" aria-label="Rychlé porovnání všech balení" style="box-sizing:border-box;max-width:100%;margin:16px 0;padding:12px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;">'
        '<h2 style="margin:0 0 8px;font-size:1.3rem;line-height:1.3;color:#172d26;">Všechna balení na jednom místě</h2>'
        '<p style="margin:0 0 12px;font-size:.9em;">'+str(len(chosen))+' vybraných nabídek z jednoho obchodu, seřazeno podle ceny za 100 g prášku. Cena bez dopravy; nejde o cenu čistých bílkovin ani srovnání kvality.</p>'
        '<p style="margin:0 0 12px;font-size:.9em;"><strong>Model 900 g = 30 × 30 g prášku.</strong> Jde jen o cenový scénář, nikoli doporučené dávkování ani 900 g skutečných bílkovin. Cena spotřeby je poměrná; při objednávce zaplatíte celá balení. Zbytek můžete využít později, pokud to dovolí etiketa a skladování.</p>'
        '<p data-xfit-whey-lowest-checkout style="padding:10px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><strong>Nejnižší útrata za celá balení pro model 900 g:</strong> <a data-google-vignette="false" href="#xfit-offer-'+str(checkout_index+1)+'">'+html.escape(best["title"])+'</a> · <strong data-xfit-whey-checkout-min>'+money(total)+'</strong> bez dopravy. Jen mezi zobrazenými variantami.'
        '<span style="display:block;margin-top:6px;">Nákup: '+str(pack_count)+' × '+str(best["mass_g"])+' g. Po využití 900 g zbude '+str(leftover)+' g prášku.</span></p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;max-width:100%;box-sizing:border-box;">'+''.join(rows)+'</div>'
        '<p style="margin:10px 0 0;"><a href="#xfit-vyber-podle-rozpoctu" style="display:block;min-height:44px;box-sizing:border-box;padding:10px 12px;background:#115e59;color:#fff;border-radius:8px;text-decoration:none;font-weight:700;">Vybrat podle maximálního rozpočtu <span aria-hidden="true">→</span></a></p></section>'
    )


def build_document(catalog, base, sample):
    if catalog.get("merchant") != "namaximum.cz" or not catalog.get("merchant_match"):
        raise PublishError("Wrong merchant feed")
    # Use entire eligible catalog, then group flavor variants by product family
    # and gram weight to offer actual decisions rather than six labels of one SKU.
    # The 150 best CZK/100g options cannot prove the lowest up-front price.
    # Inspect every source-eligible offer, then filter blends/flavors and rank.
    candidates = select_offers(catalog, "whey", max_price=2000, min_mass_g=500, limit=None)
    images_by_id = {}
    for source_item in catalog.get("products", []):
        # Match the first source row as the former next(...) image lookup did.
        images_by_id.setdefault(str(source_item.get("id")),
                                source_item.get("image_url"))
    group={}
    for p in candidates:
        title=p["title"].casefold()
        if any(w in title for w in RISK_WORDS):
            continue
        try:
            deeplink=build_tracked_url(p["source_url"],base,sample)
        except (PublishError,ValueError):
            continue
        image=safe_image(images_by_id.get(p["id"]) or "")
        key=(urlsplit(p["source_url"]).path.rstrip("/"),p["mass_g"])
        natural=any(w in title for w in ("natural","neochucen","bez příchutě","bez prichute","unflavored"))
        choice={**p,"affiliate_url":deeplink,"image":image}
        if key not in group:
            group[key]=(natural,choice)
        else:
            prior_natural,prior=group[key]
            # Price-first representation within an already comparable
            # merchant family/mass. An unflavored pack wins only a price
            # tie; a pricier flavor must not hide a cheaper one.
            if (choice["price_czk"] < prior["price_czk"]
                    or (choice["price_czk"] == prior["price_czk"]
                        and natural and not prior_natural)):
                group[key]=(natural,choice)
    chosen=[p for _,p in group.values()]
    chosen.sort(key=lambda p:(p["price_per_100g_powder_czk"],p["price_czk"],p["title"]))
    if len(chosen)<2:
        raise PublishError("Not enough distinct whey product/size families")
    chosen=choose_price_scenarios(chosen, limit=6)[0]
    parts=[
        '<p><strong>Výběr syrovátkového proteinu nemusí začínat značkou.</strong> '
        '<a href="#xfit-need" style="display:inline-block;padding:12px 0;">'
        'Ověřit potřebu bez nákupu</a>. '
        'Nejdříve zvažte, zda vám vyhovuje mléčná bílkovina, co říká etiketa '
        'o složení a jakou porci chcete. Teprve potom má smysl srovnávat cenu.</p>',
        catalog_retrieval_notice(catalog),
        '<p id="xfit-milk-allergy"><strong>Mléčná alergie: pozor i na izolát.</strong> '
        'Syrovátka pochází z mléka. Při alergii na mléčnou bílkovinu ji '
        'nepovažujte za bezpečnou volbu; izolát není zárukou absence mléčných '
        'alergenů. <a href="https://xfit.cz/xfit-os-jak-vybrat-rostlinny-protein/">'
        'Jak vybrat rostlinný protein</a>.</p>',
        '<p><strong>Rozpočet a doprava:</strong> Uvedené ceny a rozpočtové limity '
        'zahrnují pouze cenu balení, bez dopravy a případných poplatků za platbu. '
        'Konečnou částku ověřte v košíku prodejce. '
        'Pokud by překročila váš rozpočet, nemusíte nákup dokončit ani přidávat '
        'další zboží jen kvůli dopravě zdarma.</p>',
        '<p><strong>Rozsah srovnání:</strong> Vybíráme pouze z katalogu '
        'jediného prodejce, NaMaximum.cz, nikoli z celého trhu. '
        'Pořadí podle ceny není nezávislý test kvality ani účinnosti. '
        'Před nákupem můžete porovnat stejné balení i u jiných prodejců. '
        'Cena za 100 g se vztahuje k prášku.</p>',
        quick_pick(chosen, product_kind="whey"),
        comparison_overview(chosen),
        '<nav aria-label="Rychlá navigace poradcem"><ul style="padding-left:24px;">'
        '<li><a href="#xfit-need" style="display:inline-block;padding:12px 0;">'
        'Potřebuji vůbec doplněk?</a></li>'
        '<li><a href="#xfit-vyber-podle-rozpoctu" style="display:inline-block;padding:12px 0;">'
        'Vybrat podle rozpočtu</a></li>'
        '<li><a href="#xfit-offers" style="display:inline-block;padding:12px 0;">'
        'Porovnat balení a ceny</a></li></ul></nav>',
        '<p><strong>Jak srovnáváme:</strong> pro výpočet ceny za 100 g skutečných '
        'bílkovin bychom potřebovali spolehlivý údaj o jejich obsahu pro každou '
        'variantu. Z názvu ani ceny ho nelze odhadnout. Ceny se mohou měnit.</p>',
        '<h2>Než koupíte protein: krátký rozhodovací rozcestník</h2>',
        '<details id="xfit-need" open><summary style="min-height:44px;box-sizing:border-box;padding:12px 0;"><strong>Musím protein kupovat, abych nabral svaly?</strong></summary>'
        '<p>Ne. Proteinový prášek je praktický způsob doplnění bílkovin, pokud je '
        'nedokážete pohodlně získat běžným jídlem. Bez pravidelného tréninku, '
        'celkově vhodné stravy a regenerace nedává nákup sám o sobě smysl. '
        'Začněte <a href="https://xfit.cz/xfit-os-doplnky-pro-zacatecniky/">'
        'nezávislým průvodcem doplňky pro začátečníky</a>.</p></details>',
        '<details><summary style="min-height:44px;box-sizing:border-box;padding:12px 0;"><strong>WPC, nebo izolát WPI?</strong></summary>'
        '<p>Koncentrát bývá cenově dostupnější. Izolát může mít nižší podíl laktózy '
        'a vyšší podíl bílkovin na 100 g prášku, ale přesná čísla závisejí na '
        'konkrétním výrobku. Dražší izolát není automaticky lepší volba. '
        'Vždy zkontrolujte etiketu a alergeny.</p></details>',
        '<details><summary style="min-height:44px;box-sizing:border-box;padding:12px 0;"><strong>Držím veganskou stravu nebo mám zdravotní omezení</strong></summary>'
        '<p>Pro veganské stravování zvažte vhodné rostlinné zdroje. '
        'Při zdravotním omezení výběr řešte s kvalifikovaným odborníkem.</p></details>',
        price_tradeoff(chosen, product_kind="whey"),
      budget_choices(chosen, (750, 1200, 2000), product_kind="whey"),
        '<h2 id="xfit-offers">Syrovátkové proteiny – porovnání balení a ceny</h2>',
        '<p><em>Partnerské odkazy (Affial / NaMaximum.cz). Při nákupu přes odkaz '
        'může Xfit.cz získat provizi. Pořadí určuje jednotková cena za hmotnost '
        'prášku, nikoliv provize.</em></p>',
        '<p><strong>Vybrané možnosti:</strong> uvádíme různé výrobky či velikosti balení, ne opakované příchutě stejného prášku.</p>',
        '<p><strong>Dostupnost:</strong> z XML vyřazujeme výslovně nedostupné nabídky, '
        'předobjednávky a produkty s uvedenou expedicí delší než 7 dní. '
        'Pokud katalog dostupnost nepotvrzuje, u konkrétní karty to přiznáváme. '
        'Jde o stav při načtení XML, nikoli živou kontrolu skladu; finální '
        'dostupnost zkontrolujte u prodejce.</p>',
        model_portion_intro("whey"),
        '<div class="xfit-product-cards google-anno-skip" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:12px;max-width:100%;box-sizing:border-box;">'
    ]
    lowest_pack_price = min(offer["price_czk"] for offer in chosen)
    for index,item in enumerate(chosen):
        disclosure_id = "xfit-whey-partner-" + str(index + 1)
        title=html.escape(item["title"])
        kind=html.escape(kind_label(item["title"]))
        # Keep the selector's two-decimal precision so distinct ranked prices
        # remain distinguishable; use Czech decimal and thousands separators.
        price=f'{item["price_czk"]:,.2f}'.replace(",", "\u00a0").replace(".", ",")
        unit=f'{item["price_per_100g_powder_czk"]:,.2f}'.replace(",", "\u00a0").replace(".", ",")
        link=html.escape(item["affiliate_url"],quote=True)
        img=('<p><img src="'+html.escape(item["image"],quote=True)+
             '" alt="'+title+'" loading="lazy" width="120" height="120" style="display:block;margin:0 auto;max-width:100%;width:120px;height:120px;object-fit:contain;" /></p>'
             if item["image"] else "")
        label="Nejnižší jednotková cena ve výběru" if index==0 else "Další velikost nebo typ prášku"
        if item["price_czk"] == lowest_pack_price:
            label = (label + " · Nejnižší cena balení ve výběru" if index == 0 else
                     "Nejnižší cena balení ve výběru")
        parts.append('<article class="xfit-product-card" id="xfit-offer-'+str(index+1)+'" style="display:flex;flex-direction:column;min-width:0;box-sizing:border-box;scroll-margin-top:100px;border:1px solid #b9d1c8;'
            'border-radius:12px;padding:12px;margin:0;background:#ffffff;color:#172d26;overflow-wrap:anywhere;">'
            '<h3 style="font-size:1.05rem;line-height:1.35;margin:0 0 8px;color:#172d26;">'+title+'</h3>'+img+
            '<p><strong>'+label+'</strong></p>'
            '<p>Typ podle názvu: '+kind+'</p>'
            '<p><strong style="font-size:1.3em;color:#115e59;">Cena: '+price+' Kč</strong> · Balení: '+str(item["mass_g"])+' g</p>'
            '<p><strong>Cena za 100 g prášku: '+unit+' Kč</strong></p>'
            '<p data-xfit-availability="'+item["availability_state"]+'">'+
            delivery_note(item)+'</p>'
            +model_portion_line(item, "whey")+
            '<p><small id="'+disclosure_id+'">Partnerský odkaz · Xfit.cz může získat provizi. '
            'Cena bez dopravy a poplatků. NaMaximum.cz · nová karta</small></p>'
            '<p style="margin:auto 0 0;padding-top:8px;"><a'+card_click_attributes(item["id"], "whey")+' href="'+link+'" rel="sponsored nofollow noopener noreferrer" '
            'aria-label="Ověřit cenu a dostupnost produktu '+html.escape(item["title"],quote=True)+' na NaMaximum.cz (nová karta)" '
            'aria-describedby="'+disclosure_id+'" '
            'target="_blank" style="display:block;padding:12px 10px;min-height:44px;box-sizing:border-box;text-align:center;line-height:1.4;'
            'background-color:#116a70;color:#ffffff;text-decoration:none;font-weight:700;'
            'border-radius:8px;">Ověřit cenu a dostupnost</a></p>'
            '<p><a href="#xfit-vyber-podle-rozpoctu" '
            'style="display:inline-block;padding:12px 0;">'
            'Zpět k výběru podle rozpočtu</a></p></article>')
    parts += [
      '</div>',
      '<h2>Koncentrát, izolát nebo něco jiného?</h2>',
      '<p><strong>WPC (koncentrát)</strong> bývá cenově dostupnější, ale obvykle '
      'obsahuje více laktózy než izolát. <strong>WPI (izolát)</strong> má často '
      'vyšší podíl bílkovin a méně laktózy, ale za vyšší cenu. '
      'Ani označení izolát samo o sobě nezaručuje nulovou laktózu. '
      'Složení a alergeny vždy ověřte u konkrétního balení.</p>',
      '<h2>Na co se zaměřit před objednávkou</h2>',
      '<ol><li>Bílkoviny na 100 g a velikost výrobní dávky.</li>'
      '<li>Mléčné alergeny a případná deklarace bez laktózy.</li>'
      '<li>Cena za 100 g skutečných bílkovin, pokud výrobce uvádí jejich obsah.</li>'
      '<li>Gramáž varianty, chuť, další přísady a energetická hodnota.</li>'
      '<li>Zkušenosti s trávením a místo prášku v celkovém jídelníčku.</li></ol>',
      '<h2>Je potřeba pít protein po každém tréninku?</h2>',
      '<p>Proteinový prášek není podmínkou pro růst svalů. '
      'Pokud přijímáte dostatek bílkovin z běžné stravy, nemusíte žádný kupovat. '
      'Sportovní zdroje zdůrazňují především celkový denní příjem bílkovin '
      'a pravidelnost tréninku, nikoli značku nebo čas jedné dávky.</p>',
      '<p><strong>Nejste si jistí, zda zvolit kreatin, nebo protein?</strong> '
      '<a href="https://xfit.cz/xfit-os-kreatin-nebo-protein/">'
      'Otevřete praktický rozhodovací pomocník</a> – zahrnuje i možnost '
      'nekoupit žádný doplněk.</p>',
      '<p>Detailnější základy jsou v průvodci '
      '<a href="https://xfit.cz/xfit-os-protein-guide/">Jak vybrat protein</a>.</p>',
      '<h2>Metodika a zdroje</h2>',
      '<p>Podklady k bílkovinám: <a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC5477153/">'
      'ISSN Position Stand: Protein and exercise</a> a '
      '<a href="https://ods.od.nih.gov/factsheets/ExerciseAndAthleticPerformance-HealthProfessional/">'
      'NIH Office of Dietary Supplements</a>. Produkty a ceny pocházejí z '
      'XML feedu NaMaximum.cz. Vyřazujeme tyčinky, gainery, směsi s kolagenem, kreatinem nebo elektrolyty a produkty bez '
      'spolehlivě rozpoznané gramáže. Cena za 100 g prášku není totéž '
      'co cena za 100 g čistých bílkovin.</p>',
      '<p><small>Informace slouží zdravým dospělým. '
      'Při zdravotních omezeních, onemocnění ledvin či alergiích '
      'konzultujte individuální příjem bílkovin s odborníkem. '
      'Cenu a dostupnost vždy ověřte v obchodě.</small></p>'
    ]
    return {
      "slug":SLUG,
      "title":"Srovnání syrovátkových proteinů: cena, balení a typ",
      "excerpt":"Aktuální výběr syrovátkových proteinů z NaMaximum podle ceny a velikosti balení, s vysvětlením koncentrátu a izolátu.",
      "content":"\n".join(parts)
    }

def deploy(doc):
    base=normalized_base()
    rows=wp_request(base,"posts?slug="+SLUG+"&context=edit&status=any&per_page=10&_fields=id,slug,status,content,link")
    if not isinstance(rows,list):
        raise PublishError("Invalid WP lookup")
    matches=[p for p in rows if p.get("slug")==SLUG]
    if len(matches)>1:raise PublishError("Duplicate slug")
    if matches:
        p=matches[0]
        if MARKER not in existing_content(p):
            raise PublishError("Ownership marker not found")
        raw=(p.get("content") or {}).get("raw","")
        if p.get("status")=="publish" and raw.strip()==(MARKER+"\n"+doc["content"]).strip():
            verify_public(p.get("link", ""), doc["title"], MARKER+"\n"+doc["content"])
            return {"state":"unchanged_public_verified","url":p.get("link"),"post_id":p.get("id")}
    return publish(validate_document(doc),live=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--catalog",default="reports/private-greenmedical-catalog.json")
    ap.add_argument("--deploy",action="store_true")
    args=ap.parse_args()
    base=os.getenv("XFIT_AFFIL_DEFAULT_LINK","")
    sample=os.getenv("XFIT_AFFIL_SAMPLE_PRODUCT_LINK","")
    if not base or not sample:raise PublishError("Affiliate secrets missing")
    data=json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    verified_catalog_fetch_time(data, required=True)
    doc=build_document(data,base,sample)
    if not args.deploy:
        print(json.dumps({"state":"whey_guide_dry_run","chars":len(doc["content"]),"slug":SLUG,"public_site_modified":False}))
        return
    r=deploy(doc)
    print(json.dumps({"state":r["state"],"url":r.get("url"),"post_id":r.get("post_id"),
          "public_site_modified":r["state"]=="live_verified"},ensure_ascii=False))

if __name__=="__main__":
    try:main()
    except (ValueError,PublishError,OSError,KeyError,json.JSONDecodeError) as ex:
        print("XFIT_WHEY_ERROR: "+type(ex).__name__+(": "+str(ex) if isinstance(ex,PublishError) else ""),file=sys.stderr)
        sys.exit(2)
