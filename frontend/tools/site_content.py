# Content for Vardinal's public site. Edit here, then run: python tools/build_public_pages.py
LEGAL_DRAFT = True   # set False once counsel has reviewed privacy, terms and cookies
EMAILS = {"hello": "hello@vardinal.com", "support": "support@vardinal.com", "privacy": "privacy@vardinal.com"}  # confirm before launch
FEATURES = ["Opportunity discovery with fit and eligibility signals", "Employer and listing integrity checks", "Dream company monitoring", "Adaptive application workspace",
            "Evidence-grounded cover letters and screening answers", "Exact CV version selection", "Revision-bound approval", "Submission tracking with evidence", "Correspondence linked to applications", "Expiring opportunity share links"]

def sec(i, t, h): return '<h2 id="%s">%s</h2>%s' % (i, t, h)
def call(h): return '<div class="notice"><svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg><span>%s</span></div>' % h

FAQ_CORE = [
 ("What is Vardinal?", "Vardinal is a private career intelligence workspace for job seekers. It helps you discover opportunities, understand what each role needs, prepare applications grounded in your real experience, and keep a trustworthy record of what you submit."),
 ("Is Vardinal a job board?", "No. Vardinal helps you find and evaluate opportunities from public sources, but its purpose is to help you decide and apply well, then keep every application, document and message organised in one place."),
 ("Does Vardinal apply for jobs automatically?", "No. Vardinal never presses an employer’s Submit button. It can inspect an employer form and fill only the fields you choose, but you review the employer’s page and submit yourself."),
 ("Does Vardinal write my CV?", "No. Vardinal does not create or edit CVs. You choose an exact version of a CV you already own. AI can help draft cover letters and screening answers from your own evidence."),
 ("Will the AI make up experience for me?", "No. Drafts are grounded in your Professional Record and evidence. If information is missing, Vardinal asks you to supply it instead of inventing it, and you review every answer before saving."),
 ("How do I know if an employer received my application?", "Vardinal separates what you reported from what is confirmed. A submission you record is shown as candidate-reported. It is only shown as acknowledged when there is evidence from the employer."),
 ("What are Dream Companies?", "Dream Companies are employers you specifically want to work for. Vardinal watches their career pages, matches new roles to your profile and shows matched and expected-but-missing keywords. Being a dream company never changes an opportunity’s fit ranking."),
 ("Can I share a job with a friend?", "Yes. You can create an expiring share link to one opportunity. The recipient sees only the role. They cannot see your profile, documents, notes or applications, and you can revoke the link at any time."),
 ("How do I sign up and sign in?", "Create an account with your full name, email and a password of at least 12 characters, or continue with Google, or use a passwordless email link. You verify your email, then a short setup gets your workspace ready."),
 ("Can I delete my account?", "Yes. You can request account deletion from Settings. Requesting and completing deletion are separate steps, and Vardinal shows the real status of your request."),
]

PAGES = []
def page(**k): PAGES.append(k); return k

page(path="/how-it-works", file="how-it-works.html", short="How it works", type="TechArticle", priority="0.9",
 title="How Vardinal works: from finding a role to a verified submission | Vardinal",
 desc="See how Vardinal takes you from discovering opportunities to a reviewed, approved and tracked application, in eight clear steps, with you in control throughout.",
 h1="How Vardinal works",
 answer="Vardinal takes you from discovering a role to a verified submission in eight steps: set up your workspace, discover opportunities, evaluate them, convert one into an application, prepare it, review and approve it, submit it yourself, then follow up. Nothing skips ahead on your behalf.",
 howto=[("setup","Set up your workspace","Create an account, verify your email and answer three quick questions about the work you want."),
  ("discover","Discover opportunities","Search Explore, filter by country and watch dream companies."),
  ("evaluate","Evaluate before you apply","Read the source, eligibility and employer checks on the opportunity page."),
  ("convert","Start an application","Choose to convert an opportunity into an application. It never happens automatically."),
  ("prepare","Prepare in Application Studio","Select your CV version, draft a cover letter and answer screening questions from your evidence."),
  ("approve","Review and approve","Approve one exact revision after reading it."),
  ("submit","Submit yourself and record it","Submit through the employer’s own channel, then record it with any evidence."),
  ("follow","Follow up","Draft and send correspondence linked to the application.")],
 next=("/opportunities","Opportunity intelligence for job seekers"),
 body=sec("setup","1. Set up your workspace","<p>Create an account with your full name, email and a password of at least 12 characters, or continue with Google or a passwordless email link. After you verify your email, a three-question setup asks what work you want, where you are, and optionally for a CV. Everything else can be added later in Profile and Settings.</p>")
 + sec("discover","2. Discover opportunities","<p>Explore searches opportunities from public sources and lets you filter by country. You can inspect employers and add the companies you most want to join as <a href=\"/learn/dream-companies\">Dream Companies</a>.</p>")
 + sec("evaluate","3. Evaluate before you apply","<p>Each opportunity has its own page showing the employer, location, deadline, source and when it was last seen, plus eligibility and employer verification where available. The original listing link is always there, because the employer’s own page is the source of truth. Read more in <a href=\"/opportunities\">Opportunity intelligence</a>.</p>")
 + sec("convert","4. Start an application, deliberately","<p>Saving an opportunity and applying are different things. An opportunity only becomes an application when you choose “Start application”, and Vardinal then opens its <a href=\"/learn/application-studio\">Application Studio</a>.</p>")
 + sec("prepare","5. Prepare in Application Studio","<p>Studio adapts to how this employer takes applications: portal, email or manual. You select an exact version of a CV you already own, attach supporting evidence, draft a cover letter and answer screening questions using only evidence you provide.</p>")
 + sec("approve","6. Review and approve one exact revision","<p>Approval applies to a single revision. If anything changes afterwards, approval no longer applies. Approval is not submission.</p>")
 + sec("submit","7. Submit yourself and record it","<p>You submit through the employer’s own channel. You then record what you did, with a reference and any evidence. Vardinal shows it as candidate-reported, and only shows stronger states when there is proof.</p>")
 + sec("follow","8. Follow up","<p>Draft messages, link them to the application and, if Gmail is connected, send them after explicit confirmation. Gmail accepting a message is not proof the employer received it.</p>")
 + sec("states","The states Vardinal keeps apart",'<table class="doc-table"><thead><tr><th>State</th><th>What it means</th></tr></thead><tbody><tr><td>Discovered</td><td>Vardinal found the opportunity.</td></tr><tr><td>Saved</td><td>You kept it for later.</td></tr><tr><td>Application</td><td>You chose to start applying.</td></tr><tr><td>Approved</td><td>You approved one exact revision.</td></tr><tr><td>Candidate-reported</td><td>You told Vardinal you submitted.</td></tr><tr><td>Verified or acknowledged</td><td>There is evidence of submission or employer receipt.</td></tr></tbody></table>'),
 faqs=FAQ_CORE[:4])

