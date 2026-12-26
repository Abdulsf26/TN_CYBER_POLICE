# Legal compliance check, 23 December 2026

A working list for your legal officer. It is not legal advice, and the policy texts are drafts until your legal officer has approved them.

## Your checklist

| Item | State | What was done |
|---|---|---|
| Privacy policy | Done, draft | `legal.html#privacy`, English and Tamil |
| Cookies, terms, refunds | Removed on request | Only officers use the app; it sets no cookies. The public complaint page keeps privacy, grievance officer, accessibility and copyright, because it takes personal data from citizens |
| Consent box on forms | Done | Complaint form: box not ticked in advance; the server refuses text and recordings without it and saves the notice version and time. Add user: confirmation that the officer was informed. Sign-in, search and settings forms collect no new personal data from the public |
| Only important data | Done | Name, mobile number and amount are optional and marked so |
| Analytics and embeds | None found | No analytics, advertising, outside fonts or outside scripts. The server's content policy blocks them |
| Name and address in the footer | Done, please confirm | On every page. Change it in Settings, Office |
| Grievance officer | **Open** | The page and fields exist. It says "Not yet named" until you enter a name |
| Fake reviews, "No. 1" claims, countdown timers | None found | Such texts exist only in the practice scam websites, on purpose |
| Hidden charges | None | No payment is taken anywhere |
| Image copyrights | Done, one open | Sources and licences: `legal.html#credits`. The State emblem needs permission |
| Alt text | Done | Every picture has one; charts have a text description |
| Rest of your list | Not readable | The end of the picture was cut off. Please send it |

## Risks before going live

| Risk | Law or guideline | What to do |
|---|---|---|
| Emblem of Tamil Nadu used without written permission | Emblems and Names (Prevention of Improper Use) Act, 1950 and Rules, 1982 | Get written permission, or remove `web/tn-emblem.png` |
| Grievance officer not named | DPDP Act, 2023; good practice today | Name one in Settings, Office |
| No encrypted connection: the app speaks plain HTTP | DPDP Act s.8(5), security safeguards | Put it behind HTTPS before anyone outside your computer uses it |
| Case data and recordings are not encrypted on the disk | DPDP Act s.8(5) | Use an encrypted disk and backups |
| The administrator chooses a weak password during first setup | DPDP Act s.8(5) | Choose a long, unique password and store it securely |
| A website copy can hold personal data and scam content | DPDP Act; Information Technology Act | Pass on the ZIP only as evidence, do not publish it |
| Practice accounts have a password shown to everyone | DPDP Act s.8(5) | Never use `--demo` for live work; without it these accounts are not offered |
| No fixed storage period; nothing is deleted by itself | DPDP Act s.8(7), Rules 8 | Decide a period. Section 17(4) relieves the State of some erasure duties; let your legal officer confirm |
| Breach reporting is manual | CERT-In Directions of 28.04.2022: report within 6 hours, keep logs 180 days in India. DPDP Rule 7: tell people and the Board without delay, details within 72 hours | Write down who reports and to whom |
| Web server keeps no access log | CERT-In Directions, logs for 180 days | Switch on logs in the HTTPS server in front |
| Complaints from persons under 18 | DPDP Act s.9, Rule 10: verifiable consent of a parent | The policy asks for a parent; age is not checked. Decide the procedure |
| Cloud AI model, if switched on, receives case text | DPDP Act; service rules | Leave it off (it is off now) or get approval |
| Website addresses are looked up with outside services | Confidentiality of an investigation | Told in the privacy policy. Switch off in Settings, Connections if not wanted |
| Address in the footer comes from newspapers and other secondary sources | Accuracy | Confirm it |
| Government website rules | GIGW 3.0: gov.in address, WCAG 2.1 AA, security audit, content review | Needs an audit by an authorised body |
| Tamil legal texts not checked by a lawyer or translator | DPDP Act s.5 and 6: clear and plain language | Have them reviewed |

## Dates of the data protection law

The Digital Personal Data Protection Rules were published on 13 November 2025. Most duties (notice, consent, security, breach, rights) begin about 13 May 2027. The page follows them already.
Section 17(1)(c) of the Act frees work to prevent, detect or investigate offences from many duties, but not from responsibility and security. That is why consent is not named as the only legal ground and deletion is not promised.

## When the privacy policy changes

Change the text and `DATE` in `web/legal.js`, and `NOTICE` in `app/portal.py`, on the same day. Each complaint then shows which version the citizen agreed to.

## Sources

DPDP Rules: https://www.dpdpa.com/DPDP_Rules_2025_English_only.pdf
CERT-In Directions: https://www.cert-in.org.in/PDF/CERT-In_Directions_70B_28.04.2022.pdf
False information to a public servant, BNS section 217: https://www.advocatekhoj.com/library/bareacts/bharatiyanyayasanhita/217.php
Misuse of government emblems: https://www.thehindu.com/news/national/tamil-nadu/those-misusing-govt-emblems-will-face-action/article38300105.ece
GIGW: https://guidelines.india.gov.in/guidelines/
