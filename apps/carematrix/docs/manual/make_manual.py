"""Build the CareMatrix user manual (one self-contained, printable HTML file) from the hospital's Word manual, brought up to the Velora edition.

Source: the .docx the hospital wrote for the Frappe version. Everything Frappe-specific (bench commands, ERPNext accounting set-up, a company) is replaced by how the
Velora app really works: VeloraERP finance as the only book of account, configurable roles and approvals, the hub, the reports and print formats, the scheduler.
Usage: python3 make_manual.py <manual.docx> <out.html>
"""
import base64, html, re, sys
import docx
from docx.oxml.ns import qn

sys.path.insert(0, "/home/claude/build/carematrix")
from carematrix import hub_config, posting_sources           # noqa: E402
from carematrix.capabilities import CAPABILITIES              # noqa: E402

SRC, OUT = sys.argv[1], sys.argv[2]
D = docx.Document(SRC)
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
esc = lambda s: html.escape(s, quote=False)

# ---------------------------------------------------------------- numbering: bullet or decimal
NUM = {}
try:
    numbering = D.part.numbering_part.element
    abstract = {a.get(W + "abstractNumId"): a for a in numbering.findall(W + "abstractNum")}
    for n in numbering.findall(W + "num"):
        a = abstract.get(n.find(W + "abstractNumId").get(W + "val"))
        lvl = a.find(W + "lvl") if a is not None else None
        fmt = lvl.find(W + "numFmt").get(W + "val") if lvl is not None else "bullet"
        NUM[n.get(W + "numId")] = "ol" if fmt not in ("bullet", "none") else "ul"
except Exception:
    pass


def para_kind(p):
    ppr = p.find(W + "pPr")
    if ppr is not None:
        npr = ppr.find(W + "numPr")
        if npr is not None and npr.find(W + "numId") is not None:
            return NUM.get(npr.find(W + "numId").get(W + "val"), "ul"), npr.find(W + "numId").get(W + "val")
    return None, None


def style_of(par):
    try:
        return par.style.name if par.style is not None else ""
    except Exception:
        return ""


# ---------------------------------------------------------------- inline
def runs_html(par):
    out = []
    for r in par.runs:
        t = r.text
        if not t:
            continue
        s = esc(t)
        col = r.font.color.rgb if r.font.color is not None and r.font.color.type is not None else None
        if r.bold and col is not None and str(col) not in ("000000", "111111", "222222", "333333", "auto"):
            s = f'<span class="ui">{s}</span>'
        elif r.bold:
            s = f"<strong>{s}</strong>"
        if r.italic:
            s = f"<em>{s}</em>"
        out.append(s)
    return "".join(out)


IMAGES = {}


def image_html(par):
    blips = par._p.findall(".//" + "{http://schemas.openxmlformats.org/drawingml/2006/main}blip")
    out = ""
    for b in blips:
        rid = b.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
        part = D.part.related_parts[rid]
        mime = part.content_type
        data = base64.b64encode(part.blob).decode()
        doc_pr = par._p.find(".//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}docPr")
        alt = (doc_pr.get("descr") if doc_pr is not None else "") or ""
        out += f'<img src="data:{mime};base64,{data}" alt="{esc(alt)}">'
    return out


# ---------------------------------------------------------------- blocks
class Ctx:
    chapter = None


def blocks_html(parent_el, in_cell=False):
    """Render the paragraphs and tables under parent_el (body or a table cell) to HTML."""
    out, open_list, open_id = [], None, None
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    for el in parent_el.iterchildren():
        tag = el.tag
        if tag == W + "p":
            par = Paragraph(el, D)
            kind, nid = para_kind(el)
            if kind:
                if open_list != kind or open_id != nid:
                    if open_list:
                        out.append(f"</{open_list}>")
                    out.append(f"<{kind}>")
                    open_list, open_id = kind, nid
                out.append(f"<li>{runs_html(par)}</li>")
                continue
            if open_list:
                out.append(f"</{open_list}>")
                open_list = open_id = None
            if el.findall(".//" + "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"):
                out.append(f'<figure>{image_html(par)}')
                out.append("@@FIGCAP@@")
                continue
            text = par.text.strip()
            if not text:
                continue
            sty = style_of(par)
            if sty.startswith("Heading 1"):
                out.append(f'<h1>{runs_html(par)}</h1>')
            elif sty.startswith("Heading 2"):
                out.append(f'<h2>{runs_html(par)}</h2>')
            elif sty.startswith("Heading 3"):
                out.append(f'<h3>{runs_html(par)}</h3>')
            elif re.match(r"^(CHAPTER \d+|APPENDIX [A-Z])$", text):
                out.append(f'@@CHAPTER {text}@@')
            elif re.match(r"^Figure \d+\.", text):
                cap = runs_html(par)
                for i in range(len(out) - 1, -1, -1):
                    if out[i] == "@@FIGCAP@@":
                        out[i] = f"<figcaption>{cap}</figcaption></figure>"
                        break
                else:
                    out.append(f'<p class="figcap">{cap}</p>')
            else:
                out.append(f"<p>{runs_html(par)}</p>")
        elif tag == W + "tbl":
            if open_list:
                out.append(f"</{open_list}>")
                open_list = open_id = None
            out.append(table_html(Table(el, D)))
    if open_list:
        out.append(f"</{open_list}>")
    return "\n".join(out).replace("@@FIGCAP@@", "</figure>")


