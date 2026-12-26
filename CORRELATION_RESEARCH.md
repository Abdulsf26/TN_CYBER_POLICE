# Correlation: method and reasons

`correlation.txt` in the project folder is empty, so this method is our choice. Please send your version if it was meant to contain one.

| Method | For | Against | Used |
|---|---|---|---|
| Exact match on normalised identifiers | Explainable; every link shows the shared value | Misses links without a shared value | Yes |
| Shared infrastructure with link strength | Finds sites of one operator | Hosting and DNS are shared by strangers | Yes, graded |
| Text similarity between pages | Finds copied sites | Templates look alike | Yes, as support |
| Probabilistic record linkage (Fellegi-Sunter, for example Splink) | Handles spelling differences in names | Needs real data to set its weights, and its results are probabilities | Not yet |
| Model decides the links | Little to set up | Not reproducible, hard to defend | No |

## How it works

1. Normalise: phone numbers, UPI IDs, links and domains get one spelling.
2. Link sources in a case that contain the same identifier. Common values (such as gmail.com), identifiers beside more than 25 others, and the complainant's own details are left out.
3. Compare websites across all cases:

| Shared element | Weight |
|---|---|
| Payment identifier | 90% |
| Contact, analytics account, certificate, page text (times how alike) | 85% |
| Registrant | 60% |
| Redirect or reference, named in one earlier record | 50% |
| IP address | 40% |
| Registered together within 3 days | 30% |
| Similar name | 25% |
| Nameserver | 12% |

4. Multiply by the reliability of the source, then combine independent kinds: 1 - (1 - a)(1 - b). From 75% a link is strong, from 40% medium. From 55% two domains join a group, so an IP address with a nameserver (46%) does not, but an IP address with a common registration date (57%) does.
5. The numbers are starting values and can be changed under Settings, Confidence.

A link is a lead. It does not prove the same operator.

## Outside sources and what investigators advise

- Strong: the same analytics or verification ID, or a private certificate. Weak: a shared IP address or nameserver, because Cloudflare and shared hosting join strangers (Information Laundromat, informationlaundromat.com/about; CircleID, "The Phishing Domain You Missed Shares a Nameserver"). So an address with more than 40 domains is counted, not listed, and delivery network addresses are not asked about.
- Passive DNS must be read with dates: a domain that left the address before the examined one was registered is dropped (THOR Collective, dispatch.thorcollective.com/p/open-season-passive-dns).
- The Quora answer is that nobody outside can list every website on an address (quora.com/How-can-I-find-all-the-websites-on-a-particular-IP); collected DNS history gives a part of them. Reddit users report that hidden registrants make reverse WHOIS weak, so only public registrants are asked about.
- crt.sh was often overloaded in 2026; Cert Spotter answers fast but only with current certificates (issued.live/news/crt-sh-alternatives-certificate-transparency-search, by a vendor). Both are asked.
- A new website is detected through RFC 9727 api-catalog, OpenAPI, OpenSearch, forms and documentation examples.

## Next step

Once some hundred human-verified pairs exist, Splink could be tuned on them for names and addresses. Keep its links separate from the exact ones.
