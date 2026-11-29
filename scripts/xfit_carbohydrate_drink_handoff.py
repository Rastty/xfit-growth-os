"""Link the verified sports drink calculation from the carbohydrate advisor."""
import hashlib
import json
import sys
from pathlib import Path
from scripts.wp_publish import normalized_base, wp_request, PublishError, verify_public, editorial_links, classify_wp_write_failure
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_editorial_gate import check_document
from scripts.xfit_carbohydrate_refresh import POST_ID, URL, TITLE, read_source, segments
from scripts.xfit_sports_drink_carbohydrate_handoff import read as read_target, HANDOFF as TARGET_MARKER, URL as TARGET, TITLE as TARGET_TITLE

BACKUP=Path("reports/backups/xfit-carbohydrate-drink-handoff-original.json")
ANCHOR='<p>Započítejte poštovné. Pokud objednáte jediné balení za 180 Kč s dopravou za 80 Kč, zaplatíte celkem 260 Kč. U kilogramu s 90% obsahem sacharidů je to přibližně 28,89 Kč za 100 g sacharidů. Výsledek se může výrazně lišit od samotné ceny prášku.</p>'
HANDOFF='data-xfit-handoff="xfit-carbohydrate-drink-26387-20261129"'
PARAGRAPH=('<p '+HANDOFF+'><strong>Porovnáváte hotové nápoje nebo koncentráty?</strong> '
           'Použijte <a href="'+TARGET+'">výpočet ceny za litr hotového sportovního nápoje a za stejné množství sacharidů</a>. '
           'Bez jednoznačné výtěžnosti podle etikety nelze převádět cenu prášku přímo na cenu nápoje.</p>')

def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def splice(raw):
    if raw.count(ANCHOR)!=1 or HANDOFF in raw or TARGET in editorial_links(raw):
        raise PublishError("Reviewed recipe anchor differs or already updated")
    if raw.index(ANCHOR)<segments(raw)[-1][1]:
        raise PublishError("Editorial anchor inside generated region")
    new=raw.replace(ANCHOR,ANCHOR+"\n"+PARAGRAPH,1)
    if new.replace("\n"+PARAGRAPH,"",1)!=raw or editorial_links(new).count(TARGET)!=1:
        raise PublishError("Unexpected change outside single handoff")
    check_document({"content":new},commercial=True)
    return new

def read():
    raw,modified=read_source()
    fields="id,slug,status,link,title,content,excerpt,categories,tags,sticky,featured_media,modified_gmt"
    row=wp_request(normalized_base(),"posts/"+str(POST_ID)+"?context=edit&_fields="+fields)
    if row["id"]!=POST_ID or row["content"]["raw"]!=raw or row["modified_gmt"]!=modified:
        raise PublishError("Source changed during read")
    stable_metadata(row)
    return row

def snapshot():
    target=read_target()
    if target['id']!=25553 or TARGET_MARKER not in target['content']['raw']:
        raise PublishError('Reviewed sports drink article not published')
    verify_public(TARGET,TARGET_TITLE,target['content']['rendered'])
    before=read()
    verify_public(URL,TITLE,before["content"]["rendered"])
    new=splice(before["content"]["raw"])
    if BACKUP.exists():raise PublishError("Never overwrite backup")
    BACKUP.parent.mkdir(parents=True,exist_ok=True)
    BACKUP.write_text(json.dumps({"schema":1,"before":before,"after_sha":sha(new),"wordpress_writes":0},ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"state":"CARBOHYDRATE_DRINK_HANDOFF_BACKUP_READY","post_id":POST_ID,"wordpress_writes":0}))

def apply():
    saved=json.loads(BACKUP.read_text(encoding="utf-8"))
    before=read()
    new=splice(before["content"]["raw"])
    if saved.get("schema")!=1 or saved.get("wordpress_writes")!=0 or saved.get("before")!=before or saved.get("after_sha")!=sha(new):
        raise PublishError("Source changed after backup")
    try:
        wp_request(normalized_base(),"posts/"+str(POST_ID),payload={"content":new})
    except (PublishError,OSError,ValueError,TypeError) as exc:
        print(json.dumps({"state":"CARBOHYDRATE_DRINK_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
    after=read()
    if after["content"]["raw"]!=new or stable_metadata(after)!=stable_metadata(before):
        raise PublishError("Exact source and metadata not verified; no retry")
    verify_public(URL,TITLE,after["content"]["rendered"])
    print(json.dumps({"state":"PUBLIC_CARBOHYDRATE_DRINK_HANDOFF_VERIFIED","post_id":POST_ID,"url":URL,"target":TARGET,"posts_changed":1,"post_attempts":1,"public_site_modified":True,"new_posts":0}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):raise PublishError("Unknown scope")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("XFIT_CARBOHYDRATE_DRINK_HANDOFF_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
