"""Correct exact reviewed legacy claims and add evidence-led practical HIIT guide."""
import hashlib
import itertools
import json
import sys
from pathlib import Path
from urllib.parse import urlencode
from scripts.wp_publish import normalized_base, wp_request, PublishError, verify_public, normalize_visible, article_visible, editorial_links, classify_wp_write_failure
from scripts.xfit_legacy_mat_release import stable_metadata
from scripts.xfit_coupon_cleanup import QUARANTINE_IDS
from scripts.xfit_editorial_gate import check_document

SLUG="proc-je-hiit-takovy-hit"
URL="https://xfit.cz/"+SLUG+"/"
TITLE="Proč je HIIT takový hit?"
MARKER='id="xfit-hiit-practical-v1"'
BODY=Path("content/revisions/legacy-hiit-practical.html")
BACKUP=Path("reports/backups/xfit-legacy-hiit-practical-original.json")
REVIEWED_ID=280
REVIEWED_SHA="0c1b8fdbdbdfb0e8704443d517a66b4ff45d68b53cff630198632034c54ceac4"
FIELDS="id,slug,status,link,title,content,excerpt,categories,tags,sticky,featured_media,modified_gmt"
ANCHORS=("Jak HIIT funguje?","Na které svalové partie je zaměřen?","Jaké jsou zdravotní účinky HIIT?","Na co dávat pozor?")
TARGETS={
    "https://xfit.cz/xfit-os-vybaveni-na-domaci-cviceni-nabidky/":"Vybavení na domácí cvičení",
    "https://xfit.cz/xfit-os-vyber-svihadla-na-doma/":"Jak vybrat švihadlo na doma",
}
# Exact reviewed visible strings. No broad HTML replacement; fail closed if source differs.
CORRECTIONS=(
    ("Když jej zapojíte do své rutiny, zhubnete, vybudujete si svalovou hmotu a zrychlíte metabolismus.", "HIIT může zlepšit kondici, ale nezaručuje úbytek hmotnosti ani svalový růst."),
    ("Vaše tělo bude dokonce spalovat kalorie ještě 2 hodiny po cvičení.", "Energetický výdej po cvičení závisí na průběhu aktivity a dalších okolnostech; nelze zaručit jednotnou dobu zvýšeného výdeje."),
    ("Dobrá kondička pak znamená menší riziko vzniku cukrovky, vysokého krevního tlaku nebo cholesterolu a srdečně-cévních onemocnění.", "Jedna tréninková metoda nenahrazuje zdravotní prevenci, individuální posouzení ani léčbu."),
    ("Obvykle se cvičí 30 vteřin až 3 minuty co nejintenzivnějším tempem a poté následuje přibližně stejně dlouhá chvíle pomalejšího tempa na zotavení.", "Délka pracovních úseků, intenzita a doba zotavení se mezi intervalovými programy liší. Maximální úsilí není univerzální podmínkou."),
    ("HIIT je užitečný i při posilování, vyzkoušejte např. zvedání činek jako vysokointenzivní aktivitu.", "Silový a intervalový trénink mají různé cíle. Zvedání činek neprovádějte na úkor techniky jen kvůli časovému tlaku."),
    ("Jelikož HIIT klade nároky na srdce a nepatří mezi tzv. “nízkonárazové” sporty (je tedy náročnější na klouby - s výjimkou použití eliptického trenažéru), určitě byste se měli poradit s lékařem, jestliže máte srdeční, kloubní či svalové obtíže anebo jste těhotná žena.", "Nárazová zátěž závisí na konkrétním pohybu, ne na samotném střídání intenzity. Pokud máte zdravotní obtíže nebo nejste si jistí vhodností intenzivního cvičení, poraďte se se zdravotníkem."),
)

def corrected_source(raw):
    for index,(old,new) in enumerate(CORRECTIONS):
        variants = [old]
        if index == 5:
            # GET-only proof confirmed the ASCII hyphen and decoded curly quotes.
            # Accept only equivalent encodings of those two characters.
            variants = [old.replace("“",left).replace("”",right)
                        for left,right in itertools.product(
                            ("“","&ldquo;","&#8220;","&#x201c;","&#x201C;"),
                            ("”","&rdquo;","&#8221;","&#x201d;","&#x201D;"))]
        found = [candidate for candidate in variants if raw.count(candidate)]
        if len(found)!=1 or raw.count(found[0])!=1:
            raise PublishError("Exact reviewed legacy claim differs; manual source review required")
        raw=raw.replace(found[0],new,1)
    return raw

def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def read():
    rows=wp_request(normalized_base(),"posts?"+urlencode({"slug":SLUG,"context":"edit","status":"publish","per_page":2,"_fields":FIELDS}))
    if not isinstance(rows,list) or len(rows)!=1:
        raise PublishError("Expected exactly one published source")
    row=rows[0]
    if (type(row.get("id")) is not int or row["id"]!=REVIEWED_ID or row["id"] in QUARANTINE_IDS
            or row.get("slug")!=SLUG or row.get("status")!="publish" or row.get("link")!=URL
            or normalize_visible(row.get("title",{}).get("raw",""))!=normalize_visible(TITLE)
            or not isinstance(row.get("modified_gmt"),str)):
        raise PublishError("Legacy source identity drift or quarantine")
    stable_metadata(row)
    return row

