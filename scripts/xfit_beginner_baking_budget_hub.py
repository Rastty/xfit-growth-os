"""Update four exact decision descriptions only after checking live whole-pack capability."""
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
from scripts.xfit_beginner_tea_hub import NEW_NAV as ORIGINAL_NAV, ROUTES, public_complete as previous_public_complete
from scripts.xfit_tea_refresh import read_source as tea_source, URL as TEA_URL, TITLE as TEA_TITLE
from scripts.xfit_spice_refresh import read_source as spice_source, URL as SPICE_URL, TITLE as SPICE_TITLE
from scripts.xfit_flour_refresh import read_source as flour_source, URL as FLOUR_URL, TITLE as FLOUR_TITLE
from scripts.xfit_sweetener_refresh import read_source as sweetener_source, URL as SWEET_URL, TITLE as SWEET_TITLE

BACKUP = Path("reports/backups/xfit-beginner-baking-budget-20261208.json")
LABELS = (
    ("Zelený, Pu-erh a ovocný čaj · cena balení a modelového šálku", "Zelený, Pu-erh a ovocný čaj · nákup alespoň 100 g"),
    ("Pepř, česnek a paprika · cena balení a receptu", "Pepř, česnek a paprika · nákup alespoň 50 g"),
    ("Kokosová, ovesná a další mouky, cena balení a celé várky", "Kokosová, ovesná, cizrnová a další · nákup alespoň 500 g"),
    ("Erythritol, xylitol, cena balení a model receptu", "Erythritol, xylitol · nákup alespoň 500 g výrobku"),
)

NEW_NAV = ORIGINAL_NAV
for old, new in LABELS:
    if NEW_NAV.count(old)!=1:
        raise PublishError("Reviewed hub label drifted")
    NEW_NAV=NEW_NAV.replace(old,new,1)

def public_complete(raw):
    return previous_public_complete(raw) and all(raw.count(new)==1 for _,new in LABELS)

def revised(raw):
    if not isinstance(raw,str) or raw.count(V2_NAV)!=1:
        raise PublishError("Prior released navigation missing or drifted")
    if raw.count(NEW_NAV)==1 and public_complete(raw):
        return raw
    if not previous_public_complete(raw) or raw.count(ORIGINAL_NAV)!=1:
        raise PublishError("Exact prior eighteen-choice navigation missing")
    new=raw.replace(ORIGINAL_NAV,NEW_NAV,1)
    if (new.replace(NEW_NAV,ORIGINAL_NAV,1)!=raw or not public_complete(new)
            or len(new)>30000 or editorial_links(new)!=editorial_links(raw)):
        raise PublishError("Unexpected source or destination mutation")
    return new

def destination_check():
    for reader,url,title,marker in (
        (tea_source,TEA_URL,TEA_TITLE,"data-xfit-tea-checkout-min"),
        (spice_source,SPICE_URL,SPICE_TITLE,"data-xfit-spice-checkout-min"),
        (flour_source,FLOUR_URL,FLOUR_TITLE,"data-xfit-flour-checkout-min"),
        (sweetener_source,SWEET_URL,SWEET_TITLE,"data-xfit-sweetener-checkout-min")):
        raw,_=reader()
        if marker not in raw:
            raise PublishError("Whole-pack model missing on destination")
        verify_public(url,title,raw)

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
    print(json.dumps({"state": "BAKING_BUDGET_HUB_BACKUP_READY", "post_id": POST_ID,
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
            print(json.dumps({"state":"BAKING_BUDGET_HUB_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
        current = identity(source_get())
        if not preserve_unchanged(before, current) or current["content"]["raw"] != after:
            raise PublishError("Exact changed source not verified; no retry")
    verify_public(URL, before["title"]["raw"], after)
    from scripts.xfit_affiliate_public_audit import read_public_page
    if not public_complete(read_public_page(SLUG)):
        raise PublishError("Original six and twelve practical public links not verified")
    if card_rank(homepage_get()) != 1 or archive_rank(category_public_get()) != 1:
        raise PublishError("First-card discovery not verified after release")
    print(json.dumps({"state": "PUBLIC_BAKING_BUDGET_HUB_VERIFIED", "post_id": POST_ID,
        "url": URL, "public_choices": 18, "post_attempts": int(raw != after),
        "posts_changed": int(raw != after), "new_posts": 0,
        "public_site_modified": raw != after, "home_rank": 1, "category_rank": 1}))

if __name__ == "__main__":
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in ("snapshot", "apply"):
            raise PublishError("Unsupported step")
        (snapshot if sys.argv[1] == "snapshot" else apply)()
    except (PublishError, ValueError, OSError, KeyError, TypeError) as exc:
        print("XFIT_BAKING_BUDGET_HUB_BLOCKED: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2)
