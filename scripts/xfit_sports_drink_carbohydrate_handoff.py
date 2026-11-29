"""One owned sports drink article: add a reviewed decision block, preserve all original HTML."""
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode
from scripts.wp_publish import MARKER, normalized_base, wp_request, PublishError, verify_public, editorial_links, classify_wp_write_failure
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_editorial_gate import check_document
from scripts.xfit_carbohydrate_refresh import read_source as read_target, URL as TARGET, TITLE as TARGET_TITLE

SLUG="xfit-os-jak-porovnat-cenu-sportovniho-napoje"
URL="https://xfit.cz/"+SLUG+"/"
TITLE="Jak porovnat cenu sportovního nápoje za litr hotového nápoje"
BACKUP=Path("reports/backups/xfit-sports-drink-carbohydrate-handoff-original.json")
HANDOFF='id="xfit-sports-drink-carbs-v1"'
ANCHOR=re.compile(r'<h2(?:\s[^>]*)?>6\. Další krok: porovnejte dvě konkrétní etikety</h2>')
DRINKWARE="https://xfit.cz/xfit-os-sejkry-a-sportovni-lahve/"
BLOCK=('''
<section id="xfit-sports-drink-carbs-v1" class="google-anno-skip" style="box-sizing:border-box;max-width:100%;margin:16px 0;padding:14px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;overflow-wrap:anywhere;">
<h2>Porovnejte také cenu sacharidů, nejen litru nápoje</h2>
<p>Pokud je vaším cílem pouze pití při běžné krátké aktivitě, speciální nápoj nemusí být potřebný. Jestliže při delším vytrvalostním výkonu plánujete také příjem sacharidů, samotná cena litru nestačí: dva nápoje mohou mít různý obsah sacharidů i při stejném objemu. Výpočet níže není doporučené dávkování ani hodnocení účinku.</p>
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:10px;">
<div style="padding:12px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><h3 style="margin-top:0;">Model A</h3><p>60 Kč/l · 6 g sacharidů na 100 ml hotového nápoje.</p><p><strong>60 g/l · 30 g za 30 Kč</strong></p><p>30 g v tomto modelu odpovídá 500 ml.</p></div>
<div style="padding:12px;border:1px solid #b9d1c8;border-radius:8px;background:#fff;"><h3 style="margin-top:0;">Model B</h3><p>20 Kč/l · 2 g sacharidů na 100 ml hotového nápoje.</p><p><strong>20 g/l · 30 g za 30 Kč</strong></p><p>30 g v tomto modelu odpovídá 1,5 l.</p></div>
</div>
<p><strong>Výsledek:</strong> oba modely mají stejnou cenu 30 g sacharidů, přestože cena litru je odlišná. To neznamená, že je vhodné vypít 1,5 l nápoje; objem tekutin posuzujte odděleně podle potřeby. Modelové údaje nepatří skutečným výrobkům.</p>
<p><strong>Vzorec:</strong> cena za litr ÷ (sacharidy v g na 100 ml × 10) × 30. Použijte údaje pro hotový nápoj podle etikety, nikoli pro neředěný koncentrát. Pokud obsah sacharidů není známý nebo je nulový, tento přepočet nemá smysl. Započítejte dopravu a celkovou cenu balení zvlášť.</p>
<p>Samostatný sacharidový prášek nemusí obsahovat elektrolyty a není automaticky plnohodnotným sportovním nápojem. Před nákupem porovnejte úplné složení, způsob přípravy a to, zda vám výrobek při tréninku vyhovuje.</p>
<p style="margin:12px 0 0;"><a href="'''+TARGET+'''" data-google-vignette="false" style="display:block;min-height:44px;box-sizing:border-box;padding:12px;border-radius:8px;background:#115e59;color:#fff;text-decoration:none;font-weight:700;">Porovnat maltodextrin, dextrózu a fruktózu →</a></p>
<p style="margin:8px 0 0;"><a href="'''+DRINKWARE+'''" style="display:inline-block;min-height:44px;box-sizing:border-box;padding:12px 0;color:#115e59;">Vybrat láhev jen tehdy, pokud vlastní nevyhovuje</a></p>
</section>
''').strip()