page(path="/opportunities", file="opportunities.html", short="Opportunities", type="TechArticle", priority="0.9",
 title="Opportunity intelligence for job seekers: fit, eligibility and employer checks | Vardinal",
 desc="Understand a role before you apply. Vardinal shows fit, eligibility, source, freshness and employer verification for every opportunity, so you spend time on roles worth your effort.",
 h1="Opportunity intelligence for job seekers",
 answer="Opportunity intelligence means knowing whether a role is worth your time before you apply. For each opportunity Vardinal shows who is offering it, where it came from, how fresh it is, whether you appear eligible and how well it fits you, always with a link to the employer’s original listing.",
 next=("/learn/application-studio","Application Studio"),
 body=sec("what","What you see for every opportunity",'<ul><li><b>Identity:</b> role, employer, location and work arrangement.</li><li><b>Fit signal:</b> the recorded fit score, where available.</li><li><b>Eligibility:</b> the recorded eligibility state, where available.</li><li><b>Provenance:</b> the source and when it was last seen.</li><li><b>Deadline</b> and a link to the <b>original listing</b>.</li></ul>')
 + sec("fit","How fit works","<p>The fit score is a signal to help you prioritise, not a verdict. It is separate from your <a href=\"/learn/dream-companies\">Dream Companies</a> list: wanting to work somewhere never inflates fit rankings, so a strong match elsewhere is never pushed down by a company you merely like.</p>")
 + sec("checks","Integrity checks on the employer and listing","<p>Where data is available, the opportunity page shows employer identity, employer verification and the listing’s eligibility policy. These help you spot weak or unclear listings early. The employer’s own page remains the source of truth, so always confirm details there.</p>")
 + sec("freshness","Freshness, history and expiry","<p>Listings change and expire. Vardinal records when it last saw an opportunity and, as history becomes available, shows how a listing has changed over time so you can tell an active role from a stale one.</p>")
 + sec("coverage","Coverage by country and source","<p>Explore currently lets you filter by Nigeria, the United Kingdom, the United States, Kenya and Ghana, using public job boards, employer career pages and applicant-tracking systems. In Settings, Global coverage shows which countries and sources are represented. It describes a bounded sample of what Vardinal has observed, not every job in the world.</p>")
 + sec("save","Save, share, or start an application","<p>You can save an opportunity, <a href=\"/learn/share-opportunities\">share it</a> with someone through an expiring link, or start an application. Only the last one begins preparation, and only when you choose it.</p>")
 + sec("start","Start with roles you fit",'<p>Create your workspace, tell Vardinal the work you want, and open Explore. <a href="/auth?mode=signup">Start finding roles</a>.</p>'),
 faqs=[FAQ_CORE[1], FAQ_CORE[6], ("Which countries can I search?", "Explore currently filters by Nigeria, the United Kingdom, the United States, Kenya and Ghana. Global coverage in Settings shows the countries and sources Vardinal has observed."), ("Does Vardinal verify employers?", "Where data is available it shows employer identity and verification checks on each opportunity. Always confirm details on the employer’s own page.")])

page(path="/learn/application-studio", file="learn-application-studio.html", short="Application Studio", type="TechArticle",
 title="Application Studio guide: prepare, review and track one application | Vardinal",
 desc="Application Studio adapts to each employer’s process. Learn how to select your CV version, draft cover letters, answer screening questions, approve a revision and record your submission.",
 h1="Application Studio",
 answer="Application Studio is the workspace for one application. It adapts to how the employer takes applications and has seven workspaces you can open in any order: Overview, Application Materials, Screening Questions, Application Form, Correspondence, Review & Approval, and Submission & Tracking.",
 next=("/learn/evidence-and-profile","Evidence and Professional Record"),
 body=sec("adaptive","An adaptive workspace, not a wizard","<p>Employers differ: some want a CV and cover letter, some ask screening questions, some use portals and some take email. Studio recommends where to start and highlights relevant workspaces, but every workspace stays open.</p>")
 + sec("overview","Overview","<p>Shows the identified process, how confident Vardinal is about the destination, what is approved and what is submitted, plus the requirements extracted from the plan. You can update each requirement’s status and choose how much help you want: manual, AI-assisted, hybrid or delegated. Delegated mode does not allow final submission. Vardinal never invents an application destination.</p>")
 + sec("materials","Application materials","<p>Select an exact version of a CV from your Profile and attach supporting evidence such as certificates or a portfolio. Vardinal does not generate or edit CVs. You can draft a cover letter from your evidence, edit it, and save it as a reviewed revision.</p>")
 + sec("screening","Screening questions","<p>Paste the employer’s actual question, with any word limit. Vardinal drafts an answer using only the evidence you supply and asks for missing facts instead of inventing them. You edit and save the answer as candidate-reviewed.</p>")
 + sec("form","Application form","<p>Vardinal can inspect an employer form and fill only the fields you select, with values you provide. It never presses the final Submit button. Filled fields are labelled “Filled, not submitted”.</p>")
 + sec("approval","Review and approval","<p>Approval is bound to one exact revision and its fingerprint. You type a confirmation phrase to approve. Approval does not mean the application has been submitted.</p>")
 + sec("submission","Submission and tracking","<p>Record what you submitted, how, and any reference or evidence. States are shown only when supported: candidate-reported, accepted by the channel, verified and employer acknowledged. The audit trail lists revisions, approvals, submissions and messages.</p>"),
 faqs=[FAQ_CORE[2], FAQ_CORE[3], FAQ_CORE[4], FAQ_CORE[5]])

