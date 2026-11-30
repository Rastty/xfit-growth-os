"""Add one verified sports sweetener comparison path to the exact existing food hub."""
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
from scripts.xfit_beginner_carbohydrate_hub import NEW_NAV as ORIGINAL_NAV, ROUTES as OLD_ROUTES, FoodLinks, card, CARB_CARD, public_complete as previous_public_complete
from scripts.xfit_beginner_apparel_hub import public_complete as base_complete
from scripts.xfit_sweetener_refresh import read_source as sweetener_source, URL as SWEET_URL, TITLE as SWEET_TITLE

BACKUP = Path("reports/backups/xfit-beginner-sweetener-hub-20261130.json")
SWEET_MARKER = 'data-xfit-route="baking-sweetener-20261130"'
ANCHOR = CARB_CARD
SWEET_CARD = card(SWEET_URL,"Sladidla na pečení","Erythritol, xylitol, cena balení a model receptu",SWEET_MARKER)
if ORIGINAL_NAV.count(ANCHOR)!=1:
    raise PublishError("Reviewed food navigation anchor drifted")
NEW_NAV = ORIGINAL_NAV.replace(ANCHOR,ANCHOR+SWEET_CARD,1)
ROUTES = OLD_ROUTES[:6]+(SWEET_URL,)+OLD_ROUTES[6:]

def public_complete(raw):
    parser=FoodLinks()
    parser.feed(raw)
    return (base_complete(raw) and raw.count(SWEET_MARKER)==1
            and tuple(parser.hrefs)==ROUTES)

def revised(raw):
    if not isinstance(raw,str) or raw.count(V2_NAV)!=1:
        raise PublishError("Prior released navigation missing or drifted")
    if SWEET_MARKER in raw:
        if raw.count(NEW_NAV)!=1 or not public_complete(raw):
            raise PublishError("Existing sweetener navigation drifted")
        return raw
    if not previous_public_complete(raw) or raw.count(ORIGINAL_NAV)!=1 or SWEET_URL in editorial_links(raw):
        raise PublishError("Exact prior food navigation missing")
    old_links=Counter(editorial_links(raw))
    new=raw.replace(ORIGINAL_NAV,NEW_NAV,1)
    if (new.replace(NEW_NAV,ORIGINAL_NAV,1)!=raw or not public_complete(new)
            or len(new)>30000 or Counter(editorial_links(new))!=old_links+Counter([SWEET_URL])):
        raise PublishError("Unexpected source mutation outside reviewed navigation")
    return new

def destination_check():
    raw,_=sweetener_source()
    verify_public(SWEET_URL,SWEET_TITLE,raw)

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
    print(json.dumps({"state": "SWEET_HUB_BACKUP_READY", "post_id": POST_ID,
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
            print(json.dumps({"state":"SWEET_HUB_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
        current = identity(source_get())
        if not preserve_unchanged(before, current) or current["content"]["raw"] != after:
            raise PublishError("Exact changed source not verified; no retry")
    verify_public(URL, before["title"]["raw"], after)
    from scripts.xfit_affiliate_public_audit import read_public_page
    if not public_complete(read_public_page(SLUG)):
        raise PublishError("Original six and nine practical public links not verified")
    if card_rank(homepage_get()) != 1 or archive_rank(category_public_get()) != 1:
        raise PublishError("First-card discovery not verified after release")
    print(json.dumps({"state": "PUBLIC_SWEET_HUB_VERIFIED", "post_id": POST_ID,
        "url": URL, "public_choices": 15, "post_attempts": int(raw != after),
        "posts_changed": int(raw != after), "new_posts": 0,
        "public_site_modified": raw != after, "home_rank": 1, "category_rank": 1}))

if __name__ == "__main__":
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in ("snapshot", "apply"):
            raise PublishError("Unsupported step")
        (snapshot if sys.argv[1] == "snapshot" else apply)()
    except (PublishError, ValueError, OSError, KeyError, TypeError) as exc:
        print("XFIT_SWEET_HUB_BLOCKED: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2)