def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def splice(raw):
    matches=list(ANCHOR.finditer(raw))
    if not raw.startswith(MARKER+"\n") or len(matches)!=1 or HANDOFF in raw or TARGET in editorial_links(raw) or DRINKWARE in editorial_links(raw):
        raise PublishError("Reviewed article source changed or handoff already exists")
    # Verify the reviewed public model and surrounding checklist before editing.
    if not all(t in raw for t in ("750", "240", "12", "60 Kč", "20 Kč", "Kontrolní seznam před rozhodnutím")):
        raise PublishError("Reviewed sports drink source context changed")
    at=matches[0].start()
    new=raw[:at]+BLOCK+"\n"+raw[at:]
    if new.replace(BLOCK+"\n","",1)!=raw or editorial_links(new).count(TARGET)!=1 or editorial_links(new).count(DRINKWARE)!=1:
        raise PublishError("Unexpected change outside single reviewed block")
    check_document({"content":new},commercial=False)
    return new

def read():
    fields="id,slug,status,link,title,content,excerpt,categories,tags,sticky,featured_media,modified_gmt"
    rows=wp_request(normalized_base(),"posts?"+urlencode({"slug":SLUG,"context":"edit","status":"publish","per_page":2,"_fields":fields}))
    if not isinstance(rows,list) or len(rows)!=1:
        raise PublishError("Exact owned source not uniquely found")
    row=rows[0]
    if (type(row.get("id")) is not int or row["id"]<=0 or row.get("slug")!=SLUG or row.get("status")!="publish" or row.get("link")!=URL or row["title"]["raw"]!=TITLE or not isinstance(row["content"]["raw"],str) or not isinstance(row.get("modified_gmt"),str)):
        raise PublishError("Source identity mismatch")
    stable_metadata(row)
    return row

def snapshot():
    from scripts.xfit_drinkware_refresh import read_source as drinkware_source, URL as drinkware_url, TITLE as drinkware_title
    target,_=read_target()
    verify_public(TARGET,TARGET_TITLE,target)
    drinkware,_=drinkware_source()
    if drinkware_url!=DRINKWARE:raise PublishError("Drinkware route mismatch")
    verify_public(DRINKWARE,drinkware_title,drinkware)
    before=read()
    verify_public(URL,TITLE,before["content"]["rendered"])
    new=splice(before["content"]["raw"])
    if BACKUP.exists():raise PublishError("Never overwrite backup")
    BACKUP.parent.mkdir(parents=True,exist_ok=True)
    BACKUP.write_text(json.dumps({"schema":1,"before":before,"after_sha":sha(new),"wordpress_writes":0},ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"state":"SPORTS_DRINK_HANDOFF_BACKUP_READY","post_id":before["id"],"wordpress_writes":0,"word_count":check_document({"content":new},commercial=False)["word_count"]}))

def apply():
    saved=json.loads(BACKUP.read_text(encoding="utf-8"))
    before=read()
    new=splice(before["content"]["raw"])
    if saved.get("schema")!=1 or saved.get("wordpress_writes")!=0 or saved.get("before")!=before or saved.get("after_sha")!=sha(new):
        raise PublishError("Source changed after backup")
    try:
        wp_request(normalized_base(),"posts/"+str(before["id"]),payload={"content":new})
    except (PublishError,OSError,ValueError,TypeError) as exc:
        print(json.dumps({"state":"SPORTS_DRINK_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
    after=read()
    if after["id"]!=before["id"] or after["content"]["raw"]!=new or stable_metadata(after)!=stable_metadata(before):
        raise PublishError("Exact source and metadata not verified; no retry")
    verify_public(URL,TITLE,after["content"]["rendered"])
    print(json.dumps({"state":"PUBLIC_SPORTS_DRINK_HANDOFF_VERIFIED","post_id":before["id"],"url":URL,"target":TARGET,"posts_changed":1,"post_attempts":1,"public_site_modified":True,"new_posts":0}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):raise PublishError("Unknown scope")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("XFIT_SPORTS_DRINK_HANDOFF_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
