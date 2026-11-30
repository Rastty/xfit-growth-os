"""Two reviewed editorial sources, one verified sweetener destination, sequential writes."""
import hashlib
import json
import sys
from pathlib import Path
from scripts.wp_publish import normalized_base, wp_request, PublishError, verify_public, editorial_links, classify_wp_write_failure
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_editorial_gate import check_document
from scripts.xfit_sugar_label_revision import read as read_sugar, URL as SUGAR_URL, TITLE as SUGAR_TITLE
from scripts.xfit_legacy_oat_cookies import read as read_cookie, URL as COOKIE_URL, TITLE as COOKIE_TITLE, MARKER as COOKIE_MARKER
from scripts.xfit_sweetener_refresh import read_source as read_target, URL as TARGET, TITLE as TARGET_TITLE

BACKUP=Path("reports/backups/xfit-sweetener-editorial-originals.json")
SUGAR_ANCHOR="<p>Pokud má výrobek v tabulce 12 g cukrů na 100 g a sníte 150 g, obsahuje tato porce 18 g celkových cukrů. Pokud druhý výrobek obsahuje 8 g na 100 g, stejná porce má 12 g. Jde o modelový výpočet, ne o naměřené údaje konkrétních výrobků. Z těchto čísel nelze vyčíslit přesný podíl volných cukrů.</p>"
COOKIE_ANCHOR="<p>Med je zdrojem cukrů, nikoli automaticky výhodnější náhradou cukru. Nepoužívejte označení bez přidaných cukrů pro variantu slazenou medem. Med není vhodný pro děti mladší jednoho roku; tyto recepty nejsou určeny jako kojenecká výživa.</p>"
SUGAR_BLOCK=('<section id="xfit-sweetener-label-handoff" class="google-anno-skip" style="box-sizing:border-box;max-width:100%;margin:16px 0;padding:14px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;overflow-wrap:anywhere;">'
    '<h2 style="margin-top:0;">Co když chcete při domácím pečení ubrat cukr?</h2>'
    '<p>Nejdříve vyzkoušejte ověřený méně sladký recept. Pokud cukr nahrazujete jinou surovinou, čtěte úplné složení a pokyny pro použití: stejná hmotnost nemusí znamenat stejnou sladivost ani stejnou strukturu těsta. Nápis bez cukru také nevypovídá o celkové výživové hodnotě pokrmu.</p>'
    '<p>Například pokud recept podle návodu vyžaduje 40 g výrobku z balení 500 g za 150 Kč, modelová cena spotřebovaného množství je 12 Kč. Nejde o doporučenou dávku ani univerzální poměr náhrady.</p>'
    '<p style="margin-bottom:0;"><a data-google-vignette="false" href="'+TARGET+'" style="display:block;box-sizing:border-box;min-height:44px;padding:12px;background:#115e59;color:#fff;border-radius:8px;font-weight:700;text-decoration:none;">Porovnat erythritol, xylitol a cenu náhrady v receptu →</a></p></section>')
COOKIE_BLOCK=('<section id="xfit-sweetener-cookie-handoff" class="google-anno-skip" style="box-sizing:border-box;max-width:100%;margin:16px 0;padding:14px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;overflow-wrap:anywhere;">'
    '<h3 style="margin-top:0;">Chcete sušenky méně sladké?</h3>'
    '<p>U této banánové varianty nejdříve vynechte med, pokud vám vyhovuje přirozená sladkost banánu. U ostatních receptů není možné slíbit stejnou konzistenci po výměně cukru nebo medu. Zvolte recept určený pro konkrétní sladidlo, řiďte se jeho etiketou a zkoušejte malou várku.</p>'
    '<p>Xylitol uchovávejte mimo dosah psů včetně hotových sušenek. Pokud žádnou další surovinu nepotřebujete, nekupujte ji.</p>'
    '<p style="margin-bottom:0;"><a data-google-vignette="false" href="'+TARGET+'" style="display:block;box-sizing:border-box;min-height:44px;padding:12px;background:#115e59;color:#fff;border-radius:8px;font-weight:700;text-decoration:none;">Srovnání sladidel na pečení a cena podle etikety →</a></p></section>')