CALLOUTS = {"TIP": "tip", "GOOD TO KNOW": "know", "SAFETY RULE": "safety", "IMPORTANT": "important", "COMMAND": "command", "WHAT THIS MANUAL COVERS": "covers"}


def table_html(t):
    rows = t.rows
    if len(rows) == 1 and len(rows[0].cells) == 1:
        cell = rows[0].cells[0]
        first = cell.paragraphs[0].text.strip().upper() if cell.paragraphs else ""
        if first in CALLOUTS:
            body = blocks_html(cell._tc, True)
            body = re.sub(r"^<p>.*?</p>\n?", "", body, count=1, flags=re.S)
            return f'<aside class="callout {CALLOUTS[first]}"><div class="callout-title">{esc(first.title() if first != "SAFETY RULE" else "Safety rule")}</div>{body}</aside>'
    head = [c.text.strip() for c in rows[0].cells]
    if head[:2] == ["Section", "What it covers"]:
        return hub_table()
    if head[:1] == ["Job"]:
        return jobs_table()
    out = ["<table>"]
    seen_head = False
    for i, row in enumerate(rows):
        cells, seen = [], set()
        for c in row.cells:
            if id(c._tc) in seen:
                continue
            seen.add(id(c._tc))
            cells.append(c)
        is_head = i == 0 and all((p.runs and all(r.bold for r in p.runs if r.text.strip())) for c in cells for p in c.paragraphs if p.text.strip())
        tag = "th" if is_head else "td"
        if is_head:
            out.append("<thead>")
        out.append("<tr>" + "".join(f"<{tag}>{cell_html(c)}</{tag}>" for c in cells) + "</tr>")
        if is_head:
            out.append("</thead><tbody>")
            seen_head = True
    out.append("</tbody></table>" if seen_head else "</table>")
    return "".join(out)


def cell_html(c):
    inner = blocks_html(c._tc, True)
    ps = re.findall(r"<p>(.*?)</p>", inner, flags=re.S)
    if len(ps) == 1 and inner.count("<") == ps[0].count("<") + 2 and "<ul>" not in inner and "<ol>" not in inner:
        return ps[0]
    return inner


# ---------------------------------------------------------------- generated tables (from the app itself, so the manual cannot drift from it)
def hub_table():
    rows = "".join(f"<tr><td><strong>{esc(s['title'])}</strong></td><td>{esc(s['description'])}</td></tr>" for s in hub_config.SECTIONS)
    return f'<table><thead><tr><th>Section</th><th>What it covers</th></tr></thead><tbody>{rows}</tbody></table>'


JOBS = [
    ("Emergency overdue flags", "Every minute", "Flags emergency patients who have waited past their category's target, or are overdue for reassessment."),
    ("Appointment reminders and unpaid holds", "Every hour", "Sends one reminder for upcoming appointments, and releases bookings whose deposit never arrived."),
    ("Patient age refresh", "Daily", "Keeps every patient's age current."),
    ("Stock expiry", "Daily", "Marks expired medicine batches so they cannot be dispensed."),
    ("Ward doses", "Daily", "Schedules the day's doses from verified medication orders."),
    ("Accommodation and interim bills", "Daily", "Adds bed days to admitted patients' bills; reminds billing when an interim bill is due or a deposit is running out."),
    ("Overdue invoices", "Daily", "Marks issued invoices that are past due and unpaid."),
    ("Held postings", "Daily", "Submits to VeloraERP any invoice, receipt or refund that was waiting for an approval there and has since been approved."),
    ("Policy expiry", "Daily", "Stops expired insurance policies being offered to billing."),
    ("HMO desk", "Daily", "Expires lapsed approvals, flags overdue emergency notifications, and warns when an approved stay is nearly used or exceeded."),
    ("Care plan reviews", "Daily", "Tasks the care coordinator when a review falls due."),
    ("Immunisation reminders", "Daily", "Flags overdue doses and sends one reminder for each dose due within a week."),
    ("Consent expiry", "Daily", "Marks consents that have passed their validity date."),
    ("Laboratory equipment status", "Daily", "Refreshes calibration and service status of laboratory equipment."),
]


