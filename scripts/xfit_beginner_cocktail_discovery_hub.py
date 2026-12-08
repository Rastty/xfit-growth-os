"""Promote verified cocktail recipes and updated decision capabilities on the existing hub."""
import json
from collections import Counter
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
import re
from scripts.xfit_beginner_baking_budget_hub import NEW_NAV as ORIGINAL_NAV, ROUTES as OLD_ROUTES, public_complete as previous_public_complete
from scripts.xfit_beginner_food_hub import card, FoodLinks
from scripts.xfit_legacy_cocktail_budget import read as cocktail_source, URL as COCKTAIL_URL, TITLE as COCKTAIL_TITLE, MARKER as COCKTAIL_GUIDE_MARKER
from scripts.xfit_nut_butter_refresh import read_source as butter_source, URL as BUTTER_URL, TITLE as BUTTER_TITLE
from scripts.xfit_cooking_oil_refresh import read_source as oil_source, URL as OIL_URL, TITLE as OIL_TITLE
from scripts.xfit_apparel_refresh import read_source as apparel_source, URL as APPAREL_URL, TITLE as APPAREL_TITLE

BACKUP = Path("reports/backups/xfit-beginner-cocktail-discovery-20261208.json")
COCKTAIL_MARKER = 'data-xfit-route="cocktail-recipes-20261208"'
COCKTAIL_CARD = card(COCKTAIL_URL,"Proteinové koktejly","6 receptů · příprava a rozpočet více porcí",COCKTAIL_MARKER)
ANCHOR = '<a href="https://xfit.cz/xfit-os-snidane-instantni-kase-porovnani/"'
LABELS = (
    ("Arašídové, mandlové a kešu · cena za 100 g","Arašídové, mandlové a kešu · nákup alespoň 300 g"),
    ("Druh oleje, objem a cena za 5 ml","Druh oleje · nákup alespoň 150 ml"),
    ("Střih, velikost a cena konkrétní varianty","Výběr podle velikosti napříč typy a cena varianty"),
)
if ORIGINAL_NAV.count(ANCHOR)!=1:
    raise PublishError("Reviewed recipe insertion point drifted")
NEW_NAV = ORIGINAL_NAV.replace(ANCHOR,COCKTAIL_CARD+ANCHOR,1)
for old,new in LABELS:
    if NEW_NAV.count(old)!=1:
        raise PublishError("Reviewed hub description drifted")
    NEW_NAV=NEW_NAV.replace(old,new,1)
ROUTES=OLD_ROUTES[:1]+(COCKTAIL_URL,)+OLD_ROUTES[1:]
COCKTAIL_RE=re.compile(r'<a\b[^>]*'+re.escape(COCKTAIL_MARKER)+r'[^>]*>.*?</a>',re.S)

def public_complete(raw):
    parser=FoodLinks()
    parser.feed(raw)
    matches=list(COCKTAIL_RE.finditer(raw))
    return (len(matches)==1 and raw.count(COCKTAIL_MARKER)==1
            and all(raw.count(new)==1 for _,new in LABELS)
            and tuple(parser.hrefs)==ROUTES
            and previous_public_complete(COCKTAIL_RE.sub("",raw,count=1)))

def revised(raw):
    if not isinstance(raw,str) or raw.count(V2_NAV)!=1:
        raise PublishError("Prior released navigation missing or drifted")
    if COCKTAIL_MARKER in raw:
        if raw.count(NEW_NAV)!=1 or not public_complete(raw):
            raise PublishError("Existing cocktail navigation drifted")
        return raw
    if not previous_public_complete(raw) or raw.count(ORIGINAL_NAV)!=1 or COCKTAIL_URL in editorial_links(raw):
        raise PublishError("Exact prior eighteen-choice navigation missing")
    new=raw.replace(ORIGINAL_NAV,NEW_NAV,1)
    if (new.replace(NEW_NAV,ORIGINAL_NAV,1)!=raw or not public_complete(new)
            or len(new)>30000 or Counter(editorial_links(new))!=Counter(editorial_links(raw))+Counter([COCKTAIL_URL])):
        raise PublishError("Unexpected source or destination mutation")
    return new

def destination_check():
    for reader,url,title,marker in (
        (butter_source,BUTTER_URL,BUTTER_TITLE,"data-xfit-butter-checkout-min"),
        (oil_source,OIL_URL,OIL_TITLE,"data-xfit-oil-checkout-min"),
        (apparel_source,APPAREL_URL,APPAREL_TITLE,'id="xfit-apparel-size-index"')):
        raw,_=reader()
        if marker not in raw:
            raise PublishError("Reviewed decision capability missing")
        verify_public(url,title,raw)
    row=cocktail_source()
    if row["id"]!=406 or row["content"]["raw"].count(COCKTAIL_GUIDE_MARKER)!=1:
        raise PublishError("Reviewed cocktail guide not live")
    verify_public(COCKTAIL_URL,COCKTAIL_TITLE,row["content"]["rendered"])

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
    print(json.dumps({"state": "COCKTAIL_DISCOVERY_HUB_BACKUP_READY", "post_id": POST_ID,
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
            print(json.dumps({"state":"COCKTAIL_DISCOVERY_HUB_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
        current = identity(source_get())
        if not preserve_unchanged(before, current) or current["content"]["raw"] != after:
            raise PublishError("Exact changed source not verified; no retry")
    verify_public(URL, before["title"]["raw"], after)
    from scripts.xfit_affiliate_public_audit import read_public_page
    if not public_complete(read_public_page(SLUG)):
        raise PublishError("Original six and thirteen practical public links not verified")
    if card_rank(homepage_get()) != 1 or archive_rank(category_public_get()) != 1:
        raise PublishError("First-card discovery not verified after release")
    print(json.dumps({"state": "PUBLIC_COCKTAIL_DISCOVERY_HUB_VERIFIED", "post_id": POST_ID,
        "url": URL, "public_choices": 19, "post_attempts": int(raw != after),
        "posts_changed": int(raw != after), "new_posts": 0,
        "public_site_modified": raw != after, "home_rank": 1, "category_rank": 1}))

if __name__ == "__main__":
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in ("snapshot", "apply"):
            raise PublishError("Unsupported step")
        (snapshot if sys.argv[1] == "snapshot" else apply)()
    except (PublishError, ValueError, OSError, KeyError, TypeError) as exc:
        print("XFIT_COCKTAIL_DISCOVERY_HUB_BLOCKED: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2)
