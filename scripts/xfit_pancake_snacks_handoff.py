"""One exact contextual link from protein snacks to the reviewed pancake recipe."""
import hashlib
import json
import sys
from pathlib import Path
from scripts.wp_publish import normalized_base, wp_request, PublishError, verify_public, editorial_links, classify_wp_write_failure
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_editorial_gate import check_document
from scripts.xfit_legacy_protein_snacks import read, URL, TITLE, MARKER, KEPT_LINKS, TARGET as PLANT
from scripts.xfit_legacy_fitness_pancakes import read as read_target, URL as TARGET, TITLE as TARGET_TITLE, MARKER as TARGET_MARKER
from scripts.xfit_porridge_refresh import URL as PORRIDGE

POST_ID = 7195
BACKUP = Path("reports/backups/xfit-pancake-snacks-handoff-original.json")
ANCHOR = '<p>Nezapomeňte na dopravu, chuť, použitelnost v receptu a alergeny. Pokud prodejce neuvádí potřebné nutriční hodnoty, cenu čistých bílkovin nelze spolehlivě dopočítat. Nekupujte velké balení nevyzkoušené příchutě jen kvůli nižší jednotkové ceně; nevyužitý prášek je zbytečný náklad.</p>'
HANDOFF = 'data-xfit-handoff="xfit-pancake-snacks-7195-20261129"'
PARAGRAPH = ('<p '+HANDOFF+'><strong>Máte chuť na teplou snídani?</strong> '
             'Vyzkoušejte <a href="'+TARGET+'">čtyři recepty na fitness lívance a palačinky</a> s modelovou cenou a výpočtem bílkovin. '
             'Dvě varianty s mléčnými výrobky a rostlinnou variantu připravíte i bez proteinového prášku.</p>')

def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def splice(raw):
    links = editorial_links(raw)
    if raw.count(MARKER)!=1 or raw.count(ANCHOR)!=1 or HANDOFF in raw or TARGET in links:
        raise PublishError("Reviewed recipe source changed or handoff already exists")
    if any(links.count(link)!=1 for link in KEPT_LINKS|{PLANT,PORRIDGE}):
        raise PublishError("Existing recipe routes missing or ambiguous")
    new=raw.replace(ANCHOR,ANCHOR+"\n"+PARAGRAPH,1)
    if new.replace("\n"+PARAGRAPH,"",1)!=raw or editorial_links(new).count(TARGET)!=1:
        raise PublishError("Unexpected change outside single handoff")
    check_document({"content":new},commercial=False)
    return new

def snapshot():
    target=read_target()
    if target['id']!=3984 or TARGET_MARKER not in target['content']['raw']:
        raise PublishError('Reviewed pancake recipe not published')
    verify_public(TARGET,TARGET_TITLE,target['content']['rendered'])
    before=read()
    verify_public(URL,TITLE,before["content"]["rendered"])
    new=splice(before["content"]["raw"])
    if BACKUP.exists():
        raise PublishError("Refusing to overwrite original")
    BACKUP.parent.mkdir(parents=True,exist_ok=True)
    BACKUP.write_text(json.dumps({"schema":1,"before":before,"after_sha":sha(new),"wordpress_writes":0},ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"state":"PANCAKE_SNACKS_HANDOFF_BACKUP_READY","post_id":POST_ID,"target_verified":True,"wordpress_writes":0}))

def apply():
    saved=json.loads(BACKUP.read_text(encoding="utf-8"))
    before=read()
    new=splice(before["content"]["raw"])
    if before["id"]!=POST_ID or saved.get("schema")!=1 or saved.get("wordpress_writes")!=0 or saved.get("before")!=before or saved.get("after_sha")!=sha(new):
        raise PublishError("Source changed after backup")
    try:
        wp_request(normalized_base(),"posts/"+str(POST_ID),payload={"content":new})
    except (PublishError,OSError,ValueError,TypeError) as exc:
        print(json.dumps({"state":"PANCAKE_SNACKS_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
    after=read()
    if after["content"]["raw"]!=new or stable_metadata(after)!=stable_metadata(before):
        raise PublishError("Exact source and metadata not verified; no retry")
    verify_public(URL,TITLE,after["content"]["rendered"])
    print(json.dumps({"state":"PUBLIC_PANCAKE_SNACKS_HANDOFF_VERIFIED","post_id":POST_ID,"url":URL,"target":TARGET,"posts_changed":1,"post_attempts":1,"public_site_modified":True,"new_posts":0}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):
            raise PublishError("Unknown scope")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("XFIT_PANCAKE_SNACKS_HANDOFF_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