def jobs_table():
    rows = "".join(f"<tr><td><strong>{esc(a)}</strong></td><td>{esc(b)}</td><td>{esc(c)}</td></tr>" for a, b, c in JOBS)
    return f'<table><thead><tr><th>Job</th><th>When</th><th>What it does</th></tr></thead><tbody>{rows}</tbody></table>'


# ---------------------------------------------------------------- walk the document
body = D.element.body
html_all = blocks_html(body)
# drop the cover and the contents of the Word file: start at the first chapter
start = html_all.index("@@CHAPTER CHAPTER 1@@")
cover_part = html_all[:start]
html_all = html_all[start:]

# chapters: "@@CHAPTER CHAPTER 1@@" then <h1>title</h1> then an italic lead paragraph
parts = re.split(r"@@CHAPTER ((?:CHAPTER \d+|APPENDIX [A-Z]))@@", html_all)
chapters = []
for i in range(1, len(parts), 2):
    label, content = parts[i], parts[i + 1]
    m = re.match(r"\s*<p>(.*?)</p>\s*", content, flags=re.S)           # the chapter title is a plain paragraph in this document, then an italic lead
    h1 = re.match(r"\s*<h1>(.*?)</h1>\s*", content, flags=re.S)
    if h1:
        title, content = re.sub("<.*?>", "", h1.group(1)), content[h1.end():]
    else:
        title, content = re.sub("<.*?>", "", m.group(1)), content[m.end():]
    lead = ""
    m2 = re.match(r"\s*<p><em>(.*?)</em></p>\s*", content, flags=re.S)
    if m2:
        lead, content = m2.group(1), content[m2.end():]
    chapters.append({"label": label.title() if label.startswith("CHAPTER") else label.title(), "title": title.strip(), "lead": lead, "html": content})

SRC_CHAPTERS = list(chapters)


# ---------------------------------------------------------------- the Velora edition: edits to the Word text
BYLABEL = {c["label"]: c for c in chapters}
def ch(n):
    return BYLABEL[n]
def rep(chapter, old, new, regex=False, count=1):
    c = ch(chapter)
    if regex:
        c["html"], n = re.subn(old, new, c["html"], count=count, flags=re.S)
    else:
        n = c["html"].count(old)
        c["html"] = c["html"].replace(old, new, count)
    assert n, (chapter, old[:80])

def callout(kind, title, body):
    return f'<aside class="callout {kind}"><div class="callout-title">{title}</div>{body}</aside>'

SRC_COUNT = len(chapters)
rep("Chapter 1", "fourteen areas of the hospital", "the areas of the hospital")
rep("Chapter 1", "fourteen hospital areas", "hospital areas")
rep("Chapter 2", r" from the menu, or go straight to the address ending <[^>]*>/app/carematrix-hub</[^>]*>\.", " from the menu.", regex=True)
rep("Chapter 2", "<h2>Everyday screen skills</h2>", callout("know", "Who may approve is your hospital's decision",
    "<p>Approvals (a large discount, a deposit waiver, an insurance override, an overbooked appointment, an HMO claim batch and others) are not fixed in the software. "
    "Your administrator chooses, in <strong>CareMatrix Settings</strong> under <strong>Roles &amp; Approvals</strong>, which roles may do each one. The roles named in this manual are the usual ones "
    "(the full list of approvals and the roles that normally hold them is in Appendix F). A person is never allowed to approve their own request.</p>") + "<h2>Everyday screen skills</h2>")
rep("Chapter 7", r'<span class="ui">Medication Stock</span> holds each batch.*?</ul>', ('<p>Medicine stock is kept in <span class="ui">VeloraERP inventory</span>: CareMatrix has no stock records of its own. Each medication is linked to an ERP <span class="ui">Inventory Item</span> (a stock item, normally batch-tracked). '
    'Receiving stock, transfers, counts, scrapping a batch, quarantining it (by moving it to a quarantine warehouse) and reordering are done in the ERP\'s own <span class="ui">Stock Entry</span>, <span class="ui">Batch</span>, <span class="ui">Warehouse</span> and <span class="ui">Material Request</span> forms, where the ERP\'s approvals apply.</p>'
    '<ul><li>When a pharmacist signs a dispensing, CareMatrix chooses the batches (<span class="ui">earliest expiry first</span>, never expired and never from a quarantine warehouse) and issues them as one ERP <span class="ui">Delivery Note</span> from the Pharmacy Warehouse set in Settings. The ERP posts the stock ledger and the cost of the medicines, and the same dispensing adds its charge to the bill: the invoice bills the medicine but never issues stock again, so nothing is entered or counted twice.</li>'
    '<li>A vaccination takes one dose from the batch recorded on the record, and is billed, the same way.</li>'
    '<li>Cancelling a dispensing or a vaccination cancels that Delivery Note and the stock goes back; a dispensing cannot be cancelled while its invoice stands, so cancel the invoice first.</li>'
    '<li>Low-stock and expiry lists come from the reorder level and the batch expiry dates held in the ERP.</li></ul>'), regex=True)