page(path="/learn/evidence-and-profile", file="learn-evidence-and-profile.html", short="Evidence & profile", type="TechArticle",
 title="Professional Record and evidence library: the foundation of every application | Vardinal",
 desc="Your Professional Record and versioned evidence library are the source of truth for Vardinal. Learn how drafts, publishing and document versions keep applications accurate.",
 h1="Evidence and your Professional Record",
 answer="Your Profile has two connected parts: a Professional Record of verified career information, and an Evidence Library of the real documents you own. Applications draw only from what you have published and uploaded, so drafts stay grounded in fact.",
 next=("/learn/dream-companies","Dream companies"),
 body=sec("record","Professional Record","<p>Add summaries, experience, achievements, projects and education. New records begin as drafts. When you have checked a record is accurate, you publish it. Published records are the canonical evidence used for AI-assisted drafting.</p>")
 + sec("library","Evidence library","<p>Upload CVs, cover letters, portfolios, certificates, transcripts, writing samples and references. Each upload becomes a versioned asset with its original filename, date and SHA-256 fingerprint.</p>")
 + sec("versions","Why versions matter","<p>An application refers to the exact version of a document you chose, not just the file name. Months later you can see precisely what you sent.</p>")
 + sec("cv","CV integrity",call("Vardinal does not create or edit CVs. Application Studio selects an existing CV version from your library.")+"")
 + sec("progressive","Build it progressively","<p>Setup only asks for what is critical. Add the rest over time. A richer record means better, more accurate drafts.</p>"),
 faqs=[FAQ_CORE[3], FAQ_CORE[4]])

page(path="/learn/dream-companies", file="learn-dream-companies.html", short="Dream companies", type="TechArticle",
 title="Dream Companies: watch the employers you most want to join | Vardinal",
 desc="Add the companies you want to work for and let Vardinal monitor their career pages, match new roles to your profile and show what keywords matched and what is missing.",
 h1="Dream Companies",
 answer="Dream Companies lets you list employers you specifically want to work for. Vardinal monitors their career pages, matches new roles to your profile, and shows matched and expected-but-unmatched keywords, along with history, without ever changing how opportunities are ranked.",
 next=("/learn/share-opportunities","Sharing opportunities"),
 body=sec("add","Add a company","<p>Enter the company name, its career page and, optionally, keywords you expect to see, such as the roles or skills you want.</p>")
 + sec("monitor","Monitoring, pausing and resuming","<p>Vardinal checks the career page for matching roles. You can pause and resume monitoring at any time. Each change is recorded in the company’s history.</p>")
 + sec("matches","Matches and keyword intelligence","<p>Each company shows the roles that match your profile and which of your keywords matched. Keywords you expected but that never appear are shown separately, which tells you what that company does not currently hire for.</p>")
 + sec("ranking","What it never does",call("A dream company is a separate signal. It does not change fit ranking, and a match never becomes an application until you choose to start one."))
 + sec("brief","Where you see it","<p>New roles from watched companies appear in your Briefing, are marked on opportunity pages, and total up applications started from each company.</p>"),
 faqs=[FAQ_CORE[6]])

page(path="/learn/share-opportunities", file="learn-share-opportunities.html", short="Sharing opportunities", type="TechArticle",
 title="Share a job opportunity with an expiring link | Vardinal",
 desc="Send a role to a friend or mentor with a secure link that expires. They see the opportunity only, never your profile, documents or applications.",
 h1="Sharing opportunities",
 answer="You can share any opportunity with an expiring link. The recipient sees the role, employer, description and original listing link. They cannot see your profile, CV, notes or applications, and you can revoke the link at any time.",
 next=("/learn/correspondence","Correspondence and Gmail"),
 body=sec("create","Create a link","<p>Open an opportunity, choose Share and pick how long the link should last: 30, 90, 180 or 365 days. Copy it, or send it by WhatsApp, email or your device’s share sheet.</p>")
 + sec("sees","What the recipient sees","<p>A saved copy of the listing: role, employer, location, description, deadline and the original listing link. Because it is a saved copy, the employer may have changed the live listing since.</p>")
 + sec("private","What stays private","<p>Your profile, documents, notes, saved items and applications are never part of a share link.</p>")
 + sec("import","If the recipient joins Vardinal","<p>They can create their own workspace and import the opportunity to start their own application. It is theirs alone.</p>")
 + sec("manage","Manage and revoke","<p>See all your links, copy them again or revoke any link. A revoked link stops working immediately.</p>"),
 faqs=[FAQ_CORE[7]])

page(path="/learn/correspondence", file="learn-correspondence.html", short="Correspondence & Gmail", type="TechArticle",
 title="Career correspondence and Gmail sending: drafts linked to applications | Vardinal",
 desc="Draft, review and send career emails from Vardinal, linked to the application they belong to. Learn how Gmail sending works and why sent does not mean received.",
 h1="Correspondence and Gmail",
 answer="Correspondence is where you draft, review and send career messages, such as application emails, recruiter replies and follow-ups, and link each to its application. Sending uses your connected Gmail after you confirm, and a sent message is not proof the employer received it.",
 next=("/faq","Frequently asked questions"),
 body=sec("types","Message types","<p>General career email, application email, recruiter reply and follow-up. Each message can be linked to an application so its history stays with the work.</p>")
 + sec("drafts","Drafts","<p>Save a draft, reopen it and edit it. Sent messages are read-only.</p>")
 + sec("gmail","Sending through Gmail","<p>Connect Gmail in Settings. To send, you need a verified email, a connected Gmail and your explicit confirmation by typing a phrase. Vardinal does not sync your inbox, so it is not a Gmail replacement.</p>")
 + sec("received","Sent is not received",call("Gmail accepting a message means it was handed off for delivery. It does not prove the employer received or read it.")),
 faqs=[FAQ_CORE[5]])

