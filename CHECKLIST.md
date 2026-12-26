# Checklist

Each line was tested with invented data. "Full check" means `tests/check_all.py`; it writes the latest local results to `CHECKLIST_RESULTS.md`, which is ignored by Git.
**Done** = works as asked. **Partly** = works, with the limit stated.

## Your two extra requests

| Request | State | Proof or limit |
|---|---|---|
| Automate all, plus the normal way per case | Done | Full check and browser test |
| Checkboxes for what is needed, also per complaint | Done | Full check |
| One ZIP with screenshots and everything, one PDF, one TXT | Done | The full check creates and verifies these in temporary data; generated case exports are not committed |
| Secure hash | Done | SHA-256 per file, signed list, encrypted originals; a one-word change is detected |

## Your monitoring request

| Request | State | Proof or limit |
|---|---|---|
| Results as boxes in the web page, besides PDF, ZIP and TXT | Done | Full check and browser test |
| Whole case: websites go to a separate monitoring list | Done | Full check; harmless websites are left out |
| Single complaint: ask "Add to monitoring?" below the results | Done | Full check and browser test |
| List with name, URL, Monitor or Stop, Export, View | Done | Browser test, also at phone width |
| Checkbox per website for what to monitor, not all by default | Done | Four of twelve are ticked at first |
| The eleven kinds of change | Done | Eight in the full check. Gateway, related domains and blacklist by hand on the live site example.com, with an altered earlier state |
| Start and Stop checked afterwards, short message only | Done | Full check, also with Stop in the middle of a check |
| Setting for all details in CSV and Excel | Done | Full check |
| Ideas from GitHub projects | Done | Second look before an alert, offline check, varied check times, clocks and counters ignored, expiry warnings, registry asked once a day |
| EPDRIV removed | Done | No code, page or data of it is left |

## Your capture, detection and local viewing request

| Request | State | Proof or limit |
|---|---|---|
| Maximum details from a website, safely and efficiently | Done | Details page of each capture; hostile page tried, nothing reached the network outside the filter |
| Better confusion matrix | Done | Page model tested on 7,428 later pages: "likely" finds 56% of phishing pages with 0.6% false alarms; the old rules 20% with 20%. Phishing only |
| Open the website locally, no outbound access, closed after viewing | Done | Full check. Whole screen, one X. Outside addresses are refused by the rules of the browser, not by a network cut |

## Your infrastructure correlation request

| Item | State | Evidence |
|---|---|---|
| Link a database: type, port, local or cloud, all details | Done | PostgreSQL, MariaDB, MongoDB and SQLite tried with real servers. SQL Server and Oracle: only the failure messages tried, no real server |
| Errors with a one-line solution | Done | More than 20 kinds of wrong details tried by hand, 7 in the full check |
| Test connection with row counts | Done | Full check |
| Earlier records linked to cases | Done | Full check, with `demo/samples/previous_records.db` |
| Reference websites with switches | Done | The 8 keyless ones answered live, crt.sh only in some tries. The 7 with a key were tried only with stored example answers |
| New website detected by itself | Done, with limits | rapiddns.io, anubisdb.com, bgp.he.net, subdomain.center and a RIPEstat address were found; ipinfo.io, abuseipdb.com and dnsdumpster.com were not |
| The nine kinds of connection | Done | Full check; certificates of outside websites and registrant search had no real match to show |

## Your confidence, retry and officer decision request

| Item | State | Evidence |
|---|---|---|
| Confidence with weights on every connection, red flag, category and source | Done | Full check. The weights are starting values, not measured |
| Retries, 3 by default, editable per step | Done | Full check for the rule and website capture. Reference websites, databases, feeds, domain lookup and AI model tried with a simulated network |
| Classification is only a recommendation; accept, modify, reject, further examination, benign, remarks, evidence, each red flag | Done | Full check |
| Confidence on links between sources | Done | Looked at in the browser with the practice case |
| Settings in one place | Done | Seven pages under Settings, looked at on a wide screen and at phone width |

## Draw.io diagram