rep("Chapter 7", "<li>A daily job marks expired batches so they cannot be used.</li>", "", regex=False, count=0) if False else None
for _old, _new in [("If the batch is on your stock record, the dose is taken from it, so a recalled or expired batch cannot be used.", "If the batch is in ERP stock, the dose is taken from it and billed, so a recalled or expired batch cannot be used."),
                   ("Receive, quarantine and release stock; watch expiry and low-stock alerts.", "Keep ERP stock in order (receipts, transfers, a quarantine warehouse for recalled batches); watch the expiry and low-stock lists.")]:
    _hit = [c for c in chapters if _old in c.get("html", "")]
    assert _hit, _old[:60]
    _hit[0]["html"] = _hit[0]["html"].replace(_old, _new, 1)
rep("Chapter 3", "so that invoices can be raised.", "so that invoices can be raised in VeloraERP finance, the hospital's only book of account.")
rep("Chapter 11", "A payment entry is posted to the accounts", "A Receipt is posted in VeloraERP finance")
rep("Chapter 11", "CareMatrix does not yet have a separate credit-note screen. Correct an unpaid invoice by cancelling it.",
    "CareMatrix has no credit-note screen of its own, because the books belong to VeloraERP finance. Correct an unpaid invoice by cancelling it; a credit note for a paid or part-paid invoice is raised by the billing officer in VeloraERP finance (a Sales Return).")
rep("Chapter 11", "<h2>Taking payment</h2>", callout("know", "Where the money goes",
    "<p>CareMatrix keeps <strong>no ledger of its own</strong>. Every invoice, receipt and refund is a normal VeloraERP finance document (a Sales Invoice, a Receipt or a Payment), posted by VeloraERP's finance engine "
    "to the accounts your hospital chose in CareMatrix Settings. Whatever approval rule VeloraERP applies to those documents applies here too. If a document is waiting for an approval there, "
    "the bill stays in draft, billing receives a task, and the document is posted automatically once it is approved. See Appendix E for every event that moves money.</p>") + "<h2>Taking payment</h2>")
rep("Chapter 12", "Cancel its payment entries in the accounts", "Cancel its Receipts in VeloraERP finance")
rep("Chapter 15", r'<li>Make sure the <span class="ui">accounting basics</span>.*?</li>', "<li>Make sure <strong>VeloraERP finance</strong> is set up: its chart of accounts, an open financial year and period, and a Customer Group for patients and insurers. CareMatrix has no books of its own and refuses to move money until the accounts below exist.</li>", regex=True)
rep("Chapter 15", r'<li>Create <span class="ui">warehouses</span>.*?</li>', "<li>Create <strong>warehouses</strong> in VeloraERP for the pharmacy (and the vaccine store, if you vaccinate). Departments, suppliers, units of measure, branches, employees and cost centres are VeloraERP's own records too: CareMatrix uses them and keeps no copies.</li>", regex=True)
rep("Chapter 15", "<h2>CareMatrix Settings</h2>", "<h2>CareMatrix Settings</h2>")
rep("Chapter 15", "<h2>Checking the installation</h2>", "<h2>Roles &amp; Approvals</h2>"
    "<p>Open <strong>CareMatrix Settings</strong> and go to <strong>Roles &amp; Approvals</strong> (the section called <em>Who may do what</em>). Each row is one decision the hospital makes: a capability (for example <em>Approve a discount above the limit</em>) and the role that may do it. "
    "Add a row to give another role the power, remove a row to take it away. Saving the settings re-applies the folio privacy rules at once. Nothing about approval is hard-wired: a hospital that has no Billing Officer role simply names the role it has. Appendix F lists every capability and the roles that usually hold it.</p>"
    + callout("important", "Choose the books before the first bill", "<p>Under <strong>Billing Accounts &amp; Policy</strong> choose the accounts listed in Appendix E (receivable, deposits, cash, bank, income, tax, write-off, withholding tax, capitation income) and the Customer Group. "
    "They are VeloraERP accounts: pick them from the lists. Until they are set, patients can be registered and treated but no invoice, receipt or refund can be posted, and the install check shows which one is missing.</p>")
    + "<h2>Checking the installation</h2>")