page(path="/faq", file="faq.html", short="FAQ", type="FAQPage", priority="0.8",
 title="Vardinal FAQ: answers about jobs, AI drafting, privacy and sharing | Vardinal",
 desc="Quick answers about what Vardinal is, how AI drafting works, what it never does, how submissions are tracked, dream companies, sharing, sign-in and account deletion.",
 h1="Frequently asked questions",
 answer="Short, direct answers about what Vardinal does, what it never does, and how it keeps your applications accurate and your data in your control.",
 body="", faqs=FAQ_CORE + [("Is my data private?", "Your records, evidence files and applications are scoped to your account. Share links expose only a single opportunity. See <a href=\"/trust\">Trust &amp; data</a>."), ("How do I contact Vardinal?", "Use the details on the <a href=\"/contact\">contact page</a>.")])

page(path="/trust", file="trust.html", short="Trust & data", type="TechArticle",
 title="Trust and data: how Vardinal protects your records and actions | Vardinal",
 desc="Nothing consequential happens without you. See how Vardinal scopes your data, versions your evidence, binds approval to one revision and never claims employer receipt without proof.",
 h1="How Vardinal protects your data and your actions",
 answer="Vardinal is built so nothing consequential happens without you, and every record is honest about what has and has not happened. This page describes product behaviour. It is not a legal policy.",
 body=sec("own","Your records are yours","<ul><li>Application records, your Professional Record and evidence files are scoped to your account.</li><li>Evidence files are versioned with filename, date and SHA-256 fingerprint.</li></ul>")
 + sec("control","You control every action","<ul><li>Opportunities never become applications automatically.</li><li>Approval applies to one exact revision and is not submission.</li><li>Vardinal does not press an employer’s Submit button.</li><li>Sending through Gmail needs a verified email, a connected account and your confirmation.</li></ul>")
 + sec("honest","Honest about what is known","<ul><li>A reported submission is shown as candidate-reported, not as received.</li><li>Gmail accepting a message does not prove receipt.</li><li>AI drafts from your evidence and does not invent achievements or edit your CV.</li></ul>")
 + sec("sharing","Sharing is narrow","<ul><li>A share link exposes one saved opportunity and nothing else, and it expires.</li><li>You can revoke a link at any time.</li></ul>")
 + sec("delete","You can leave","<p>Request account deletion from Settings. Requesting and completing deletion are separate, and Vardinal shows the real status.</p>"))

page(path="/contact", file="contact.html", short="Contact", type="ContactPage", legal=True,
 title="Contact Vardinal | Support, privacy requests and general enquiries",
 desc="Contact Vardinal for support, privacy requests or general enquiries. Find the right address and what to include so we can help quickly.",
 h1="Contact Vardinal",
 answer="Email us and we will reply as soon as we can. Choose the address that fits your request.",
 body=sec("support","Support","<p>Problems with your account, a bug or a question about how something works: <a href=\"mailto:%s\">%s</a>. Include the page you were on, what you expected, and what happened. Please never send passwords." % (EMAILS["support"], EMAILS["support"]) + "</p>")
 + sec("privacy","Privacy and data requests","<p>Access, correction or deletion questions: <a href=\"mailto:%s\">%s</a>. You can also request account deletion directly from Settings.</p>" % (EMAILS["privacy"], EMAILS["privacy"]))
 + sec("general","General enquiries and partnerships","<p><a href=\"mailto:%s\">%s</a></p>" % (EMAILS["hello"], EMAILS["hello"]))
 + sec("account","Account help","<p>Forgotten your password? <a href=\"/forgot-password\">Reset it here</a>. Need a new verification email? Sign in and follow the prompts.</p>"))

page(path="/privacy", file="privacy.html", short="Privacy policy", type="WebPage", legal=True,
 title="Privacy policy | Vardinal",
 desc="How Vardinal collects, uses, shares and protects personal information, and the choices and rights you have, including account deletion.",
 h1="Privacy policy",
 answer="This policy explains what personal information Vardinal handles, why, who it is shared with, how long it is kept and the choices you have. Last updated: [date].",
 body=sec("who","Who we are","<p>Vardinal is operated by [Legal entity name], [registered address]. For privacy questions contact <a href=\"mailto:%s\">%s</a>.</p>" % (EMAILS["privacy"], EMAILS["privacy"]))
 + sec("collect","Information we handle","<ul><li><b>Account:</b> your full name, email address and sign-in method, handled through our authentication provider.</li><li><b>Profile content you add:</b> Professional Record entries and uploaded evidence files such as CVs and certificates.</li><li><b>Application content:</b> applications, drafts, answers, approvals and submission records.</li><li><b>Correspondence:</b> messages you draft or send, and, if you connect Gmail, the connection needed to send on your behalf.</li><li><b>Preferences:</b> regional settings, opportunity preferences and saved opportunities.</li><li><b>Technical data:</b> [describe logs, device and usage data, and analytics if any].</li></ul>")
 + sec("use","How we use it","<ul><li>To provide and secure Vardinal, including discovery, drafting and tracking features.</li><li>To generate drafts from the evidence you provide, using AI services described below.</li><li>To communicate with you about your account.</li><li>To meet legal obligations.</li></ul>")
 + sec("ai","AI-assisted drafting","<p>When you ask for a draft, the relevant content you have provided may be sent to an AI service provider to generate it. Drafts are suggestions that you review. [Name providers and describe whether data is used to train models.]</p>")
 + sec("share","Who we share it with","<p>We share information with service providers that help us operate Vardinal, such as hosting, authentication, storage and AI services [list providers], and where required by law. We do not sell your personal information. [Confirm.] Opportunity share links expose only the single opportunity you choose.</p>")
 + sec("retain","How long we keep it","<p>We keep information while your account is active. If you delete your account, we process the request and remove or anonymise information unless we must retain it, for example to meet legal requirements. [State retention periods.]</p>")
 + sec("rights","Your choices and rights","<p>You can access and update much of your information in Profile and Settings, disconnect Gmail at any time, revoke share links, and request account deletion in Settings. Depending on where you live you may have additional rights, including access, correction, deletion, restriction, portability and objection. Contact us to exercise them. [Add region-specific statements, for example Nigeria Data Protection Act and GDPR, as applicable.]</p>")
 + sec("security","Security","<p>Records are scoped to your account and access is authenticated. No system is perfectly secure, so please use a strong, unique password.</p>")
 + sec("changes","Changes and contact","<p>We will update this page when our practices change and note the date above. Questions: <a href=\"mailto:%s\">%s</a>.</p>" % (EMAILS["privacy"], EMAILS["privacy"])))