| No. | Item | State | Proof or limit |
|---|---|---|---|
| 1 | DATE_TIME_ID folder with DATA, SCREENSHOTS, FILES, COLLECTIONS | Done | Full check |
| 2 | Excel and CSV; SQL, MySQL, MongoDB with settings | Done | PostgreSQL, MariaDB and MongoDB servers tested by hand; MySQL itself was not |
| 3 | Magic bytes, extension, malware, hashing | Partly | Built-in checks work; no antivirus engine was available, so ClamAV scanning is untested |
| 4 | Local or cloud model | Partly | Local tested with a small model that judged poorly; cloud not tested, no key |
| 5 | Validator raises an error | Done | Full check |
| 6 | Rules first, model second, remark if nothing is found | Done | Full check |
| 7 | JSON storage | Done | Full check |
| 8 | Correlation | Partly | `correlation.txt` is empty, so the method is our choice: `CORRELATION_RESEARCH.md` |
| 9 | Web capture with IP hopper | Partly | Capture works. Hopping rotates over proxy routes you enter; none are included |
| 10 | Screenshot, addresses, time, status, redirects, SHA-256, text, forms | Done | Full check |
| 11 | All ten failure types | Done | Full check |
| 12 | Setup button | Partly | Works on Linux; Windows and macOS not tested |
| 13 | Unlabelled cylinder and empty ellipse | Partly | No meaning given; the cylinder was read as the local database |
| Image | Case control, disposable browser VM, vault, offline review | Partly | Everything except the VM: it is a sandboxed throwaway browser process |

## Requirement PDF

| Item | State | Proof or limit |
|---|---|---|
| (a) NCRP import | Done | Sample file made by us; a real NCRP export may need other column names |
| (b) Indicators | Done | URL, domain, Instagram, Telegram, phone, UPI, account checked; Facebook, WhatsApp and e-mail have rules |
| (c) Comparison with the local database | Done | Four statuses in the full check, Under Monitoring in the demo; Previously Actioned has rules only |
| (d) Capture and failures | Done | Full check |
| (e) Domain intelligence | Partly | Tested on invented records and simple live lookups; history is only what this app has seen |
| (f) Blacklists | Partly | Practice list used; OpenPhish and URLhaus are listed but off |
| (g) Payment modes and 16 flags | Done | Shows where each mode was seen. Gateways compared with the RBI list of 23.12.2026. Who really holds a UPI ID or account needs the bank |
| (h) Payment score | Done | Full check |
| (i) Red flags in four groups | Done | 45 flags |
| (j) Count, criteria, percentage, weighted score, level, reasons | Done | Method, weights and levels can be changed and tried first. Weights are starting values |
| Public complaint page, English and Tamil, text and voice | Done (demonstration) | Voice tested with one real Tamil sample and computer voices, not with real callers |
| (k) 21 website types | Partly | 12 inputs, 18 harmful types and Benign and Undetermined recommended automatically; "Other" is chosen by a person. Types tested on pages written by us; accuracy on public pages in NOTES.txt, chapter 5 |
| (k) Learning from officer corrections | Done | tests/check_types.py and full check. Not yet tried with real officers' decisions |
| (l) Human verification | Done | Full check |
| (m) Infrastructure links | Done | Full check |
| (n) Payment evidence and QR | Done | Full check |
| (o) Section 79(3)(b) notice, only after approval | Done | PDF, DOCX, TXT, ZIP. Full check, and one notice made in the browser. Legal wording needs review by your legal officer |
| (p) Monitoring, alerts, CSV and Excel | Done | All 11 kinds have their own checkbox; see the monitoring part above. It works only while the app runs |
| 24 expected output fields | Done | Checked for all 12 websites |
| Passive, access control, human decision first | Done | Full check |

## Request 19, 23.12.2026

| Item | State | Proof or limit |
|---|---|---|
| Website runner with pictures and followed links | Done | Full check; one real website: 34 of 39 linked pages, 412 files. The first try ran out of time on the 2 GB test computer |
| Open website locally | Done | Whole screen, one X. Outside addresses are refused by the rules of the browser |
| Host names and open ports | Partly | Host names tried on a real domain. Real open ports could not be proven: the network of the test computer answers for every port |
| One-click AI | Partly | Complete on Linux with the smallest model. Windows, macOS and graphics cards not tried |
| 14 more reference websites, second web archive, more replacements | Done | Each answered once, except crt.name (daily quota used up). Terms of use not checked |
| Zoom | Done | No sideways scrolling at 390, 480, 720, 1000, 1440 and 2560 px |