rep("Chapter 15", r'<aside class="callout command">.*?</aside>', callout("command", "Command", "<p>POST /api/carematrix/call/carematrix.install_check.report</p>"), regex=True)
rep("Chapter 15", "Your system administrator can check that CareMatrix is installed and configured correctly at any time by running the install check on the server:",
    "Your system administrator can check that CareMatrix is installed and configured correctly at any time by running the install check (a Hospital Administrator or System Manager can run it):")
rep("Chapter 15", r'<li>Some upgrades <span class="ui">retire duplicate screens</span>.*?</li>', "<li>Upgrade by installing the new CareMatrix package and running the migration. Records are never converted behind your back; a hospital moving over from an earlier system loads its records with the Excel import on each screen.</li>", regex=True)
rep("Chapter 15", r'<li>Daily automatic jobs \(Appendix B\) depend on the <span class="ui">scheduler</span>', '<li>Automatic jobs (Appendix B) depend on the <span class="ui">scheduler</span>', regex=True)
rep("Chapter 17", r"A stale cache or an unfinished upgrade\.", "The app was not fully installed or upgraded.", regex=True)
rep("Chapter 17", r"Tell your administrator: run the migrate, clear the cache and restart; then run the install check\.", "Tell your administrator: run the migration and restart the service, then run the install check.", regex=True)
rep("Chapter 17", "</tbody></table>", "<tr><td><strong>A bill will not issue: 'Set ... in CareMatrix Settings'</strong></td><td>One of the VeloraERP accounts for billing has not been chosen, or the account does not exist.</td><td>Ask your administrator to choose the accounts (Appendix E) and run the install check.</td></tr></tbody></table>")

# ---------------------------------------------------------------- new chapters
def posting_table():
    rows = []
    for s in posting_sources.SOURCES:
        need = ", ".join(posting_sources._label.__globals__["_"] and f for f in s["needs"])
        rows.append(f"<tr><td><strong>{esc(s['event'])}</strong></td><td>{esc(s['erp'])}</td><td>{esc(s['side'])}</td><td>{esc(need.replace('_', ' '))}</td></tr>")
    return '<table><thead><tr><th>What happens</th><th>VeloraERP document</th><th>How it posts</th><th>Settings it needs</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>"

def caps_table():
    rows = "".join(f"<tr><td>{esc(label)}</td><td>{esc(', '.join(roles))}</td></tr>" for cap, (label, roles) in CAPABILITIES.items())
    return '<table><thead><tr><th>Decision</th><th>Roles that usually hold it</th></tr></thead><tbody>' + rows + "</tbody></table>"

chapters.append({"label": "Appendix E", "title": "How money reaches VeloraERP finance", "lead": "CareMatrix keeps no ledger. These are all the ways it moves money, and what each needs.",
    "html": "<p>Each row below is one event in the hospital that becomes a VeloraERP finance document. VeloraERP's finance engine posts it to the Account Ledger exactly as it would a document typed by an accountant: it follows the same approval rules, the same open-period checks, and is cancelled there the same way. "
            "CareMatrix only decides <em>what happened</em> and which of your accounts it belongs to.</p>" + posting_table() +
            callout("know", "Held for approval", "<p>If VeloraERP asks for an approval before a document can be submitted, the document stays a draft, billing receives a task, and CareMatrix submits it automatically once it is approved (the daily 'held postings' job, or on demand).</p>") +
            callout("safety", "Safety rule", "<p>A failed posting never leaves a half-finished bill: the invoice stays a draft and nothing reaches the ledger. Clinical work is never blocked by the books.</p>") +
            "<p>The administrator can see the state of every row at any time with the install check (Chapter 15): <em>PASS</em> when the accounts are chosen and exist in VeloraERP, <em>WARN</em> when one is missing.</p>"})
chapters.append({"label": "Appendix F", "title": "Who may do what: approvals and responsibilities", "lead": "Each decision is a row in CareMatrix Settings. These are the usual roles; your hospital decides.",
    "html": caps_table() + callout("tip", "Tip", "<p>A person can never approve their own request: the approver must be a different user from the one who asked.</p>")})
