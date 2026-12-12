"""Install company-local templates without overwriting customer edits."""
from pathlib import Path

FORMATS=(('Return Premium Calculation Sheet','calculation.html'),('Return Premium Cancellation Endorsement','endorsement.html'),('Return Premium Credit Note','credit_note.html'),('Return Premium Refund Advice','refund_advice.html'),('Return Premium Accounting Schedule','accounting.html'))
_DIR=Path(__file__).parent/'print_formats'


def install_formats():
    from velora import printing
    existing={(x['doctype'],x['name']) for x in printing.formats_for('Return Premium')}
    installed=[]; kept=[]
    for name, filename in FORMATS:
        if ('Return Premium', name) in existing:
            kept.append(name);continue
        printing.save(dict(name=name,doctype='Return Premium',template=(_DIR/filename).read_text(encoding='utf-8')))
        installed.append(name)
    note_name = "Premium Debit / Credit Note"
    if not any(x["name"] == note_name for x in printing.formats_for("Premium Note")):
        printing.save(dict(name=note_name,doctype="Premium Note",template=(_DIR/"premium_note.html").read_text(encoding="utf-8")))
    return dict(installed=installed,already_there=kept)
