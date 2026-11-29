"""One exact contextual handoff from reviewed recipe to live porridge adviser."""
import hashlib
import json
import sys
from pathlib import Path
from scripts.wp_publish import normalized_base, wp_request, PublishError, verify_public, editorial_links, classify_wp_write_failure
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_editorial_gate import check_document
from scripts.xfit_legacy_protein_snacks import read, URL, TITLE, MARKER, KEPT_LINKS, TARGET as PLANT
from scripts.xfit_porridge_refresh import read_source, URL as TARGET, TITLE as TARGET_TITLE

POST_ID = 7195
BACKUP = Path("reports/backups/xfit-porridge-snacks-handoff-original.json")
ANCHOR = '<p>Pokud právě vybíráte vhodné máslo, podívejte se na <a href="https://xfit.cz/xfit-os-arasidova-a-orechova-masla/">porovnání arašídových a ořechových másel podle ceny a gramáže</a>. Ověřte alergeny i složení. Máte-li doma vhodné máslo, nekupujte další.</p>'
HANDOFF = 'data-xfit-handoff="xfit-porridge-snacks-7195-20261129"'
PARAGRAPH = ('<p '+HANDOFF+'><strong>Vybíráte základ na kaši?</strong> '
             'Obyčejné vločky stačí. Pokud potřebujete rychle připravit jiný druh, '
             '<a href="'+TARGET+'">porovnejte instantní snídaňové kaše podle suroviny a ceny za 50 g</a>. '
             'Před nákupem ověřte složení, alergeny a způsob přípravy. Pokud vhodný základ máte, další nekupujte.</p>')

def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def splice(raw):
    links = editorial_links(raw)
    if raw.count(MARKER)!=1 or raw.count(ANCHOR)!=1 or HANDOFF in raw or TARGET in links:
        raise PublishError("Reviewed recipe source changed or handoff already exists")
    if any(links.count(link)!=1 for link in KEPT_LINKS|{PLANT}):
        raise PublishError("Existing recipe routes missing or ambiguous")
    new=raw.replace(ANCHOR,ANCHOR+"\n"+PARAGRAPH,1)
    if new.replace("\n"+PARAGRAPH,"",1)!=raw or editorial_links(new).count(TARGET)!=1:
        raise PublishError("Unexpected change outside single handoff")
    check_document({"content":new},commercial=False)
    return new

def snapshot():
    target,_=read_source()
    verify_public(TARGET,TARGET_TITLE,target)
    before=read()
    verify_public(URL,TITLE,before["content"]["rendered"])
    new=splice(before["content"]["raw"])
    if BACKUP.exists():
        raise PublishError("Refusing to overwrite original")
    BACKUP.parent.mkdir(parents=True,exist_ok=True)
    BACKUP.write_text(json.dumps({"schema":1,"before":before,"after_sha":sha(new),"wordpress_writes":0},ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"state":"PORRIDGE_SNACKS_HANDOFF_BACKUP_READY","post_id":POST_ID,"target_verified":True,"wordpress_writes":0}))

def apply():
    saved=json.loads(BACKUP.read_text(encoding="utf-8"))
    before=read()
    new=splice(before["content"]["raw"])
    if before["id"]!=POST_ID or saved.get("schema")!=1 or saved.get("wordpress_writes")!=0 or saved.get("before")!=before or saved.get("after_sha")!=sha(new):
        raise PublishError("Source changed after backup")
    try:
        wp_request(normalized_base(),"posts/"+str(POST_ID),payload={"content":new})
    except (PublishError,OSError,ValueError,TypeError) as exc:
        print(json.dumps({"state":"PORRIDGE_SNACKS_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
    after=read()
    if after["content"]["raw"]!=new or stable_metadata(after)!=stable_metadata(before):
        raise PublishError("Exact source and metadata not verified; no retry")
    verify_public(URL,TITLE,after["content"]["rendered"])
    print(json.dumps({"state":"PUBLIC_PORRIDGE_SNACKS_HANDOFF_VERIFIED","post_id":POST_ID,"url":URL,"target":TARGET,"posts_changed":1,"post_attempts":1,"public_site_modified":True,"new_posts":0}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):
            raise PublishError("Unknown scope")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("XFIT_PORRIDGE_SNACKS_HANDOFF_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
