"""Group six practical food and equipment paths on the existing beginner hub."""
import json
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import sys
from scripts.xfit_beginner_four_lane_hub import (
    V2_NAV, public_choice_check, POST_ID, SLUG, URL, source_get, identity,
    preserve_unchanged, sha, card_rank, homepage_get, archive_rank,
    category_public_get,
)
from scripts.wp_publish import (
    PublishError, normalized_base, wp_request, verify_public, editorial_links, classify_wp_write_failure,
)
from scripts.xfit_beginner_extra_lanes_hub import EXTRA_MARKER, DRINK_URL, BUTTER_URL
from scripts.xfit_beginner_apparel_hub import NEW_NAV as ORIGINAL_NAV, APPAREL_MARKER, public_complete as previous_public_complete
from scripts.xfit_apparel_refresh import URL as APPAREL_URL
from scripts.xfit_porridge_refresh import read_source as porridge_source, URL as PORRIDGE_URL, TITLE as PORRIDGE_TITLE
from scripts.xfit_nuts_seeds_refresh import read_source as nuts_source, URL as NUTS_URL, TITLE as NUTS_TITLE
from scripts import xfit_legacy_protein_snacks as snacks

BACKUP = Path("reports/backups/xfit-beginner-food-hub-20261129.json")
FOOD_MARKER = 'data-xfit-food-version="20261129"'
NEW_ROUTES = (snacks.URL, PORRIDGE_URL, NUTS_URL)
ROUTES = (snacks.URL, PORRIDGE_URL, BUTTER_URL, NUTS_URL, DRINK_URL, APPAREL_URL)

def card(url,title,description,marker=""):
    return ('<a href="'+url+'" '+marker+' style="display:block;box-sizing:border-box;min-width:0;min-height:84px;padding:12px;border:1px solid #bdcfc9;border-radius:8px;background:#fff;color:#115e59;overflow-wrap:anywhere;text-decoration:none;line-height:1.45;">'
            '<strong style="display:block">'+title+' <span aria-hidden="true">→</span></strong><span style="display:block;color:#33453e;font-size:.9em">'+description+'</span></a>')

GRID = '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:8px;margin:8px 0 12px;">'
NEW_NAV = (
    '<section '+EXTRA_MARKER+' '+FOOD_MARKER+' aria-label="Fitness potraviny a praktické pomůcky" style="border:1px solid #dbe5e2;border-radius:12px;padding:12px;margin:12px 0;background:#f6faf8;color:#172d26;">'
    '<h2 style="margin:0 0 8px">Fitness jídlo, snídaně a svačiny</h2>'
    '<p style="margin:0 0 8px">Nejdřív si vyberte jídlo podle toho, co máte doma. Pokud potřebujete další surovinu, porovnejte balení, cenu a etiketu. Nákup není podmínkou.</p>'
    + GRID
    + card(snacks.URL,"Chci recept","4 svačiny a nápoje · s práškem i bez něj")
    + card(PORRIDGE_URL,"Snídaňové kaše","Druh obiloviny, cena balení a 50 g")
    + card(BUTTER_URL,"Ořechová másla","Arašídové, mandlové a kešu · cena za 100 g")
    + card(NUTS_URL,"Ořechy a semínka","Druhy, gramáž a cena přídavku 10 g")
    + '</div><h3 style="margin:0 0 8px">Praktické pomůcky a oblečení</h3>'
    + GRID
    + card(DRINK_URL,"Šejkry a sportovní lahve","Míchání a přenášení nápojů")
    + card(APPAREL_URL,"Fitness oblečení","Střih, velikost a cena konkrétní varianty",APPAREL_MARKER)
    + '</div><p style="margin:6px 0 0"><small>Nabídky jednoho prodejce s označenými partnerskými odkazy. Ověřte cenu s dopravou, etiketu, alergeny a dostupnost. Uvedené modelové gramáže slouží k porovnání cen, nikoli jako doporučený příjem.</small></p></section>\n'
)

class FoodLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active=False
        self.hrefs=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="section" and a.get("id")=="xfit-dalsi-nabidky-20261127":
            self.active=True
        if self.active and tag=="a":
            self.hrefs.append(a.get("href"))
    def handle_endtag(self,tag):
        if tag=="section":
            self.active=False

