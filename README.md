# CYBER PATROL

Reads NCRP complaints, visits the websites named in them, scores the red flags and writes a hashed ZIP, PDF and TXT for each case or complaint. Everything runs on your own computer.

The full manual is `web/manual.pdf`, in the app under MANUAL. The page ABOUT explains how results are made.

## Start

**Windows 10 and 11**: double-click `install.bat`. It installs into this folder's `.venv`, then opens the setup wizard. If Python is missing, the script offers to install it with `winget`; without `winget`, install Python 3.10 or newer and run `install.bat` again. Later, double-click `start.bat`.

**Linux and macOS**: run `./install.sh`, then `./start.sh`. The same setup wizard opens. Without a screen it uses text mode; `./install.sh --text --yes` accepts the defaults. On Ubuntu, install `python3-tk` for the windowed wizard.

Setup needs an internet connection to install the browser and the selected optional readers. It installs packages into this project and does not need administrator access after Python is installed.

**First sign-in**: the first app open asks you to create an administrator account and choose its password. There is no shared or built-in administrator password. Practice mode adds the `analyst` and `viewer` accounts with password `practice-only`; use those accounts only with the invented practice data.

## Check one website

On the home page enter the address and press CHECK. The app makes a case and runs every step.

## Where things are

The menu is on the left and folds to icons. RECORDS holds complaints and cases; the original files of a case are in its tab **Files**. INVESTIGATION holds network, families, flagged, monitoring and blacklists. CTRL K searches everything. Press a row to open it in a window with an X at the top right. The moon or sun in the top bar switches between light and dark.

## Automate all

1. Open **Automate** and choose or drop the daily NCRP file (Excel or CSV). With `--demo`, **Use the practice file** loads invented complaints.
2. The app reads the file at once and shows what it found: complaints, websites, phone numbers, UPI IDs, bank accounts.
3. Enter a name for the case if you want one; left empty, the name comes from the file. Press **Automate all**. Every step runs and every result file is written. Download the ZIP; **Verify hashes and signature** checks it again.

A complaint number exists only once. If a file holds numbers that are already in the app, only the new complaints are added.

An existing case is run again from its own **Run** tab.

## Interruptions

Cancel, a lost or changed network, a closed browser window, a power cut and a full disk are handled; the table is in the manual, "Stopping, network and power". `python tests/check_interrupt.py` tries them. Start with an empty app: close it, then `python run.py --clear`.

## Import complaints

**Automate**, **Complaint file**: choose an Excel or CSV file with the columns Number, Date, Category, What was reported, or enter one complaint by hand. The app shows what is new and what is already there before it stores anything. A complaint entered by hand is checked at once. **Back up** saves all complaints as Excel with the same columns; that file can be imported again. It holds the text of the complaints, not screenshots or evidence. How the records fit together: `docs/ARCHITECTURE.md`.

## One case or one complaint

1. Open the case. The **Run** tab runs that case, with a choice of steps and result files under **Options**.
2. Under **Complaints**, open one complaint and press **Automate** (after a stop: **Continue**). Its files leave out the other complainants' data.
3. Under **Websites**, open a website, mark each red flag, choose a decision and save.
4. Dangerous websites wait under **Flagged**: see below.

When a run ends, its results also appear as boxes on the page. Each box has a screenshot, the risk, the main findings and all 24 fields.

## Network

**Network** shows how complaints hang together, over all cases. It builds itself: every imported complaint, spreadsheet row, captured page and analysed website becomes a point within seconds, and joins the points it shares something with.