chapters.append({"label": "Appendix G", "title": "Reports, printouts and the Hub", "lead": "What you can print or run without asking anyone to build it.",
    "html": '<table><thead><tr><th>Item</th><th>What it gives you</th><th>Where</th></tr></thead><tbody>'
            "<tr><td><strong>HMO Receivables Ageing</strong></td><td>What each HMO owes, by age band.</td><td>Insurance &amp; HMO, Reports</td></tr>"
            "<tr><td><strong>HMO Denial Analysis</strong></td><td>Why claims are refused, by HMO and category.</td><td>Insurance &amp; HMO, Reports</td></tr>"
            "<tr><td><strong>HMO Authorization Turnaround</strong></td><td>How quickly each HMO answers approval requests.</td><td>Insurance &amp; HMO, Reports</td></tr>"
            "<tr><td><strong>Patient Record Card</strong></td><td>A one-page card of a patient's details, allergies and next of kin.</td><td>Patient, Print</td></tr>"
            "<tr><td><strong>Lab Referral Slip</strong></td><td>The slip a patient takes to a partner laboratory.</td><td>Lab Test Request, Print</td></tr>"
            "<tr><td><strong>Imaging Referral Slip</strong></td><td>The slip a patient takes to a partner imaging centre.</td><td>Radiology Request, Print</td></tr>"
            "<tr><td><strong>Medication Order</strong></td><td>The ward medication order, for the chart and the pharmacy.</td><td>Medication Order, Print</td></tr>"
            "<tr><td><strong>Health folio page</strong></td><td>A printable view of the patient's folio: problems, medicines, recommendations and timeline. Opening it is logged, and sensitive entries appear only to people who hold sensitive access.</td><td>Patient folio, Print</td></tr>"
            "</tbody></table>"})
chapters.append({"label": "Appendix H", "title": "Free issues, donations, supplies and safety alerts", "lead": "How stock leaves or enters without a sale, and the alerts that protect the patient.",
    "html": "<p>Everything that moves stock is a VeloraERP document. CareMatrix only says why.</p>"
            "<table><thead><tr><th>What happened</th><th>The one document</th><th>Money</th></tr></thead><tbody>"
            "<tr><td>A medicine, vaccine or supply is sold to a patient</td><td>One ERP Delivery Note</td><td>The charge is on the patient's bill; the bill never issues stock.</td></tr>"
            "<tr><td>Given free: charity, staff, sample, programme, hospital use</td><td>One ERP Stock Entry (Material Issue) with the reason</td><td>Debits the Free Issue Account, credits inventory. No bill.</td></tr>"
            "<tr><td>A donation is received</td><td>An ERP Stock Entry (Material Receipt) with the donor's Source Account</td><td>Debits inventory, credits the donation account.</td></tr>"
            "<tr><td>Supplies are requested from the store</td><td>An ERP Material Request</td><td>None until issued.</td></tr>"
            "</tbody></table>"
            + callout("tip", "Tip", "<p>To give a medicine free, tick <em>Free of Charge</em> and choose the reason on the dispensing, vaccination or supply record. A medicine with no selling price cannot be sold, but can be given free.</p>") +
            "<p><strong>Safety alerts.</strong> A prescription is checked against the patient's allergies, against other medicines written together or already active (both ways round), and against each medicine's single-dose and daily-dose limits. A major interaction or an over-limit dose stops signing until the prescriber records a reason and an authoriser. On the ward, a dose can only be given against a verified order; holding an order clears its future doses.</p>"
            "<p><strong>Operations.</strong> Signing a surgery posts its charges to the patient's bill once: the surgeon, anaesthesia, theatre, consumables, each implant, blood and other costs. Cancelling it removes them.</p>"})
chapters.append({"label": "Appendix I", "title": "My Work: everything waiting for you", "lead": "One list of the documents that need you, each one opening its form.",
    "html": "<p>Open <strong>My Work</strong> from the Hub (the badge shows how many items wait for you). It lists, in two groups, what needs your attention:</p>"
            "<ul><li><strong>Queues</strong> are live. A prescription to sign, a result to verify, a sample to collect, a dose on the chart, an invoice to issue: each stays on the list only while it is waiting, and drops off the moment the work is done, by anyone.</li>"
            "<li><strong>Tasks</strong> are one-off alerts sent to you, such as a critical result. They clear when acknowledged.</li></ul>"
            "<p>Everyone has a list but nobody sees more than they should. A queue appears only if you are allowed to open that kind of document and either your role is the one that works it (set in <em>CareMatrix Settings, Roles &amp; Approvals</em>) or your name is on the document, for example the doctor who wrote the prescription. Administrators see every queue.</p>"
            + callout("tip", "Tip", "<p>To change who works a queue, change the role in the capability table. No programmer is needed. Roles that oversee everything hold <em>See every queue on My Work</em>.</p>")})

