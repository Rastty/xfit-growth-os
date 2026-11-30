"""Two reviewed editorial sources, one verified flour destination, sequential writes."""
import hashlib
import json
import sys
from pathlib import Path
from scripts.wp_publish import normalized_base, wp_request, PublishError, verify_public, editorial_links, classify_wp_write_failure
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_editorial_gate import check_document
from scripts.xfit_legacy_fitness_pancakes import read as read_pancake, URL as PANCAKE_URL, TITLE as PANCAKE_TITLE, MARKER as PANCAKE_MARKER
from scripts.xfit_legacy_oat_cookies import read as read_cookie, URL as COOKIE_URL, TITLE as COOKIE_TITLE, MARKER as COOKIE_MARKER
from scripts.xfit_flour_refresh import read_source as read_target, URL as TARGET, TITLE as TARGET_TITLE

BACKUP=Path("reports/backups/xfit-flour-editorial-originals.json")
PANCAKE_ANCHOR="<p>Tenké palačinky potřebují tekutější těsto, které se rozlije po pánvi. U lívanců je směs hustší, takže drží v menších kolečkách. Vločky nebo protein mohou nasáknout různě; proto neexistuje poměr tekutiny, který bude fungovat pro každý výrobek. Začněte s menším množstvím, nechte těsto několik minut odstát a dolaďte hustotu po lžících. Ovesnou mouku lze připravit rozmixováním jemných vloček. Instantní ochucená kaše se nemusí chovat stejně a není univerzální náhradou mouky.</p>"
COOKIE_ANCHOR="<p>Nemusíte použít kokosový olej; běžný olej vhodný pro pečení podle etikety může stačit. Při výběru suroviny rozhoduje chuť, složení a návod výrobce. Strouhaný kokos není totéž co kokosová mouka, která saje jiné množství tekutiny.</p>"
PANCAKE_BLOCK=('<section id="xfit-flour-pancake-handoff" class="google-anno-skip" style="box-sizing:border-box;max-width:100%;margin:16px 0;padding:14px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;overflow-wrap:anywhere;">'
    '<h3 style="margin-top:0;">Jak vybrat mouku na lívance a palačinky?</h3>'
    '<p><strong>Klasické tenké palačinky:</strong> držte se hladké pšeničné mouky uvedené v receptu. <strong>Ovesné lívance:</strong> rozmixujte vločky ze zásob, případně použijte recept pro ovesnou mouku. <strong>Kokosová, rýžová nebo ořechová mouka:</strong> začněte receptem určeným pro konkrétní druh, protože změna mouky může ovlivnit hustotu, soudržnost a potřebné množství tekutiny.</p>'
    '<p>Modelově 60 g mouky z balení 500 g za 150 Kč stojí 18 Kč. Připočtěte vejce, tekutinu, náplň i další suroviny a cenu vydělte počtem hotových porcí. Jde o výpočet ceny, nikoli doporučený poměr náhrady.</p>'
    '<p>Pokud potřebujete bezlepkovou verzi, ověřte označení konkrétních surovin i ostatní přísady a použijte odpovídající recept. Z názvu mouky nelze bezpečnost při alergii ani celiakii odvodit.</p>'
    '<p style="margin-bottom:0;"><a data-google-vignette="false" href="'+TARGET+'" style="display:block;box-sizing:border-box;min-height:44px;padding:12px;background:#115e59;color:#fff;border-radius:8px;font-weight:700;text-decoration:none;">Porovnat mouky na pečení a cenu celé várky →</a></p></section>')
COOKIE_BLOCK=('<section id="xfit-flour-cookie-handoff" class="google-anno-skip" style="box-sizing:border-box;max-width:100%;margin:16px 0;padding:14px;border:1px solid #b9d1c8;border-radius:12px;background:#f4f9f6;color:#172d26;overflow-wrap:anywhere;">'
    '<h3 style="margin-top:0;">Kokosová mouka, strouhaný kokos nebo ovesné vločky?</h3>'
    '<p>V tomto receptu zachovejte strouhaný kokos a vločky. Kokosová mouka není jejich přímou náhradou, protože může vyžadovat jiné množství tekutin a pojiva. Pokud hledáte jemnější ovesnou strukturu, nejprve rozmixujte část vloček, které už máte doma. U alternativní mouky použijte recept pro konkrétní druh a začněte malou várkou.</p>'
    '<p>Modelově 50 g z balení 250 g za 100 Kč stojí 20 Kč, zatímco 50 g z balení 500 g za 150 Kč stojí 15 Kč. Tato čísla srovnávají hmotnost, nikoli stejný výsledek pečení. Při výběru zohledněte také další suroviny, alergeny a to, zda zbytek balení využijete.</p>'
    '<p style="margin-bottom:0;"><a data-google-vignette="false" href="'+TARGET+'" style="display:block;box-sizing:border-box;min-height:44px;padding:12px;background:#115e59;color:#fff;border-radius:8px;font-weight:700;text-decoration:none;">Srovnat kokosovou, ovesnou a další mouky →</a></p></section>')

SCOPES=((3984,read_pancake,PANCAKE_URL,PANCAKE_TITLE,PANCAKE_MARKER,PANCAKE_ANCHOR,PANCAKE_BLOCK),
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
    print(json.dumps({"state":"FLOUR_EDITORIAL_BACKUP_READY","post_ids":[r["post_id"] for r in rows],"wordpress_writes":0}))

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
            print(json.dumps({"state":"FLOUR_EDITORIAL_WRITE_DIAGNOSTIC","post_id":pid,"classification":classify_wp_write_failure(exc),"post_attempts":1}))
        after=read()
        if after["content"]["raw"]!=new or stable_metadata(after)!=stable_metadata(before):
            raise PublishError("Exact source and metadata not verified; no retry")
        verify_public(url,title,after["content"]["rendered"])
        print(json.dumps({"state":"PUBLIC_FLOUR_EDITORIAL_VERIFIED","post_id":pid,"url":url,"target":TARGET,"posts_changed":1,"post_attempts":1,"public_site_modified":True,"new_posts":0}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):raise PublishError("Unknown scope")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("FLOUR_EDITORIAL_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
