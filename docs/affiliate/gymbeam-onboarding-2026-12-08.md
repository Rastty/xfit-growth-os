# XFIT – second merchant onboarding (2026-12-08)

## Decision
Prioritize GymBeam CZ for broader overlap across existing advisors; keep Sportago as the specialist equipment lead from the November 27 research. Fitness007 is a backup/parallel application candidate. No campaign approval, exact product overlap, feed schema, paid commission or publication is asserted.

- GymBeam: https://www.dognet.cz/kampane/gymbeam-cz/ — public terms distinguish content publishers (10-day window; own brands first/repeat 8%/5%, other brands 5%/2.5%) and catalog publishers (2%, 3-day window). Ask the manager which classification applies to XFIT's editorial comparison pages. XML listed. 
- Fitness007: https://ehub.cz/93a5387a-fitness007-cz — public default groups 6% new and 4% returning, clothing 10%/6%; 15-day window. Confirm feed and precise link terms in account.
- Sportago: https://www.dognet.cz/kampane/sportago-cz/ — up to 12%, 30 days, XML; dedicated equipment assortment; previous research remains valid as public lead, not approval.
- inSPORTline: https://www.vivnetworks.com/affiliate-katalog/insportlinecz/ — up to 5%, 30 days, XML; higher-ticket equipment lead.
Public terms may change and actual publisher rates may differ. No forecast based on advertised maximum.

## Owner action, once
1. Apply for GymBeam CZ from XFIT's own registered publisher property in Dognet. Confirm content/catalog classification, use of data and images, Czech CZK VAT-inclusive feed, link contract.
2. After approval, obtain the authorized XML feed in the publisher interface (https://www.dognet.cz/xml-feedy/). Confirm actual Heureka SHOP/SHOPITEM structure and documented PRICE_VAT in CZK; if Google Shopping or another schema, leave the feature disabled until reviewed.
3. In this repository's Settings > Secrets and variables > Actions, set secret XFIT_GYMBEAM_FEED_URL to authorized URL. Set variables XFIT_GYMBEAM_FEED_HOST to the exact approved feed hostname and XFIT_GYMBEAM_FEED_CONTRACT to HEUREKA_CZK_VAT_APPROVED. Last, set XFIT_GYMBEAM_FEED_ENABLED=true. No secret in issues or chat. Save an actual campaign-generated tracked product link privately for later review; this intake does not use or follow it.
4. Run existing XFIT Affiliate Feed Validation. The optional screen reports aggregate counts only, rejects unexpected schemas/hosts/redirects, and excludes ambiguous identifiers from the readiness count. No WordPress writes and no affiliate clicks. Existing NaMaximum summary is retained before optional step.

## Next gate
Actual source readiness must be proven on the approved feed. Review exact product identity/GTIN, pack/variant and brand evidence and independent price/availability limitations before enabling any cross-store projection. Do not equate aggregate screening with matched products or valid affiliate tracking. Reuse existing reviewed matcher contract rather than inventing a second matcher. No WordPress release until separate review and explicit campaign-link proof.