# ---------------------------------------------------------------- assemble
banner = re.search(r'<img src="data:[^"]+"', cover_part)
CSS = """
:root{--ink:#17202e;--muted:#5b6678;--line:#d9dee7;--brand:#0f5fa8;--brand-d:#0a3f72;--soft:#eef4fb;--ok:#0d7a4f;--warn:#a15c00;--bad:#b3261e;--paper:#fff}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;font:15px/1.6 "Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif;color:var(--ink);background:#f4f6fa}
.layout{display:grid;grid-template-columns:290px minmax(0,1fr);min-height:100vh}
nav.side{position:sticky;top:0;align-self:start;height:100vh;overflow:auto;background:#0b2a4a;color:#cfe0f3;padding:22px 18px}
nav.side h2{font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:#8fb4dc;margin:0 0 12px}
nav.side a{display:block;color:#cfe0f3;text-decoration:none;padding:5px 8px;border-radius:6px;font-size:13.5px}
nav.side a:hover{background:#15416f;color:#fff}
nav.side .grp{margin:14px 0 4px;font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:#7fa5d0}
main{padding:34px 40px 80px;max-width:980px}
.cover{background:var(--paper);border:1px solid var(--line);border-radius:14px;overflow:hidden;margin-bottom:26px}
.cover img{width:100%;display:block}
.cover .t{padding:26px 34px 30px}
.cover h1{margin:0 0 4px;font-size:34px;color:var(--brand-d)}
.cover .sub{font-size:17px;color:var(--muted);margin:0 0 14px}
.cover .meta{font-size:13px;color:var(--muted)}
.btn{display:inline-block;margin-top:14px;background:var(--brand);color:#fff;border:0;border-radius:8px;padding:9px 16px;font-size:14px;cursor:pointer}
.panel{background:var(--paper);border:1px solid var(--line);border-radius:12px;padding:18px 24px;margin:0 0 22px}
.panel h2{margin-top:0}
section.chapter{background:var(--paper);border:1px solid var(--line);border-radius:14px;padding:30px 38px 34px;margin:0 0 26px}
.kicker{font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:var(--brand);font-weight:700}
section.chapter>h1{font-size:30px;line-height:1.2;margin:4px 0 6px;color:var(--brand-d)}
.lead{font-size:16.5px;color:var(--muted);font-style:italic;margin:0 0 22px;padding-bottom:16px;border-bottom:2px solid var(--soft)}
h2{font-size:20px;color:var(--brand-d);margin:30px 0 8px;break-after:avoid}
h3{font-size:16px;color:var(--ink);margin:22px 0 6px;break-after:avoid}
p{margin:8px 0}ul,ol{margin:8px 0 10px;padding-left:24px}li{margin:4px 0}
.ui{font-weight:700;color:var(--brand)}
table{border-collapse:collapse;width:100%;margin:14px 0;font-size:14px}
th{background:var(--brand-d);color:#fff;text-align:left;padding:8px 10px;font-weight:600}
th .ui,th strong,th em{color:#fff}
td{border-bottom:1px solid var(--line);padding:8px 10px;vertical-align:top}
tbody tr:nth-child(even) td{background:#f8fafd}
figure{margin:20px 0;text-align:center;break-inside:avoid}figure img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:10px}
figcaption{font-size:13px;color:var(--muted);margin-top:6px}
.callout{border-left:5px solid var(--brand);background:var(--soft);border-radius:0 10px 10px 0;padding:10px 16px 12px;margin:16px 0;break-inside:avoid}
.callout-title{font-size:11.5px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;margin-bottom:2px;color:var(--brand-d)}
.callout.safety{border-color:var(--bad);background:#fdf1f0}.callout.safety .callout-title{color:var(--bad)}
.callout.important{border-color:var(--warn);background:#fff7e8}.callout.important .callout-title{color:var(--warn)}
.callout.tip{border-color:var(--ok);background:#eefaf4}.callout.tip .callout-title{color:var(--ok)}
.callout.command{border-color:#334155;background:#f1f5f9}.callout.command p{font-family:Consolas,Menlo,monospace;font-size:13px}
.callout.covers{border-color:var(--brand)}
.callout p:first-of-type{margin-top:2px}
.toc{columns:2;column-gap:36px;font-size:14px}.toc a{color:var(--ink);text-decoration:none}.toc a:hover{color:var(--brand)}
.toc .grp{break-after:avoid;font-weight:700;color:var(--brand-d);margin:12px 0 2px}
.toc li{list-style:none;margin:2px 0;break-inside:avoid}.toc ul{padding:0;margin:0}
footer.doc{color:var(--muted);font-size:12.5px;text-align:center;margin-top:30px}
@page{size:A4;margin:20mm 16mm 22mm 16mm;@bottom-center{content:"CareMatrix User Manual  ·  page " counter(page);font-size:9pt;color:#667}}
@media print{
  body{background:#fff;font-size:10.5pt;line-height:1.5}
  .layout{display:block}nav.side,.noprint,.btn{display:none!important}
  main{padding:0;max-width:none}
  .cover,.panel,section.chapter{border:0;border-radius:0;padding:0;margin:0}
  section.chapter{break-before:page}
  .cover{break-after:page}.cover img{max-height:130mm;object-fit:cover}
  h2{margin-top:18px}
  table,tr,figure,.callout{break-inside:avoid}
  thead{display:table-header-group}
  th{background:#0a3f72!important;color:#fff!important;-webkit-print-color-adjust:exact;print-color-adjust:exact}
  .callout,.cover,tbody tr:nth-child(even) td{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  .toc a::after{content:leader('.') target-counter(attr(href),page);color:#667}
  a{color:inherit;text-decoration:none}
}
@media(max-width:900px){.layout{grid-template-columns:1fr}nav.side{display:none}main{padding:16px}section.chapter{padding:20px}}
"""