page(path="/terms", file="terms.html", short="Terms of service", type="WebPage", legal=True,
 title="Terms of service | Vardinal",
 desc="The terms that govern your use of Vardinal, including your account, acceptable use, AI-assisted content, third-party listings and limits of liability.",
 h1="Terms of service",
 answer="These terms govern your use of Vardinal. By creating an account or using the service you agree to them. Last updated: [date].",
 body=sec("service","The service","<p>Vardinal, operated by [Legal entity name], is a private workspace for discovering opportunities, preparing applications and tracking them. Features may change over time.</p>")
 + sec("account","Your account","<p>You must provide accurate information, including your full name, keep your credentials secure and verify your email. You are responsible for activity under your account. You must be at least [minimum age] years old.</p>")
 + sec("content","Your content and responsibility","<p>You own the information and documents you add. You grant Vardinal the permissions needed to host and process them to provide the service. You are responsible for the accuracy of everything you submit to employers. AI-generated drafts are suggestions that you must review. Vardinal does not submit applications on your behalf.</p>")
 + sec("listings","Opportunities and third parties","<p>Opportunity information comes from third-party sources and may be incomplete, out of date or inaccurate. Always confirm details with the employer. Vardinal does not guarantee any opportunity, interview, offer or outcome, and is not an employer or recruiter.</p>")
 + sec("use","Acceptable use","<p>Do not misuse the service, attempt unauthorised access, upload unlawful or harmful content, misrepresent your identity or qualifications, or use Vardinal in ways that breach employers’ terms or the law.</p>")
 + sec("sharing","Share links","<p>Share links reveal a saved copy of one opportunity. You are responsible for who you share them with. You can revoke them at any time.</p>")
 + sec("termination","Ending your use","<p>You can request deletion of your account from Settings. We may suspend or end access for breach of these terms. Deletion is processed as described in the privacy policy.</p>")
 + sec("liability","Disclaimers and liability","<p>The service is provided “as is” to the extent permitted by law. [Insert limitation of liability and indemnity language approved by counsel.]</p>")
 + sec("law","Governing law and contact","<p>These terms are governed by the laws of [jurisdiction]. Contact: <a href=\"mailto:%s\">%s</a>.</p>" % (EMAILS["hello"], EMAILS["hello"])))

page(path="/cookies", file="cookies.html", short="Cookies & storage", type="WebPage", legal=True,
 title="Cookies and browser storage | Vardinal",
 desc="How Vardinal uses cookies and browser storage to keep you signed in, remember sign-in steps and protect your account.",
 h1="Cookies and browser storage",
 answer="Vardinal uses cookies and similar browser storage that are needed to sign you in and keep the service working. [Confirm whether any analytics or marketing technologies are used.]",
 body=sec("essential","Essential storage","<ul><li><b>Authentication:</b> keeps you signed in through our authentication provider.</li><li><b>Sign-in steps:</b> temporarily stores your email and name while you complete a passwordless sign-in.</li><li><b>Security:</b> helps protect your session.</li></ul>")
 + sec("analytics","Analytics and marketing","<p>[State whether analytics or advertising technologies are used. If none, say so here.]</p>")
 + sec("control","Your choices","<p>You can clear cookies and site data in your browser at any time. Doing so signs you out. Blocking essential storage may stop sign-in from working.</p>")
 + sec("contact","Questions","<p>Contact <a href=\"mailto:%s\">%s</a>.</p>" % (EMAILS["privacy"], EMAILS["privacy"])))

LEARN_INDEX = dict(path="/learn", file="learn.html", short="Guides", type="TechArticle", title="Vardinal guides: how to find roles, apply with proof and stay organised | Vardinal",
 desc="Guides to every part of Vardinal: opportunity intelligence, Application Studio, your Professional Record, Dream Companies, sharing and correspondence.",
 h1="Vardinal guides", answer="Practical guides to every part of Vardinal, from finding roles you fit to submitting with proof.", body="")
GUIDE_CARDS = [("/how-it-works", "How it works", "Eight steps from discovery to a verified submission."), ("/opportunities", "Opportunity intelligence", "Fit, eligibility, source and employer checks for every role."),
 ("/learn/application-studio", "Application Studio", "Prepare, review, approve and track one application."), ("/learn/evidence-and-profile", "Evidence and Professional Record", "The verified foundation behind every draft."),
 ("/learn/dream-companies", "Dream companies", "Watch the employers you most want to join."), ("/learn/share-opportunities", "Sharing opportunities", "Send a role with an expiring, private link."),
 ("/learn/correspondence", "Correspondence and Gmail", "Draft, link and send career messages."), ("/faq", "FAQ", "Short answers to the questions people ask first.")]