- A new complaint that meets an earlier one gets a red ring, stands on top of **New complaints with a link** and is counted in the menu. The complaint's own page lists what it shares with whom.
- Click a point for its details. **Show connections** adds its neighbours, **Find way to** shows the chain between two points, with file and row for every step.
- Full lines are strong (phone, UPI ID, account, website, wallet, certificate). Dashed lines are weak (same IP address, nameserver, person's name, similar story) and never join groups.
- Official and very common websites, helplines and the complainant's own details do not link. **Set aside** takes out any other point that links wrongly.

A link is a lead, not proof. The weights are set under Confidence. Speed on a small 2 GB computer: 10,000 complaints built in 40 s in the background, one new complaint in under 1 s.

## Families

**Network**, **Families of websites**, puts websites together that share a payment account, a contact, a certificate, wording or page structure, over all cases. Open a row to see:

- why the websites belong together, with the shared value;
- the 40 names the family is likeliest to use next. **Look up the names** asks the public name service which of them exist; the websites are not opened. **Check website** captures one. **Watch the names** repeats the look-up every 6 hours and shows a number in the menu when a name appears.

A registered name is a lead, not proof: it may belong to somebody else.

Below the list: which hosting companies, registrars and payment providers to write to first, and how much of the open harm each letter reaches (risk x complaints).

Keyboard: J and K move through rows, ENTER opens one, / searches.

## Flagged websites and notices

Each run moves websites with high or critical risk to **Flagged**. Analysts can also open **Prepare a notice** from any website, including a benign or low-risk result. Choose **Other — officer's independent finding** to enter the officer's own facts; the local AI can format that text, which remains editable and requires human review. Fill in the officer and recipient, choose PDF, DOCX, TXT or ZIP, and approve. No notice is written before approval. The app never sends a notice; the authorised officer signs it.

## Captured websites and the offline copy

Open a case, **Captures**, then one website. The page shows pictures of the main page, of its linked pages on the same website and of the page a phone gets. Pictures, forms, claims and contacts have one line each. **Technical details** are buttons that open one window with the redirects, analytics and chat accounts, software, other servers contacted, hidden text, script behaviour, headers, cookies and fingerprints.

The capture only reads. It sends no form and downloads no app file; it notes the link of such files.

**Bot checks.** Many checks test the browser and then open the page without a click; the capture waits up to 25 seconds for that. If the check stays, the capture is marked CAPTCHA and has the button **Open window**: a visible browser opens on the computer that runs the app, an officer answers the check, and the capture goes on by itself. The app never answers a check by itself and does not disguise itself. A website that refuses the connection (403, 429) needs another route, see Setup.
 Opening linked pages means more visits to the website, which its owner can see.

**Website copy** shows every saved page and the files (HTML, CSS, pictures, fonts) in a window like a code editor: tree on the left, content on the right. **Saved files** and **Links not opened** open in the same window. **Download website** gives them as one ZIP: unpack it and open `index.html`, no internet is needed. Scripts and forms are switched off in it. Links to other websites are listed, and an officer decides which of them to capture.

**Open website locally** shows the saved website itself on the whole screen, with one X to close it (Esc works too). The pages come from `app/clone.py` without the scripts of the website. They run in a sandboxed frame without an origin, under content rules that allow only files of this copy, so the browser refuses every outside address (`app/fullsite.py`). This wall is the same on Linux, Windows and macOS and is kept by the officer's browser; there is no separate browser process. One small script of the app closes pop-ups of the website and passes on Esc. Each opening has a secret address that ends when it is closed, at sign-out, or after two hours.

## Open one website

**Automate**, **One website**: enter an address, choose to check the risk or only to open and save it, and the number of pages (10 to 80). The app opens the website in its locked browser, photographs its pages, follows the links on them and keeps an offline copy. Pictures and steps appear while it works. **Links followed** lists every link with the page it stands on.

**Open website locally** then opens the saved website, see above.

## Hosts and ports

A website has the tab **Hosts and ports**: host names from certificate logs and passive DNS, which of them still answer, open ports and earlier pages from two web archives. Ports are checked with Nmap when it is installed, otherwise with ordinary connections. The check starts only when an officer presses the button and is written to the log. Addresses of delivery networks are not asked.

## Connections and infrastructure

**Linked databases** (**Settings, Connections**, administrator): choose SQLite, MySQL or MariaDB, PostgreSQL (Supabase, Neon, RDS), MongoDB (Atlas), SQL Server or Oracle, then local or cloud, host, port, user, password and encryption. A connection address can be pasted instead. **Test connection** lists every table with its row count. A failure shows the reason and a one-line solution. Then choose a table; the app suggests what each column holds. It only reads, at most 200,000 rows per table, copies the chosen columns and reads them again once a day.

**Own lookup** (always on) needs no reference website: registration from the registry itself (RDAP, then WHOIS on port 43), DNS, reverse names, the certificate of the server and common subdomains. rdap.org is asked only when the registry does not answer. The list of registries is in `app/defaults/rdap.json`. History (earlier addresses, expired certificates) can only come from an archive, so the reference websites stay as an addition.

**Reference websites**: those without a key are on from the start and can be switched off, among them crt.sh, Cert Spotter, Subdomain Center, THC, RIPEstat and ipwho.is. Their answers are on the page of each website under **Domain and server**. A website that is on is told the domain, public IP address, nameserver or public registrant, never anything from a complaint. Limits are kept and answers are stored for seven days. VirusTotal does not allow its free key for business workflows; ask them for Premium.

**Adding a website**: enter its address. The app looks for an API description, API examples, a search form or a usual pattern, tries each with a known and an invented name, and shows a real answer before you add it. Websites with a robot check or without any lookup address cannot be added; then paste the address of a result page.

The **Infrastructure** tab of a case shows related domains, common hosting, IP history, clusters, shared nameservers, certificates, registration patterns, payment identifiers, redirects and references, with the earlier records that match. A run has the step "Ask the reference websites". Links known only from there do not change the risk score.

Passwords and keys are kept in `data/keys/connections.json`, readable only by the account that runs the app, and not encrypted.

## Live monitoring

- **Automate all** or a whole-case run puts its websites on the **Live monitoring** list, except harmless ones. After a single complaint the app asks "Add to monitoring?" below the results.
- Each website has **Monitor** or **Stop**, **Export** and **View**. Under **View**, tick what to monitor and set the interval.
- After Start or Stop the app reads the real state back. Stop also ends a check that is running.
- A difference is looked at a second time before it becomes an alert. If this computer is offline, no alert is raised.
- **Export settings** adds IP address, hosting, SSL, payment details, text differences and hashes to each change in CSV and Excel.
- Monitoring never changes the analysis or your decision, and it only works while the app is running.

To see it with practice data, open **Live monitoring**, press **Change the practice websites**, open lotus-trade.test and press **Check now**.

## Check the files yourself

In the folder with the files: `sha256sum -c SHA256SUMS.txt`. On Windows: `Get-FileHash -Algorithm SHA256 <file>` and compare. `SHA256SUMS.txt.sig` is an Ed25519 signature over the list and `signing.pub` is the public key.
A signature only proves who made the files if the receiver got the public key by another route.

## Scoring

Each website gets two figures, because they answer two questions:

- **Red-flag percentage**: red flags found, divided by the criteria that could be checked. Criteria that could not be checked are not counted as clean.
- **Weighted risk score, 0 to 100**: how strong the evidence is. Each flag adds weight x confidence x severity. Flags about the same fact form a family; the second counts half, the third a quarter. Score = 100 x (1 - e^(-points / 45)).

Levels: Medium from 20, High from 45, Critical from 70. Some flags set a lowest level. If an officer decides that a website is genuine, the level becomes Low and the figures stay visible.

Developer settings, Rules, changes the method (three to choose from), weights, levels, lowest levels and actions. "Try without saving" shows which websites would change and how well the result agrees with officers' decisions. The weights are starting values, not measured ones. The score ranks websites; it is not a probability.

Gateways are compared with the RBI list of authorised payment aggregators, read on 23.12.2026. Update it on the Rules page. A gateway that is not in the list "requires verification"; it is not called illegal.

## Public complaint page

`/portal.html` needs no sign-in. A complaint is written or spoken in English or Tamil. Speech is written down on this computer, the citizen corrects the text, and registration gives a ticket number and starts the analysis. The original recording, the machine's text and the approved text are all kept. Officers see the tickets under Complaints; an administrator switches the page on or off there with one button.

Speech needs the optional last step of Setup (about 250 MB). Spoken website addresses are often misheard, so the page asks for the address in writing.

This is a demonstration. A real public service also needs HTTPS, a CAPTCHA or mobile check, a privacy notice and a limit at the web server.

A citizen must tick the consent. With the ticket number they can ask for a copy, correction, deletion or withdrawal; the requests appear under Complaints.

## Legal pages

`/legal.html`, English and Tamil. Enter the office address and the grievance officer in Settings, Office. Open points before going live: `COMPLIANCE.md`.

## Confidence and decisions

- Nothing is taken as certain. A connection between two domains is worth the weight of its kind times the reliability of its source. Several findings support each other: 1 - (1 - a)(1 - b), at most 99%.
- **Developer settings, Confidence** holds all weights, reliabilities and limits. They are starting values from published advice, not measured on your cases. Connections change at once, scores with the next run.
- **Links between sources** (tab Links): the weight of the identifier times how surely it was read in the second-best source, because both readings must be right.
- The AI model is one more opinion. By default it counts 30%. It can support or weaken the category; alone it can only suggest one with low confidence.
- The classification is a recommendation. An analyst accepts, modifies or rejects it, or marks it as "Requires Further Examination" or "Benign/False Positive", with remarks and supporting evidence, and confirms or rejects each red flag. A confirmed flag counts in full, a rejected one counts nothing. If the analysis changes later, the decision must be made again.

## Website type

One of 21 types is recommended for each website. Twelve inputs are asked: complaint narrative, address, content, keywords, page structure, forms, payment, domain age, infrastructure, lists, similar websites, earlier decisions. Each gives points for or against "harmful" and for each type, and each has a ceiling, so many words of one kind never count as many proofs.

- Under **Websites**, open a website. **How the type was found** shows the points of each input; open an input to see its signs.
- If no type is certain enough, the result is "Suspicious website, category undetermined" with the closest types. "Other cyber-fraud" is only chosen by a person.
- If the page could not be read and the risk is low, the result is "Not judged, the page could not be read". Open the website later or look at it yourself. A blacklist entry or strong signs keep the warning.
- "Benign" without a whitelist entry only means that no firm sign was found on a page that could be read.
- Missing information (no registration date, not on a list) never counts for or against a website.

### Learning from your decisions

- When you correct a result, the signs that led to it lose points, in proportion to their share of the mistake. The type you chose gains. The page shows at once what changed.
- If you reject a result without naming another type, the rejected type loses points here and on similar pages.
- Decide genuine websites too. If only frauds are corrected, the engine becomes more suspicious of genuine ones.
- One correction changes little; several from separate websites change more. Websites of one operator count together less. A blacklist entry keeps at least three quarters of its weight.
- A website you decided on keeps your decision until its page changes clearly or a blacklist entry is added.
- **Developer settings, Learning** lists every lesson with officer and date. An administrator can switch off a single lesson, or all learning; the engine then works as if it had never happened.
- From 8 decisions on, the learned values are tested on decisions they have not seen. If they do worse than the usual values, they are not used.
- Other websites get the new result when they are analysed again.

How it works, with sources and measured results: `NOTES.txt`.

### How often it is right

On 127 public scam pages it had never seen, with only the address and the page text known, it named a type for 67%, and 71% of those were right. The right type was among the first two in 76%. Most wrong names were mix-ups of cryptocurrency and fake investment. Treat the type as a proposal and check it.

## Retries

**Developer settings, Retries**: how often a failed step is tried again (usual: 3) and the first waiting time, which doubles each time. A wrong password, a refused key, a reached limit and a missing page (404) are not tried again.

## Excel files

Title lines above the headings, merged headings, missing headings, spelling mistakes in headings, Tamil or Hindi headings, several sheets, hidden sheets, links behind words, dates as numbers and wrong file extensions are handled. What the app had to assume is written on the page of the file. Accepted: xlsx, xlsm without macros, xls, ods, csv, tsv. Not accepted: files with a password or with macros.

## Models

"Rules only" needs no model. **Settings, AI model, Set up AI** looks at the hardware, installs a model that fits, links it and tests it. Or run Ollama or any server with an OpenAI-style address and press **Search this computer** under **Settings, AI model**. It gets one unexplained cell or one complaint text at a time, and a value counts only if it stands there word for word. A model of 3 billion parameters or more is advised. A cloud model needs https and a key; the key is kept in memory only and case text leaves your computer.

### Fine-tuning the local phishing-page signal

The small local page model reads the URL and saved HTML as text. Its result is one signal in the website risk score, not a final verdict. To fine-tune it from the pinned PhreshPhish sample:

```sh
.venv/bin/pip install -r requirements-training.txt
.venv/bin/python tools/train_page_model.py --promote
```

The run uses 8,000 training pages, 2,000 validation pages and 3,000 held-out pages. It fetches only the needed Parquet shards and checks the candidate before replacing the live weights. A failed quality gate leaves the current model in place and saves the candidate for inspection. The previous live model is backed up under `data/model_backups/`. PhreshPhish is CC BY 4.0 and its terms limit use to anti-phishing research.

Login-page checks also compare known brand signals with the final website address. The local brand reference list contains official domains; tenant names on shared hosts are checked for brand typos too. Titles, logo hints and OCR from login screens can identify the claimed brand. A captured login or sensitive-data form on a non-official brand domain raises the strongest warning. A brand mention without a credential form is supporting evidence, and an unknown brand is never treated as official by default.

The check also reads visible login text and form labels, and flags an untrusted off-site destination for a login form at Medium risk. Same-site posts and recognised official sign-in domains are excluded. See [the research notes](PHISHING_RESEARCH.md) for the evidence model and limits.

## Sandbox

Each page opens in a new Chromium process with its own sandbox and a throwaway profile, behind a proxy that refuses private, loopback and metadata addresses. This is not a virtual machine. For hostile sites, run the whole app inside a disposable VM.
On some Linux systems Setup finds that the browser sandbox is unavailable because user namespaces are restricted. That step is then shown as a warning and Setup still finishes everything else, but Full captures stay disabled until an administrator of that computer allows them. Setting `PATROL_NO_SANDBOX=1` overrides this; each capture then records that the sandbox was off. Do not use it for hostile sites. A browser that crashes while closing, after the page was read, is not counted as a failure: Setup believes the version Chromium prints only once a page has really been read.

**Quick browser.** Setup also installs Obscura 0.2.9 (Apache 2.0, SHA-256 checked, build without stealth). It is used for **Quick** captures and when Chromium hangs on a page; the second use can be switched off under Developer settings, Retries. It sits behind the same proxy and cannot send forms, but it has no sandbox like Chromium, and its pictures can differ from Chrome. Use **Full** for evidence.

## Several users

The app listens only on this computer. If you open it to a network with `--host`, put HTTPS in front of it.

## Test

`tests/check_flags.py` checks red flags that no practice website shows, `tests/check_complaints.py` that no complaint exists twice, `tests/check_types.py` the type engine, `tests/check_links.py` the linking engine, `tests/check_excel.py` 23 kinds of table files, `tests/check_extract.py` 126 hard spellings of websites, numbers and accounts.

`.venv/bin/python tests/check_all.py` (Windows: `.venv\Scripts\python tests\check_all.py`) runs every check on a temporary copy and writes `CHECKLIST_RESULTS.md`. It takes about 25 minutes.
