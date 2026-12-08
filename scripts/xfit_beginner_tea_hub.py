"""Add verified tea route to current eighteen-choice budget hub."""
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
from scripts.xfit_beginner_spice_hub import NEW_NAV as ORIGINAL_NAV, ROUTES as OLD_ROUTES, SPICE_MARKER, public_complete as previous_public_complete
from scripts.xfit_beginner_budget_hub import MARKER as BUDGET_MARKER, LABELS
from scripts.xfit_beginner_food_hub import FoodLinks, card
from scripts.xfit_beginner_apparel_hub import public_complete as base_complete
from scripts.xfit_tea_refresh import read_source as tea_source, URL as TEA_URL, TITLE as TEA_TITLE

BACKUP = Path("reports/backups/xfit-beginner-tea-hub-20261208.json")
TEA_MARKER = 'data-xfit-route="ordinary-tea-20261208"'
TEA_CARD = card(TEA_URL,"Sypané čaje","Zelený, Pu-erh a ovocný čaj · cena balení a modelového šálku",TEA_MARKER)
ANCHOR = '</div><h3 style="margin:0 0 8px">Vaření, pečení a sportovní sacharidy</h3>'
if ORIGINAL_NAV.count(ANCHOR)!=1 or not ORIGINAL_NAV.startswith("<section "):
    raise PublishError("Reviewed budget navigation anchor drifted")
# Limit ad-intents annotations to the decision block; do not modify any other ad settings.
NEW_NAV = ORIGINAL_NAV.replace(ANCHOR,TEA_CARD+ANCHOR,1)
ROUTES = OLD_ROUTES[:4]+(TEA_URL,)+OLD_ROUTES[4:]

def public_complete(raw):
    parser=FoodLinks()
    parser.feed(raw)
    return (base_complete(raw) and raw.count(SPICE_MARKER)==1 and raw.count(TEA_MARKER)==1
            and raw.count(BUDGET_MARKER)==1 and all(raw.count(new)==1 for _,new in LABELS)
            and tuple(parser.hrefs)==ROUTES)

def revised(raw):
    if not isinstance(raw,str) or raw.count(V2_NAV)!=1:
        raise PublishError("Prior released navigation missing or drifted")
    if TEA_MARKER in raw:
        if raw.count(NEW_NAV)!=1 or not public_complete(raw):
            raise PublishError("Existing tea navigation drifted")
        return raw
    if not previous_public_complete(raw) or raw.count(ORIGINAL_NAV)!=1 or TEA_URL in editorial_links(raw):
        raise PublishError("Exact prior budget navigation missing")
    old_links=Counter(editorial_links(raw))
    new=raw.replace(ORIGINAL_NAV,NEW_NAV,1)
    if (new.replace(NEW_NAV,ORIGINAL_NAV,1)!=raw or not public_complete(new)
            or len(new)>30000 or Counter(editorial_links(new))!=old_links+Counter([TEA_URL])):
        raise PublishError("Unexpected source mutation outside reviewed navigation")
    return new

def destination_check():
    raw,_=tea_source()
    verify_public(TEA_URL,TEA_TITLE,raw)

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
    print(json.dumps({"state": "TEA_HUB_BACKUP_READY", "post_id": POST_ID,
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
            print(json.dumps({"state":"TEA_HUB_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
        current = identity(source_get())
        if not preserve_unchanged(before, current) or current["content"]["raw"] != after:
            raise PublishError("Exact changed source not verified; no retry")
    verify_public(URL, before["title"]["raw"], after)
    from scripts.xfit_affiliate_public_audit import read_public_page
    if not public_complete(read_public_page(SLUG)):
        raise PublishError("Original six and twelve practical public links not verified")
    if card_rank(homepage_get()) != 1 or archive_rank(category_public_get()) != 1:
        raise PublishError("First-card discovery not verified after release")
    print(json.dumps({"state": "PUBLIC_TEA_HUB_VERIFIED", "post_id": POST_ID,
        "url": URL, "public_choices": 18, "post_attempts": int(raw != after),
        "posts_changed": int(raw != after), "new_posts": 0,
        "public_site_modified": raw != after, "home_rank": 1, "category_rank": 1}))

if __name__ == "__main__":
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in ("snapshot", "apply"):
            raise PublishError("Unsupported step")
        (snapshot if sys.argv[1] == "snapshot" else apply)()
    except (PublishError, ValueError, OSError, KeyError, TypeError) as exc:
        print("XFIT_TEA_HUB_BLOCKED: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2)