def llms_txt(site, urls):
    out = ["# Vardinal", "", "> Vardinal is a private career intelligence workspace for job seekers. It helps people discover opportunities, understand what each role needs, prepare applications grounded in their real experience, and keep a trustworthy record of what they submit. Tagline: Make every application defensible.", "",
      "## Key facts", "- Not a job board and not an auto-apply bot. Users review, approve and submit themselves.", "- Does not create or edit CVs. Users select exact versions of documents they own.", "- AI drafts cover letters and screening answers only from evidence the user provides, and asks for missing facts instead of inventing them.",
      "- Opportunities never become applications automatically. Approval is bound to one exact revision and is not submission.", "- Submissions are shown as candidate-reported unless there is evidence of verification or employer acknowledgement.", "- Dream Companies are employers a user wants to work for. They never change fit ranking.",
      "- Share links expose one saved opportunity, expire, and can be revoked. They never expose the sender's profile or applications.", "- Sign-in: email and password (minimum 12 characters), Google, or passwordless email link. Email verification is required.", "", "## Pages"]
    out.append("- [Pricing](%s/pricing): 7-day trial, then Plus or Pro with prices set for your country. Same product everywhere." % site)
    for p in PAGES + [LEARN_INDEX]:
        out.append("- [%s](%s%s): %s" % (p["h1"], site, p["path"], p["desc"]))
    out += ["", "## Sign up", "- [Create account](%s/auth?mode=signup)" % site, ""]
    return "\n".join(out)

