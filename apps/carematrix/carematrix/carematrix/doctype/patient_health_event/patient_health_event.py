# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Patient Health Event: one immutable ledger entry for a signed clinical fact. Written only by carematrix.utils.folio; nobody edits or deletes an entry.
A source that is cancelled leaves its entry in place, marked Cancelled."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
class PatientHealthEvent(Document):
    def validate(self):
        if not self.is_new() and not host.flags.carematrix_folio_write:
            host.throw(_("Health folio entries cannot be changed."))

    def before_insert(self):
        if not host.flags.carematrix_folio_write:
            host.throw(_("Health folio entries are written by the system when a record is signed."))

    def before_delete(self):
        if not host.flags.carematrix_folio_write and host.session.user != "Administrator":
            host.throw(_("Health folio entries cannot be deleted."))
