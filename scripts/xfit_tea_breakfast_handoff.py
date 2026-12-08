"""Link the verified tea comparison from the existing breakfast porridge guide."""
import hashlib
import json
import sys
from pathlib import Path
from scripts.wp_publish import normalized_base, wp_request, PublishError, verify_public, editorial_links, classify_wp_write_failure
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_editorial_gate import check_document
from scripts.xfit_porridge_refresh import POST_ID, URL, TITLE, read_source, segments
from scripts.xfit_tea_refresh import read_source as read_target, URL as TARGET, TITLE as TARGET_TITLE

BACKUP=Path("reports/backups/xfit-tea-breakfast-handoff-original.json")
ANCHOR='<p>V ceně 50 g směsi není zahrnuto mléko, ovoce ani další suroviny. Modelově kaše za 8 Kč, jogurt za 15 Kč a ovoce za 7 Kč znamenají snídani za 30 Kč. U hotové směsi za 15 Kč porovnejte, co ještě budete přidávat; dražší základ nemusí automaticky znamenat dražší hotové jídlo. Zohledněte také poštovné. Pokud objednáváte jen jedno balení, přičtěte celou cenu dopravy, ne průměr z velké objednávky.</p>'
HANDOFF='data-xfit-handoff="xfit-tea-breakfast-26340-20261208"'
PARAGRAPH=('<section '+HANDOFF+' class="google-anno-skip" style="box-sizing:border-box;max-width:100%;margin:16px 0;padding:14px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;overflow-wrap:anywhere;">'
           '<h3 style="margin-top:0;">Kolik stojí snídaně i s nápojem?</h3>'
           '<p>Pokud si ke kaši připravujete čaj, přičtěte skutečně spotřebované množství. Modelově 2 g z balení 100 g za 180 Kč stojí 3,60 Kč; výše uvedená snídaně za 30 Kč by tak stála 33,60 Kč bez dalších přísad. Nejde o doporučenou gramáž, použijte vlastní recept a cenu. Voda nebo čaj ze zásob mohou stačit.</p>'
           '<p style="margin-bottom:0;"><a data-google-vignette="false" href="'+TARGET+'" style="display:block;box-sizing:border-box;min-height:44px;padding:12px;background:#115e59;color:#fff;border-radius:8px;font-weight:700;text-decoration:none;">Porovnat sypané čaje a cenu přípravy →</a></p></section>')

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
    target,_=read_target()
    verify_public(TARGET,TARGET_TITLE,target)
    before=read()
    verify_public(URL,TITLE,before["content"]["rendered"])
    new=splice(before["content"]["raw"])
    if BACKUP.exists():raise PublishError("Never overwrite backup")
    BACKUP.parent.mkdir(parents=True,exist_ok=True)
    BACKUP.write_text(json.dumps({"schema":1,"before":before,"after_sha":sha(new),"wordpress_writes":0},ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"state":"TEA_BREAKFAST_HANDOFF_BACKUP_READY","post_id":POST_ID,"wordpress_writes":0}))

def apply():
    saved=json.loads(BACKUP.read_text(encoding="utf-8"))
    before=read()
    new=splice(before["content"]["raw"])
    if saved.get("schema")!=1 or saved.get("wordpress_writes")!=0 or saved.get("before")!=before or saved.get("after_sha")!=sha(new):
        raise PublishError("Source changed after backup")
    try:
        wp_request(normalized_base(),"posts/"+str(POST_ID),payload={"content":new})
    except (PublishError,OSError,ValueError,TypeError) as exc:
        print(json.dumps({"state":"TEA_BREAKFAST_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
    after=read()
    actual=after["content"]["raw"]
    metadata_same=stable_metadata(after)==stable_metadata(before)
    if actual!=new or not metadata_same:
        print(json.dumps({"state":"TEA_BREAKFAST_POST_READBACK_MISMATCH","post_id":POST_ID,
                          "body_state":"unchanged" if actual==before["content"]["raw"] else ("exact" if actual==new else "changed"),
                          "metadata_preserved":metadata_same,"post_attempts":1}))
        raise PublishError("Exact source and metadata not verified; no retry")
    verify_public(URL,TITLE,after["content"]["rendered"])
    print(json.dumps({"state":"PUBLIC_TEA_BREAKFAST_HANDOFF_VERIFIED","post_id":POST_ID,"url":URL,"target":TARGET,"posts_changed":1,"post_attempts":1,"public_site_modified":True,"new_posts":0}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):raise PublishError("Unknown scope")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("XFIT_TEA_BREAKFAST_HANDOFF_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