SCOPES=((607,read_sugar,SUGAR_URL,SUGAR_TITLE,"<!-- xfit-sugar-label-revision-20261127 -->",SUGAR_ANCHOR,SUGAR_BLOCK),
        (11047,read_cookie,COOKIE_URL,COOKIE_TITLE,COOKIE_MARKER,COOKIE_ANCHOR,COOKIE_BLOCK))

def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def splice(raw,marker,anchor,block):
    if not isinstance(raw,str) or raw.count(marker)!=1 or raw.count(anchor)!=1:
        raise PublishError("Reviewed source marker or anchor drifted")
    if TARGET in editorial_links(raw):
        raise PublishError("Destination already linked; do not duplicate")
    new=raw.replace(anchor,anchor+"\n"+block,1)
    if new.replace("\n"+block,"",1)!=raw or editorial_links(new).count(TARGET)!=1:
        raise PublishError("Unexpected change outside reviewed block")
    check_document({"content":new},commercial=False)
    return new

def snapshot():
    target,_=read_target()
    verify_public(TARGET,TARGET_TITLE,target)
    rows=[]
    for pid,read,url,title,marker,anchor,block in SCOPES:
        row=read()
        if row["id"]!=pid:raise PublishError("Wrong pinned source")
        verify_public(url,title,row["content"]["rendered"])
        new=splice(row["content"]["raw"],marker,anchor,block)
        rows.append({"post_id":pid,"before":row,"after_sha":sha(new)})
    if BACKUP.exists():raise PublishError("Never overwrite backup")
    BACKUP.parent.mkdir(parents=True,exist_ok=True)
    BACKUP.write_text(json.dumps({"schema":1,"rows":rows,"wordpress_writes":0},ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"state":"SWEETENER_EDITORIAL_BACKUP_READY","post_ids":[r["post_id"] for r in rows],"wordpress_writes":0}))

def apply():
    saved=json.loads(BACKUP.read_text(encoding="utf-8"))
    if saved.get("schema")!=1 or saved.get("wordpress_writes")!=0 or [r["post_id"] for r in saved["rows"]]!=[s[0] for s in SCOPES]:
        raise PublishError("Invalid backup manifest")
    # Check every source against its immutable backup before the first POST.
    for scope,entry in zip(SCOPES,saved["rows"]):
        pid,read,url,title,marker,anchor,block=scope
        row=read()
        if row!=entry["before"] or sha(splice(row["content"]["raw"],marker,anchor,block))!=entry["after_sha"]:
            raise PublishError("Source changed after backup")
    for scope,entry in zip(SCOPES,saved["rows"]):
        pid,read,url,title,marker,anchor,block=scope
        before=read()
        if before!=entry["before"]:raise PublishError("Concurrent source edit; no write")
        new=splice(before["content"]["raw"],marker,anchor,block)
        try:
            wp_request(normalized_base(),"posts/"+str(pid),payload={"content":new})
        except (PublishError,OSError,ValueError,TypeError) as exc:
            print(json.dumps({"state":"SWEETENER_EDITORIAL_WRITE_DIAGNOSTIC","post_id":pid,"classification":classify_wp_write_failure(exc),"post_attempts":1}))
        after=read()
        if after["content"]["raw"]!=new or stable_metadata(after)!=stable_metadata(before):
            raise PublishError("Exact source and metadata not verified; no retry")
        verify_public(url,title,after["content"]["rendered"])
        print(json.dumps({"state":"PUBLIC_SWEETENER_EDITORIAL_VERIFIED","post_id":pid,"url":url,"target":TARGET,"posts_changed":1,"post_attempts":1,"public_site_modified":True,"new_posts":0}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):raise PublishError("Unknown scope")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("SWEETENER_EDITORIAL_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