def revised(row):
    raw=row["content"]["raw"]
    rendered=row["content"]["rendered"]
    if not isinstance(raw,str) or not isinstance(rendered,str) or not 300<=len(raw.encode())<=100000:
        raise PublishError("Unexpected legacy source size")
    visible,_=article_visible(rendered)
    if any(normalize_visible(a) not in visible for a in ANCHORS):
        raise PublishError("Publicly reviewed HIIT anchors differ")
    if MARKER in raw or any(u in editorial_links(raw) for u in TARGETS):
        raise PublishError("Existing guide or target found; do not duplicate")
    # Preserve all original media, links and other source bytes outside six exact corrections.
    body=BODY.read_text(encoding="utf-8").strip()
    if body.count(MARKER)!=1 or any(editorial_links(body).count(u)!=1 for u in TARGETS):
        raise PublishError("Reviewed addition missing")
    proof=check_document({"content":body},commercial=False)
    if proof["word_count"]<1800:
        raise PublishError("Editorial addition below 1800 words")
    corrected=corrected_source(raw)
    new=corrected+"\n\n"+body
    if not new.startswith(corrected+"\n\n") or editorial_links(new)!=editorial_links(raw)+editorial_links(body):
        raise PublishError("Original source or link sequence altered")
    return new,proof["word_count"]

def verify_targets():
    for url,expected_title in TARGETS.items():
        slug=url.rstrip("/").split("/")[-1]
        rows=wp_request(normalized_base(),"posts?"+urlencode({"slug":slug,"context":"view","status":"publish","per_page":2,"_fields":"id,slug,status,link,title,content"}))
        if not isinstance(rows,list) or len(rows)!=1:
            raise PublishError("Target not unique")
        row=rows[0]
        title=row.get("title",{}).get("rendered","")
        if row.get("slug")!=slug or row.get("link")!=url or row.get("status")!="publish" or normalize_visible(expected_title) not in normalize_visible(title):
            raise PublishError("Target identity changed")
        verify_public(url,title,row["content"]["rendered"])

def require_reviewed_source(row):
    if row['id']!=REVIEWED_ID or sha(row['content']['raw'])!=REVIEWED_SHA:
        raise PublishError('Reviewed source fingerprint changed; no write')

def snapshot():
    verify_targets()
    before=read()
    require_reviewed_source(before)
    verify_public(URL,TITLE,before["content"]["rendered"])
    new,words=revised(before)
    if BACKUP.exists():
        raise PublishError("Never overwrite backup")
    BACKUP.parent.mkdir(parents=True,exist_ok=True)
    BACKUP.write_text(json.dumps({"schema":1,"before":before,"before_sha":sha(before["content"]["raw"]),"after_sha":sha(new),"wordpress_writes":0},ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"state":"HIIT_PRACTICAL_BACKUP_READY","post_id":before["id"],"new_editorial_words":words,"wordpress_writes":0}))

def apply():
    saved=json.loads(BACKUP.read_text(encoding="utf-8"))
    before=read()
    require_reviewed_source(before)
    new,words=revised(before)
    if saved.get("schema")!=1 or saved.get("wordpress_writes")!=0 or saved.get("before")!=before or saved.get("before_sha")!=sha(before["content"]["raw"]) or saved.get("after_sha")!=sha(new):
        raise PublishError("Source changed after backup")
    try:
        wp_request(normalized_base(),"posts/"+str(before["id"]),payload={"content":new})
    except (PublishError,OSError,ValueError,TypeError) as exc:
        print(json.dumps({"state":"HIIT_WRITE_DIAGNOSTIC","classification":classify_wp_write_failure(exc),"post_attempts":1}))
    after=read()
    if after["content"]["raw"]!=new or stable_metadata(after)!=stable_metadata(before):
        raise PublishError("Exact source and metadata not verified; no retry")
    verify_public(URL,TITLE,after["content"]["rendered"])
    print(json.dumps({"state":"PUBLIC_HIIT_PRACTICAL_VERIFIED","post_id":before["id"],"url":URL,"new_editorial_words":words,"original_media_and_links_preserved":True,"corrected_claims":len(CORRECTIONS),"posts_changed":1,"post_attempts":1,"new_posts":0,"public_site_modified":True}))

if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ("snapshot","apply"):
            raise PublishError("Unknown scope")
        (snapshot if sys.argv[1]=="snapshot" else apply)()
    except (PublishError,OSError,ValueError,KeyError,TypeError) as exc:
        print("XFIT_HIIT_PRACTICAL_BLOCKED: "+(str(exc) if isinstance(exc,PublishError) else type(exc).__name__))
        raise SystemExit(2)
