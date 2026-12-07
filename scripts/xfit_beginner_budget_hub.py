"""Exact budget-oriented navigation on the existing beginner hub, no new URLs."""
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
from scripts.xfit_beginner_flour_hub import NEW_NAV as ORIGINAL_NAV, ROUTES, public_complete as previous_public_complete
from scripts.xfit_beginner_food_hub import GRID
from scripts.xfit_porridge_refresh import read_source as porridge_source, URL as PORRIDGE_URL, TITLE as PORRIDGE_TITLE
from scripts.xfit_nuts_seeds_refresh import read_source as nuts_source, URL as NUTS_URL, TITLE as NUTS_TITLE
from scripts.xfit_carbohydrate_refresh import read_source as carbohydrate_source, URL as CARB_URL, TITLE as CARB_TITLE

BACKUP = Path("reports/backups/xfit-beginner-budget-hub-20261207.json")
MARKER = 'data-xfit-budget-hub="20261207"'
GUIDE = ('<div '+MARKER+' style="padding:12px;border:1px solid #bdcfc9;border-radius:8px;background:#fff;margin:12px 0;">'
    '<p style="margin:0 0 6px"><strong>Jak udržet nákup pod kontrolou</strong></p>'
    '<ol style="margin:0;padding-left:22px"><li>Sepište, co chybí v zásobách, a kolik skutečně využijete.</li>'
    '<li>Porovnejte cenu spotřebovaného množství i útratu za celá balení. Levnější cena za 100 g nemusí znamenat levnější objednávku.</li>'
    '<li>Ověřte etiketu, cenu dopravy a využití zbytku. Pokud už máte vhodnou surovinu, objednávku vynechte.</li></ol></div>')
LABELS = (
    ("Druh obiloviny, cena balení a 50 g", "Cena 50 g a nákup alespoň 1,5 kg"),
    ("Druhy, gramáž a cena přídavku 10 g", "Cena 10 g a nákup alespoň 300 g"),
    ("Maltodextrin, dextróza, fruktóza a cena 30 g výrobku", "Maltodextrin, dextróza, fruktóza · nákup alespoň 1 kg"),
)
def replace_once(raw, old, new):
    if raw.count(old) != 1:
        raise PublishError("Reviewed budget hub fragment drifted")
    return raw.replace(old,new,1)

NEW_NAV = ORIGINAL_NAV
for old,new in LABELS:
    NEW_NAV = replace_once(NEW_NAV,old,new)
intro = '<p style="margin:0 0 8px">Nejdřív si vyberte jídlo podle toho, co máte doma. Pokud potřebujete další surovinu, porovnejte balení, cenu a etiketu. Nákup není podmínkou.</p>'
NEW_NAV = replace_once(NEW_NAV,intro,intro+GUIDE+'<h3 style="margin:0 0 8px">Snídaně a svačiny</h3>')
# Retain the ten existing links in the exact order. Add a visual group boundary before oil.
oil_start = '<a href="https://xfit.cz/xfit-os-oleje-ve-spreji-porovnani/"'
NEW_NAV = replace_once(NEW_NAV,oil_start,'</div><h3 style="margin:0 0 8px">Vaření, pečení a sportovní sacharidy</h3>'+GRID+oil_start)

def public_complete(raw):
    return (previous_public_complete(raw) and raw.count(MARKER)==1
            and all(raw.count(new)==1 for _,new in LABELS)
            and "Jak udržet nákup pod kontrolou" in raw
            and "Vaření, pečení a sportovní sacharidy" in raw)

def revised(raw):
    if not isinstance(raw,str) or raw.count(V2_NAV)!=1 or not previous_public_complete(raw):
        raise PublishError("Prior released navigation missing or drifted")
    if MARKER in raw:
        if raw.count(NEW_NAV)!=1 or not public_complete(raw):
            raise PublishError("Existing budget navigation drifted")
        return raw
    if raw.count(ORIGINAL_NAV)!=1:
        raise PublishError("Exact prior food navigation missing")
    new=raw.replace(ORIGINAL_NAV,NEW_NAV,1)
    if (new.replace(NEW_NAV,ORIGINAL_NAV,1)!=raw or not public_complete(new)
            or len(new)>30000 or editorial_links(new)!=editorial_links(raw)):
        raise PublishError("Unexpected source or destination mutation")
    return new

def destination_check():
    for reader,url,title,marker in (
        (porridge_source,PORRIDGE_URL,PORRIDGE_TITLE,"data-xfit-porridge-checkout-min"),
        (nuts_source,NUTS_URL,NUTS_TITLE,"data-xfit-recipe-min"),
        (carbohydrate_source,CARB_URL,CARB_TITLE,"data-xfit-carb-checkout-min")):
        raw,_=reader()
        if marker not in raw:
            raise PublishError("Budget capability not present on pinned destination")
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
    print(json.dumps({"state": "BUDGET_HUB_BACKUP_READY", "post_id": POST_ID,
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
            print(json.dumps({"state":"BUDGET_HUB_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
        current = identity(source_get())
        if not preserve_unchanged(before, current) or current["content"]["raw"] != after:
            raise PublishError("Exact changed source not verified; no retry")
    verify_public(URL, before["title"]["raw"], after)
    from scripts.xfit_affiliate_public_audit import read_public_page
    if not public_complete(read_public_page(SLUG)):
        raise PublishError("Budget navigation and original sixteen links not verified")
    if card_rank(homepage_get()) != 1 or archive_rank(category_public_get()) != 1:
        raise PublishError("First-card discovery not verified after release")
    print(json.dumps({"state": "PUBLIC_BUDGET_HUB_VERIFIED", "post_id": POST_ID,
        "url": URL, "public_choices": 16, "post_attempts": int(raw != after),
        "posts_changed": int(raw != after), "new_posts": 0,
        "public_site_modified": raw != after, "home_rank": 1, "category_rank": 1}))

if __name__ == "__main__":
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in ("snapshot", "apply"):
            raise PublishError("Unsupported step")
        (snapshot if sys.argv[1] == "snapshot" else apply)()
    except (PublishError, ValueError, OSError, KeyError, TypeError) as exc:
        print("XFIT_BUDGET_HUB_BLOCKED: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2)
