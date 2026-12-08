"""Isolated source-bound recovery of WP 2757, not a coupon cleanup wave.

Original attempt 48034860602 reserved the ID; GET-only attempt 48035489159
subsequently confirmed EXACT_OLD and metadata_exact. The ledger explicitly
requires isolated source-reviewed recovery for reserved IDs. Retain the
reservation and require identical original bytes, metadata and modification
time; never repeat the POST on a failed or ambiguous response.
"""
import json
import sys
from pathlib import Path
from scripts.xfit_legacy_mens_joggers import read, sha, revised, URL, TITLE, TARGET, TARGET_TITLE, read_source
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_coupon_attempt_ledger import load as ledger_load
from scripts.xfit_public_coupon_watch import probe
from scripts.wp_publish import normalized_base, wp_request, verify_public, PublishError, classify_wp_write_failure

POST_ID=2757
ORIGINAL=Path("reports/original/xfit-legacy-joggers-original.json")
BACKUP=Path("reports/backups/xfit-joggers-isolated-recovery.json")

def original_plan(saved):
    before=saved["before"]
    raw=before["content"]["raw"]
    expected,words,coupons=revised(raw,before["content"]["rendered"])
    if (saved.get("schema")!=1 or saved.get("wordpress_writes")!=0
            or before.get("id")!=POST_ID or before.get("link")!=URL
            or saved.get("before_sha")!=sha(raw) or saved.get("after_sha")!=sha(expected)
            or coupons!=3 or saved.get("coupon_count")!=3 or words<1800):
        raise PublishError("Original immutable artifact mismatch")
    stable_metadata(before)
    return before,expected,words

def require_unchanged(original,current):
    if (current.get("id")!=POST_ID or current["content"]["raw"]!=original["content"]["raw"]
            or stable_metadata(current)!=stable_metadata(original)
            or current.get("modified_gmt")!=original.get("modified_gmt")):
        raise PublishError("Original source or metadata changed; isolated recovery prohibited")

def snapshot():
    original,expected,words=original_plan(json.loads(ORIGINAL.read_text(encoding="utf-8")))
    ledger=ledger_load()
    if POST_ID not in ledger.ids:
        raise PublishError("Original reservation missing")
    current=read()
    require_unchanged(original,current)
    verify_public(URL,TITLE,current["content"]["rendered"])
    target,_=read_source()
    verify_public(TARGET,TARGET_TITLE,target)
    if BACKUP.exists():
        raise PublishError("Never overwrite recovery backup")
    BACKUP.parent.mkdir(parents=True,exist_ok=True)
    BACKUP.write_text(json.dumps({"schema":1,"before":current,"before_sha":sha(current["content"]["raw"]),
        "after_sha":sha(expected),"original_run":48034860602,"ledger_reserved":True,"wordpress_writes":0},ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"state":"JOGGERS_ISOLATED_BACKUP_READY","post_id":POST_ID,"words":words,"wordpress_writes":0}))

def apply():
    original,expected,words=original_plan(json.loads(ORIGINAL.read_text(encoding="utf-8")))
    saved=json.loads(BACKUP.read_text(encoding="utf-8"))
    before=read()
    require_unchanged(original,before)
    if (saved.get("schema")!=1 or saved.get("original_run")!=48034860602 or saved.get("wordpress_writes")!=0
            or saved.get("ledger_reserved") is not True or saved.get("before")!=before
            or saved.get("before_sha")!=sha(before["content"]["raw"]) or saved.get("after_sha")!=sha(expected)
            or POST_ID not in ledger_load().ids):
        raise PublishError("Recovery snapshot or original ledger reservation mismatch")
    try:
        wp_request(normalized_base(),"posts/"+str(POST_ID),payload={"content":expected})
    except (PublishError,OSError,ValueError,TypeError) as exc:
        print(json.dumps({"state":"JOGGERS_ISOLATED_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
    after=read()
    metadata_same=stable_metadata(after)==stable_metadata(before)
    raw=after["content"]["raw"]
    if raw!=expected or not metadata_same:
        print(json.dumps({"state":"JOGGERS_ISOLATED_MISMATCH","post_id":POST_ID,"body_state":"EXACT_OLD" if raw==before["content"]["raw"] else ("EXACT_NEW" if raw==expected else "OTHER"),"metadata_exact":metadata_same,"post_attempts":1}))
        raise PublishError("Exact recovery not verified; no further POST")
    verify_public(URL,TITLE,after["content"]["rendered"])
    result=probe(POST_ID,before["slug"])
    if result.get("state")!="PUBLIC_NO_COUPON_OBSERVED" or result.get("visible_mentions")!=0:
        raise PublishError("Public absence of old coupon not verified")
    print(json.dumps({"state":"PUBLIC_JOGGERS_ISOLATED_RECOVERY_VERIFIED","post_id":POST_ID,"url":URL,"words":words,"shortcodes_removed":3,"post_attempts":1,"posts_changed":1,"new_posts":0,"public_site_modified":True}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):
            raise PublishError("Unsupported recovery action")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("JOGGERS_ISOLATED_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
