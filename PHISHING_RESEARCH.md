# Phishing detection research notes

## What the research supports

- [PhishIntention (USENIX Security 2022)](https://www.usenix.org/conference/usenixsecurity22/presentation/liu-ruofan) separates brand intent from credential-taking intent and checks both before raising a phishing alert. It also explores page interaction to find login screens behind a landing page. Its [public implementation](https://github.com/lindsey98/PhishIntention) uses a larger vision and browser-interaction stack than this small local app.
- [PhishLLM (USENIX Security 2024)](https://www.usenix.org/conference/usenixsecurity24/presentation/liu-ruofan) uses language models for brand and credential intent, then validates inferred domains with search results to control hallucinations. A local language model alone cannot verify that a brand-domain relationship is real.
- [KnowPhish (USENIX Security 2024)](https://www.usenix.org/conference/usenixsecurity24/presentation/li-yuexin) shows the coverage problem with hand-maintained brand lists and proposes a 20,000-brand multimodal knowledge base. CyberPatrol's smaller local list is explainable and fast, but it can miss brands that have not been added.
- [Towards Web Phishing Detection: Limitations and Mitigation](https://arxiv.org/abs/2204.00985) documents evasion through legitimate hosting, client-side scripts, and content that appears only after interaction. A static capture can miss those cases.

## Changes applied here

CyberPatrol now treats the brand and the credential form as separate pieces of evidence. On captured login pages it checks the visible page text and form labels as well as the title, metadata, logo hints, and OCR. A brand-mismatched credential form is a high-risk finding. A login form that posts credentials to an unrelated, untrusted site is a Medium-risk finding; same-site destinations and recognised official sign-in domains are not raised by this check. Credential evidence is required, so a logo or brand mention alone does not become a phishing verdict.

The local page classifier remains a supporting signal: `likely` and `unclear` contribute differently, and the model cannot erase a strong brand-plus-credential finding. The optional local language model classifies the broader complaint; it does not establish that a domain belongs to a brand. This keeps the decision reproducible when the model is slow, uncertain, or unavailable.

The broader site graph already links shared identifiers, private infrastructure, referrals, and human-reviewed cases. Shared IP addresses and nameservers stay weak because unrelated sites often use the same provider. Page similarity is supporting evidence because common templates can look alike.

## Limits

The tested saved Twitter/X lookalike is now High risk. That is a targeted regression case, not proof of general accuracy. Brand coverage is incomplete, and a page that hides its login form until a click, uses a CAPTCHA, or changes content after capture may need a Full browser capture or human review. The model's held-out PhreshPhish scores are dataset metrics, not live-web performance guarantees.

## How the app adapts

The engine learns from an officer's recorded review, including the selected category and flag decisions. It does not use its own unreviewed predictions as training labels. This keeps a false prediction from teaching the system to repeat itself; officers can inspect, disable, or reset learned lessons in the learning settings.
