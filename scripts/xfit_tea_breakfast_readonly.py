"""Reconcile uncertain breakfast handoff by GET only; never retry the write."""
import json
from scripts.xfit_tea_breakfast_handoff import read, HANDOFF, PARAGRAPH, TARGET, URL, TITLE, POST_ID
from scripts.wp_publish import editorial_links, verify_public, PublishError

def main():
    row=read()
    raw=row["content"]["raw"]
    marker_count=raw.count(HANDOFF)
    links=editorial_links(raw).count(TARGET)
    if marker_count==1 and raw.count(PARAGRAPH)==1 and links==1:
        state="EXACT_BLOCK_PRESENT"
    elif marker_count==0 and links==0:
        state="BLOCK_ABSENT"
    else:
        state="PARTIAL_OR_CHANGED"
    verify_public(URL,TITLE,row["content"]["rendered"])
    print(json.dumps({"state":"TEA_BREAKFAST_GET_ONLY_PROOF","post_id":POST_ID,"block_state":state,"public_readback":True,"wordpress_writes":0,"original_metadata_comparison":"UNKNOWN"}))

if __name__=="__main__":
    try:
        main()
    except (PublishError, OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"state":"TEA_BREAKFAST_GET_ONLY_UNAVAILABLE","error_type":type(exc).__name__,"wordpress_writes":0}))
        raise SystemExit(2)