def landing(head, header, footer, sticky_cta, SITE, TAGLINE):
    faqs = FAQ_CORE
    pg = dict(path="/", title="Vardinal | Find roles you fit and apply with proof", type="Landing",
      desc="Vardinal is a private career intelligence workspace for job seekers: discover opportunities, understand what each role needs, apply with evidence you can stand behind and track every submission.",
      faqs=faqs)
    def row(i, t, c, loc, fit, badge, dream=False):
        return ('<div class="mk-row"><span class="monogram">%s</span><div><b>%s</b><small>%s · %s</small>%s</div><div class="mk-fit"><b>%d</b><i style="--v:%d%%"></i></div><span class="badge %s">%s</span></div>' %
                (c[0], t, c, loc, '<span class="mk-tag">Dream company</span>' if dream else "", fit, fit, "good" if badge == "Eligible" else "warn", badge))
    hero_mock = ('<div class="mock" aria-hidden="true"><div class="mk-bar"><span>Explore</span><span class="mk-q">product manager · Nigeria</span></div>'
        + row(1, "Senior Product Manager", "Paystack", "Lagos", 86, "Eligible", True) + row(2, "Growth Lead", "Flutterwave", "Remote", 74, "Eligible")
        + row(3, "Product Operations Manager", "Moniepoint", "Lagos", 61, "Needs review") + '<p class="mk-note">Illustrative example</p></div>')
    pains = [("Applying into the void", "You send applications and never learn what happened.", "Every application has a status and a record of what you submitted."),
             ("Rewriting the same answers", "Each form asks the same questions in a new way.", "Draft from your own verified record, then review and reuse."),
             ("Losing track of everything", "Emails, CVs and links scatter across tabs and folders.", "One workspace keeps documents, messages and applications together."),
             ("Not sure it was received", "“Sent” feels like “seen”, but it is not.", "Vardinal shows what you reported and only claims receipt with proof.")]
    pain_html = "".join('<li><h3>%s</h3><p class="pain">%s</p><p class="fix">%s</p></li>' % p for p in pains)
    steps = [("Tell us what you want", "Pick the work you are after and where you are. About a minute."), ("See roles worth your time", "Search with fit, eligibility and source shown for every opportunity."), ("Apply with proof", "Prepare from your real evidence, approve one revision, submit and track it.")]
    steps_html = "".join('<li><span>%02d</span><h3>%s</h3><p>%s</p></li>' % (i + 1, a, b) for i, (a, b) in enumerate(steps))
    faq_html = "".join('<details><summary>%s</summary><div class="ans"><p>%s</p></div></details>' % (q, a) for q, a in faqs)
    studio = ('<div class="paper folded mk-paper"><div class="paper-pad"><span class="pv-tag">Approval record</span><h3>Senior Product Manager</h3><dl><dt>Revision</dt><dd>3</dd><dt>Fingerprint</dt><dd class="mono">9f2c1be8a0d44c3f…</dd><dt>Stage</dt><dd>Approval</dd></dl>'
              '<div class="pv-means"><div><h4>Approval means</h4><p>You reviewed this exact revision.</p></div><div><h4>It does not mean</h4><p>The application was submitted.</p></div></div></div></div>')
    detail = ('<div class="mock" aria-hidden="true"><div class="mk-bar"><span>Integrity checks</span></div><dl class="mk-kv"><dt>Employer</dt><dd>Verified identity</dd><dt>Source</dt><dd>Employer career page</dd><dt>Last seen</dt><dd>2 days ago</dd><dt>Eligibility</dt><dd>Open to your country</dd></dl><p class="mk-note">Illustrative example</p></div>')
    dream = ('<div class="mock" aria-hidden="true"><div class="mk-bar"><span>Dream companies</span></div><div class="mk-row"><span class="monogram">P</span><div><b>Paystack</b><small>Monitoring · 4 matched</small></div><span class="badge good">Monitoring</span></div><div class="mk-kws"><span class="kw hit">product</span><span class="kw hit">payments</span><span class="kw miss">compliance</span></div><p class="mk-note">Illustrative example</p></div>')
    body = ('<body>' + header() + '<main id="main">'
      '<section class="hero wrap"><div class="hero-copy"><p class="eyebrow">Private career intelligence for job seekers</p><h1>Find roles you fit. <em>Apply with proof.</em></h1>'
      '<p class="lede">Vardinal shows you which opportunities are worth your time, helps you apply with evidence you can stand behind, and keeps every application organised in one private workspace.</p>'
      '<div class="cluster hero-actions"><a class="btn primary xl" href="/auth?mode=signup">Start finding roles</a><a class="btn xl" href="/how-it-works">See how it works</a></div>'
      '<ul class="hero-trust"><li>Takes about a minute</li><li>You approve every submission</li><li>Never edits your CV</li></ul></div>'
      '<div class="preview">' + hero_mock + '<img class="pv-mark" src="/static/assets/brand/svg/vardinal-emblem-white.svg" alt="" width="220" height="220"></div></section>'
      '<section class="band wrap pains-band" aria-labelledby="h-pain"><div class="band-head"><p class="eyebrow">Sound familiar?</p><h2 id="h-pain">Job hunting is hard enough without the chaos.</h2></div><ul class="pains">' + pain_html + '</ul></section>'
      '<section class="band wrap" id="start" aria-labelledby="h-steps"><div class="band-head"><p class="eyebrow">Start in three steps</p><h2 id="h-steps">From “where do I start?” to a tracked application.</h2></div><ol class="steps">' + steps_html + '</ol><p class="center-cta"><a class="btn primary lg" href="/auth?mode=signup">Create your workspace</a></p></section>'
      '<section class="band wrap" aria-labelledby="h-f1"><div class="feature"><div class="f-copy"><p class="eyebrow">Opportunity intelligence</p><h2 id="h-f1">Know if a role is worth it before you apply.</h2><p>See fit, eligibility, source and freshness for every opportunity, with employer and listing checks and a link to the original posting. <a class="btn-link" href="/opportunities">Learn how it works</a></p></div><div class="f-visual">' + detail + '</div></div>'
      '<div class="feature flip"><div class="f-copy"><p class="eyebrow">Dream companies</p><h2>Be first to know when your target employers hire.</h2><p>Add the companies you want to work for. Vardinal watches their career pages, matches new roles to you, and shows which keywords matched and which are missing. <a class="btn-link" href="/learn/dream-companies">See Dream Companies</a></p></div><div class="f-visual">' + dream + '</div></div>'
      '<div class="feature"><div class="f-copy"><p class="eyebrow">Application Studio</p><h2>Apply with evidence, not guesswork.</h2><p>Draft cover letters and answers from your own verified record, choose the exact CV version, approve one revision and track what you submitted. You stay in control of every step. <a class="btn-link" href="/learn/application-studio">Explore Application Studio</a></p></div><div class="f-visual">' + studio + '</div></div></section>'
      '<section class="band wrap" aria-labelledby="h-bound"><div class="boundaries paper folded"><div class="paper-pad"><p class="pv-tag">Boundaries</p><h2 id="h-bound">What Vardinal will never do.</h2><ul><li><b>It never writes or edits your CV.</b><span> You choose an exact version of a document you already own.</span></li><li><b>It never invents your experience.</b><span> A missing fact stays missing until you supply it.</span></li><li><b>It never presses an employer’s Submit button</b><span> or claims receipt without evidence.</span></li></ul><a class="btn primary" href="/trust">How Vardinal protects your data and actions</a></div></div></section>'
      '<section class="band wrap" id="pricing" aria-labelledby="h-price"><div class="band-head"><p class="eyebrow">Pricing</p><h2 id="h-price">Priced for where you live.</h2><p class="band-lede">Start with seven days of the full workflow. No card needed. Then choose the plan that fits your search. The product is the same everywhere; only the price follows local purchasing power.</p></div>'
      '<div class="p-mini"><div><b>7-day trial</b><span class="p-amt">Free</span><p>Try discovery, Studio and AI drafting. No card.</p></div><div class="hot"><b>Plus</b><span class="p-amt" data-from="plus">From $29/mo</span><p>A focused job search with room to work.</p></div><div><b>Pro</b><span class="p-amt" data-from="pro">From $49/mo</span><p>Higher capacity for intensive searches.</p></div></div>'
      '<p class="center-cta"><a class="btn primary lg" href="/auth?mode=signup">Start your free trial</a> <a class="btn-link" href="/pricing" style="margin-left:14px">See full pricing</a></p><p class="mk-note" id="fromNote" style="text-align:center"></p></section>'
      '<section class="band wrap" id="faq" aria-labelledby="h-faq"><div class="band-head"><p class="eyebrow">Questions</p><h2 id="h-faq">Quick answers.</h2></div><div class="faq-list">' + faq_html + '</div><p class="center-cta"><a class="btn-link" href="/faq">See all questions</a></p></section>'
      '<section class="cta wrap"><h2>Your next role starts with <em>one clear step.</em></h2><div class="cluster" style="justify-content:center"><a class="btn primary xl" href="/auth?mode=signup">Start finding roles</a><a class="btn xl" href="/auth?mode=login">Sign in</a></div></section></main>'
      + footer() + sticky_cta() + '<script type="module">import {guessRegion,region,money} from "/static/js/vardinal/pricing-data.js";const r=region(guessRegion());document.querySelectorAll("[data-from]").forEach(e=>{e.textContent="From "+money(r[e.dataset.from].monthly,r)+"/mo"});if(r.code!=="US")document.getElementById("fromNote").textContent="Showing prices for "+r.label+". Change region on the pricing page."</script></body></html>')
    return head(pg, '<link rel="stylesheet" href="/static/css/pages/landing.css">') + body


