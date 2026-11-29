"""One exact contextual link from the breakfast guide to distinct savoury side dishes."""
import hashlib
import json
import sys
from pathlib import Path
from scripts.wp_publish import normalized_base, wp_request, PublishError, verify_public, editorial_links, classify_wp_write_failure
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_editorial_gate import check_document
from scripts.xfit_legacy_fitness_pancakes import read, URL, TITLE, MARKER
from scripts.xfit_legacy_savoury_pancakes import read as read_target, URL as TARGET, TITLE as TARGET_TITLE, MARKER as TARGET_MARKER
from scripts.xfit_porridge_refresh import URL as PORRIDGE
from scripts.xfit_nuts_seeds_refresh import URL as NUTS
from scripts.xfit_cooking_oil_refresh import URL as OIL

POST_ID = 3984
BACKUP = Path("reports/backups/xfit-savoury-breakfast-handoff-original.json")
ANCHOR = "<p>Další nápady najdete v <a href=\"https://xfit.cz/jaky-typ-proteinu-si-vybrat-pro-pripravu-proteinovych-snacku-a-napoju/\">průvodci proteinovými svačinami</a>, <a href=\"https://xfit.cz/budujte-svaly-s-fitness-ryzovou-kasi-jednoduchy-recept/\">receptech na rýžovou kaši</a> a <a href=\"https://xfit.cz/7-kreativnich-fitness-receptu-na-ovesne-susenky-vyzkousejte-nove-kombinace/\">sedmi receptech na ovesné sušenky</a>.</p>"
HANDOFF = 'data-xfit-handoff="xfit-savoury-breakfast-3984-20261129"'
PARAGRAPH = ('<p '+HANDOFF+'><strong>Máte raději slaný oběd než sladkou snídani?</strong> '
             'Připravte si <a href="'+TARGET+'">slané přílohové lívance se špenátem, cuketou nebo tvarohem</a>. '
             'Všechny tři varianty lze uvařit z běžných surovin bez doplňků.</p>')

def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def splice(raw):
    links = editorial_links(raw)
    if raw.count(MARKER)!=1 or raw.count(ANCHOR)!=1 or HANDOFF in raw or TARGET in links:
        raise PublishError("Reviewed recipe source changed or handoff already exists")
    if any(links.count(link)!=1 for link in {PORRIDGE,NUTS,OIL,"https://xfit.cz/xfit-os-syrovatkovy-protein-porovnani/","https://xfit.cz/xfit-os-rostlinne-proteiny-porovnani/","https://xfit.cz/xfit-os-arasidova-a-orechova-masla/"}):
        raise PublishError("Existing recipe routes missing or ambiguous")
    new=raw.replace(ANCHOR,ANCHOR+"\n"+PARAGRAPH,1)
    if new.replace("\n"+PARAGRAPH,"",1)!=raw or editorial_links(new).count(TARGET)!=1:
        raise PublishError("Unexpected change outside single handoff")
    check_document({"content":new},commercial=False)
    return new

def snapshot():
    target=read_target()
    if target['id']!=3962 or TARGET_MARKER not in target['content']['raw']:
        raise PublishError('Reviewed pancake recipe not published')
    verify_public(TARGET,TARGET_TITLE,target['content']['rendered'])
    before=read()
    verify_public(URL,TITLE,before["content"]["rendered"])
    new=splice(before["content"]["raw"])
    if BACKUP.exists():
        raise PublishError("Refusing to overwrite original")
    BACKUP.parent.mkdir(parents=True,exist_ok=True)
    BACKUP.write_text(json.dumps({"schema":1,"before":before,"after_sha":sha(new),"wordpress_writes":0},ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"state":"SAVOURY_BREAKFAST_HANDOFF_BACKUP_READY","post_id":POST_ID,"target_verified":True,"wordpress_writes":0}))

def apply():
    saved=json.loads(BACKUP.read_text(encoding="utf-8"))
    before=read()
    new=splice(before["content"]["raw"])
    if before["id"]!=POST_ID or saved.get("schema")!=1 or saved.get("wordpress_writes")!=0 or saved.get("before")!=before or saved.get("after_sha")!=sha(new):
        raise PublishError("Source changed after backup")
    try:
        wp_request(normalized_base(),"posts/"+str(POST_ID),payload={"content":new})
    except (PublishError,OSError,ValueError,TypeError) as exc:
        print(json.dumps({"state":"SAVOURY_BREAKFAST_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
    after=read()
    if after["content"]["raw"]!=new or stable_metadata(after)!=stable_metadata(before):
        raise PublishError("Exact source and metadata not verified; no retry")
    verify_public(URL,TITLE,after["content"]["rendered"])
    print(json.dumps({"state":"PUBLIC_SAVOURY_BREAKFAST_HANDOFF_VERIFIED","post_id":POST_ID,"url":URL,"target":TARGET,"posts_changed":1,"post_attempts":1,"public_site_modified":True,"new_posts":0}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):
            raise PublishError("Unknown scope")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("XFIT_SAVOURY_BREAKFAST_HANDOFF_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
