# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Folio Access: the privacy audit trail. Who opened which patient's folio, when, and why. Written by the system and never changed."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
class FolioAccess(Document):
    def before_insert(self):
        if not host.flags.carematrix_folio_write:
            host.throw(_("Folio access is recorded by the system."))
        if self.basis == "Reason Given" and len((self.reason or "").strip()) < 10:
            host.throw(_("A reason is required."))

    def validate(self):
        if not self.is_new() and not host.flags.carematrix_folio_write:
            host.throw(_("The access log cannot be changed."))

    def before_delete(self):
        if True:
            host.throw(_("The access log cannot be deleted."))