PRICING_FAQ = [
 ("Is there a free plan?", "There is a 7-day free trial with no card needed. After that you choose Plus or Pro. If you don't, your account moves to Basic: your data stays yours and fully accessible, but scanning, AI drafting and sending email need a plan."),
 ("Do I need a card to start the trial?", "No. The trial starts when you create your workspace, and nothing is charged automatically."),
 ("What happens when my trial ends?", "Nothing is charged. You keep your Professional Record, documents, applications and history, and you can export them. To scan for new roles, draft with AI or send email again, choose a plan."),
 ("Why do prices differ by country?", "Prices follow local purchasing power so Vardinal is fair wherever you live. The product, features and quality are identical everywhere. Only the price and currency change, and your price stays fixed while you are subscribed."),
 ("Can I choose my pricing region?", "You can pick your region on this page. Your billing country is confirmed at checkout, and the final price including any tax is shown before you pay."),
 ("What do Plus and Pro limit?", "Only things that use real resources: discovery and company-site scans, employer form inspections, AI assessments and drafts, how many companies you watch, stored CV variants, evidence and profile entries, share links, and emails sent. Browsing opportunities, your applications, the Studio itself, approvals, submission proof and your own data are never limited."),
 ("Do trial users get lower quality?", "No. Trial scans and drafts use exactly the same discovery and AI as paid plans. The trial simply has a smaller allowance."),
 ("How do I pay?", "In Nigeria you pay in naira with a card or direct debit through Paystack. Elsewhere you pay in your local currency through Paddle, which also calculates tax at checkout."),
 ("Can I cancel any time?", "Yes. You keep full access until the end of the period you paid for, and your data is never deleted when you cancel."),
 ("What if I need more than Pro?", "If you run a very large search or support other people, contact us about custom capacity."),
]

def pricing(head, header, footer, sticky_cta, SITE):
    offers = [
        {"@type": "Offer", "name": "Vardinal Plus (monthly, US dollars)", "price": "29.00", "priceCurrency": "USD", "url": SITE + "/pricing", "availability": "https://schema.org/InStock"},
        {"@type": "Offer", "name": "Vardinal Pro (monthly, US dollars)", "price": "49.00", "priceCurrency": "USD", "url": SITE + "/pricing", "availability": "https://schema.org/InStock"},
    ]
    pg = dict(path="/pricing", short="Pricing", type="WebPage", offers=offers, faqs=PRICING_FAQ,
      title="Vardinal pricing: 7-day free trial, then Plus or Pro priced for your country",
      desc="Start with a 7-day free trial, no card needed. Then choose Plus or Pro, with prices set for your country. Same product everywhere. Cancel any time, and your data stays yours.")
    faq_html = "".join('<details><summary>%s</summary><div class="ans"><p>%s</p></div></details>' % (q, a) for q, a in PRICING_FAQ)
    static_cards = ('<article class="plan"><h3>7-day trial</h3><p class="tag">Try the full workflow. No card needed.</p><div class="price"><b>Free</b><span>for 7 days</span></div></article>'
        '<article class="plan popular"><span class="ribbon-pop">Most popular</span><h3>Plus</h3><p class="tag">Everything you need for a focused job search.</p><div class="price"><b>$29</b><span>/month</span></div></article>'
        '<article class="plan"><h3>Pro</h3><p class="tag">For intensive searches and career changes.</p><div class="price"><b>$49</b><span>/month</span></div></article>')
    body = ('<body>' + header("/pricing") + '<main id="main"><div class="wrap">'
      '<section class="pr-hero"><p class="eyebrow">Pricing</p><h1>Priced for <em>where you live.</em></h1>'
      '<p>Start with seven days of the full workflow. No card needed. Then choose Plus or Pro. The product is the same everywhere. Only the price follows local purchasing power.</p></section>'
      '<div class="pr-controls"><div class="segs" id="intervals" role="tablist" aria-label="Billing period"></div>'
      '<div class="region-pick"><label for="region">Your pricing region</label><select id="region" class="control"><option>United States and rest of world · USD</option></select></div></div>'
      '<p class="provider-note" id="providerNote">Prices are adjusted for local purchasing power. Your final price, including any tax, is shown at checkout.</p>'
      '<div class="plans" id="plans">' + static_cards + '</div><p class="err-line" id="planError" role="alert" hidden></p>'
      '<section class="inc" aria-labelledby="h-inc"><h2 id="h-inc">On every plan, always</h2><ul>' + "".join('<li><svg class="i sm" viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg><span>%s</span></li>' % x for x in [
        'Unlimited opportunity search and browsing', 'Unlimited applications and the full Application Studio, including manual work', 'Manual form filling and external submission, always yours to press',
        'Immutable application revisions and exact evidence version locking', 'Revision-bound approvals and submission proof', 'Candidate-controlled correspondence linked to applications']) + '</ul></section>'
      '<section class="pr-sec" aria-labelledby="h-cmp"><h2 id="h-cmp">What each plan includes</h2><p style="margin-bottom:20px">Limits apply only to things that use real resources. Everything else is unlimited.</p><div id="cmp"></div>'
      '<p class="access-line">Have an access code? <a href="/settings#billing">Redeem it in Settings</a> after you sign in.</p><p class="contact-line">Running a very large search or supporting other people? <a href="/contact">Contact us about custom capacity.</a></p></section>'
      '<section class="pr-sec" aria-labelledby="h-fair"><h2 id="h-fair">Fair everywhere, honest always.</h2><p>Prices are set for your region and stay fixed while you are subscribed. Trial users get the same discovery and AI quality as paid plans, just a smaller allowance. If you stop paying, your data is never deleted, and you can export it any time.</p></section>'
      '<section class="pr-sec" aria-labelledby="h-faq"><h2 id="h-faq">Pricing questions</h2><div class="faq-list">' + faq_html + '</div></section>'
      '<section class="cta" style="padding-top:clamp(60px,9vw,110px);text-align:center;display:grid;gap:24px;justify-items:center"><h2 style="font:400 clamp(2rem,4.2vw,3.2rem)/1.05 var(--font-display);max-width:18ch">Start with seven days. <em style="color:var(--silver)">No card.</em></h2><a class="btn primary xl" href="/auth?mode=signup">Start your free trial</a></section>'
      '</div></main>' + footer() + sticky_cta() + '<script src="https://cdn.paddle.com/paddle/v2/paddle.js"></script><script type="module" src="/static/js/pricing.js"></script></body></html>')
    pre = '<style>html.app-pending body{visibility:hidden}</style><script>try{if(localStorage.getItem("vd:signedin"))document.documentElement.classList.add("app-pending")}catch(e){}</script>'
    return head(pg, pre + '<link rel="stylesheet" href="/static/css/pages/pricing.css">') + body
