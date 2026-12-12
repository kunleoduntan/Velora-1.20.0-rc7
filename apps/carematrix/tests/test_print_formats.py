"""The four print formats install once, never overwrite an edited one, and render a real document."""
from datetime import date
from velora import new_doc, printing, get_doc
from velora.printing_jinja import render_template
from carematrix.print_setup import FORMATS, install_formats

T = date.today()


def test_formats_install_and_are_not_overwritten(site):
    first = install_formats()
    assert len(first["installed"]) == 4 or len(first["already_there"]) == 4
    again = install_formats()
    assert again["installed"] == [] and len(again["already_there"]) == 4


def test_every_template_parses_and_the_patient_card_renders(site):
    from velora.printing_jinja import validate
    from carematrix.print_setup import _DIR
    for _name, _dt, fn in FORMATS:
        validate((_DIR / fn).read_text(encoding="utf-8"))
    p = new_doc("Healthcare Patient", first_name="Ada", last_name="Obi", gender="Female", date_of_birth=date(1990, 1, 1), registration_date=T, mobile="08030000000",
                allergies=[{"allergen": "Penicillin", "allergy_type": "Drug", "severity": "Severe", "reaction": "Rash"}]).insert(ignore_permissions=True)
    html = render_template((_DIR / "patient_detail.html").read_text(encoding="utf-8"), get_doc("Healthcare Patient", p.name).as_dict(), get_doc("Healthcare Patient", p.name).meta)
    assert "Ada" in html and "Penicillin" in html and "PATIENT RECORD CARD" in html