def public_complete(raw):
    parser=FoodLinks()
    parser.feed(raw)
    return (previous_public_complete(raw) and raw.count(FOOD_MARKER)==1
            and tuple(parser.hrefs)==ROUTES)

def revised(raw):
    if not isinstance(raw,str) or raw.count(V2_NAV)!=1 or not previous_public_complete(raw):
        raise PublishError("Prior released navigation missing or drifted")
    if FOOD_MARKER in raw:
        if raw.count(NEW_NAV)!=1 or not public_complete(raw):
            raise PublishError("Existing food navigation drifted")
        return raw
    if raw.count(ORIGINAL_NAV)!=1:
        raise PublishError("Exact prior practical navigation missing")
    old_links=Counter(editorial_links(raw))
    new=raw.replace(ORIGINAL_NAV,NEW_NAV,1)
    if (new.replace(NEW_NAV,ORIGINAL_NAV,1)!=raw or not public_complete(new)
            or len(new)>30000 or Counter(editorial_links(new))!=old_links+Counter(NEW_ROUTES)):
        raise PublishError("Unexpected source mutation outside reviewed navigation")
    return new

def destination_check():
    for reader,url,title in ((porridge_source,PORRIDGE_URL,PORRIDGE_TITLE),
                             (nuts_source,NUTS_URL,NUTS_TITLE)):
        raw,_=reader()
        verify_public(url,title,raw)
    row=snacks.read()
    if row["id"]!=7195 or snacks.MARKER not in row["content"]["raw"]:
        raise PublishError("Reviewed recipe article not live")
    verify_public(snacks.URL,snacks.TITLE,row["content"]["rendered"])

def snapshot():
    destination_check()
    before = identity(source_get())
    raw = before["content"]["raw"]
    after = revised(raw)
    if card_rank(homepage_get()) != 1 or archive_rank(category_public_get()) != 1:
        raise PublishError("Existing first-card discovery lost")
    if BACKUP.exists():
        raise PublishError("Refusing to overwrite original")
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    BACKUP.write_text(json.dumps({"schema": 1, "post_id": POST_ID, "before": before,
        "before_sha": sha(raw), "after_sha": sha(after), "wordpress_writes": 0},
        ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"state": "FOOD_HUB_BACKUP_READY", "post_id": POST_ID,
                      "wordpress_writes": 0, "change_required": raw != after}))

def apply():
    backup = json.loads(BACKUP.read_text(encoding="utf-8"))
    before = identity(backup["before"])
    raw = before["content"]["raw"]
    after = revised(raw)
    if (backup.get("schema") != 1 or backup.get("post_id") != POST_ID
            or backup.get("wordpress_writes") != 0
            or backup.get("before_sha") != sha(raw) or backup.get("after_sha") != sha(after)
            or identity(source_get()) != before):
        raise PublishError("Original source drifted after backup")
    if card_rank(homepage_get()) != 1 or archive_rank(category_public_get()) != 1:
        raise PublishError("Existing first-card discovery lost")
    if raw != after:
        try:
            wp_request(normalized_base(), "posts/" + str(POST_ID), payload={"content": after})
        except (PublishError, OSError, ValueError, TypeError) as exc:
            print(json.dumps({"state":"FOOD_HUB_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
        current = identity(source_get())
        if not preserve_unchanged(before, current) or current["content"]["raw"] != after:
            raise PublishError("Exact changed source not verified; no retry")
    verify_public(URL, before["title"]["raw"], after)
    from scripts.xfit_affiliate_public_audit import read_public_page
    if not public_complete(read_public_page(SLUG)):
        raise PublishError("Original six and six practical public links not verified")
    if card_rank(homepage_get()) != 1 or archive_rank(category_public_get()) != 1:
        raise PublishError("First-card discovery not verified after release")
    print(json.dumps({"state": "PUBLIC_FOOD_HUB_VERIFIED", "post_id": POST_ID,
        "url": URL, "public_choices": 12, "post_attempts": int(raw != after),
        "posts_changed": int(raw != after), "new_posts": 0,
        "public_site_modified": raw != after, "home_rank": 1, "category_rank": 1}))

if __name__ == "__main__":
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in ("snapshot", "apply"):
            raise PublishError("Unsupported step")
        (snapshot if sys.argv[1] == "snapshot" else apply)()
    except (PublishError, ValueError, OSError, KeyError, TypeError) as exc:
        print("XFIT_FOOD_HUB_BLOCKED: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2)