def slug(c):
    return re.sub(r"[^a-z0-9]+", "-", c["label"].lower()).strip("-")

def with_ids(c):
    n = [0]
    def f(m):
        n[0] += 1
        return f'<h2 id="{slug(c)}-s{n[0]}">{m.group(1)}</h2>'
    return re.sub(r"<h2>(.*?)</h2>", f, c["html"], flags=re.S)

chap_html = []
for c in chapters:
    body_h = with_ids(c)
    chap_html.append(f'<section class="chapter" id="{slug(c)}"><div class="kicker">{esc(c["label"].upper())}</div><h1>{esc(c["title"])}</h1>'
                     + (f'<p class="lead">{c["lead"]}</p>' if c["lead"] else "") + body_h + "</section>")

def toc():
    out = ['<div class="toc"><ul>']
    grp = None
    for c in chapters:
        g = "Chapters" if c["label"].startswith("Chapter") else "Appendices"
        if g != grp:
            out.append(f'<li class="grp">{g}</li>'); grp = g
        out.append(f'<li><a href="#{slug(c)}">{esc(c["label"])} · {esc(c["title"])}</a></li>')
    out.append("</ul></div>")
    return "".join(out)

def side():
    out = ['<h2>CareMatrix manual</h2>']
    grp = None
    for c in chapters:
        g = "Chapters" if c["label"].startswith("Chapter") else "Appendices"
        if g != grp:
            out.append(f'<div class="grp">{g}</div>'); grp = g
        out.append(f'<a href="#{slug(c)}">{esc(c["label"].replace("Chapter ", ""))}. {esc(c["title"])}</a>' if g == "Chapters" else f'<a href="#{slug(c)}">{esc(c["label"].replace("Appendix ", ""))}. {esc(c["title"])}</a>')
    return "".join(out)

NEW = ("<ul><li><strong>One book of account.</strong> CareMatrix keeps no ledger. Every invoice, receipt and refund is a VeloraERP finance document, and the posting rules and approvals there apply (Chapter 11, Appendix E).</li>"
       "<li><strong>Approvals are yours to configure.</strong> Which roles may approve a discount, a deposit waiver, an insurance override and the rest is set in CareMatrix Settings (Chapter 15, Appendix F).</li>"
       "<li><strong>No company field.</strong> Departments, warehouses, suppliers, units, employees and cost centres are VeloraERP's own records; CareMatrix uses them and keeps no copies.</li>"
       "<li><strong>The Hub has 15 sections</strong>, including Specialty &amp; Remote Care.</li>"
       "<li><strong>The health folio can be printed</strong> as a page, with the same privacy rules and access log (Chapter 13, Appendix G).</li>"
       "<li><strong>An install check</strong> reports whether the hospital is ready to bill (Chapter 15).</li></ul>")

page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CareMatrix User Manual</title><style>{CSS}</style></head><body><div class="layout">
<nav class="side">{side()}</nav><main>
<div class="cover">{(banner.group(0) + '>') if banner else ''}<div class="t"><h1>CareMatrix User Manual</h1><p class="sub">Hospital management for clinical, pharmacy, billing and HMO teams</p>
<div class="meta">Version 2.0 (Velora edition) · November 2026 · For hospital staff</div><button class="btn noprint" onclick="window.print()">Print or save as PDF</button></div></div>
<div class="panel toc-page"><h2>Contents</h2>{toc()}</div>
<div class="panel"><h2>What is new in this edition</h2>{NEW}</div>
{"".join(chap_html)}
<footer class="doc">CareMatrix User Manual · Version 2.0 · Print from your browser (A4) to get a paginated copy with page numbers.</footer>
</main></div></body></html>"""
open(OUT, "w").write(page)
print("manual written", OUT, len(page) // 1024, "KB,", len(chapters), "chapters")
