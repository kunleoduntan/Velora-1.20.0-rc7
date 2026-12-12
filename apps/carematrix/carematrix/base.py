"""Base class of every CareMatrix document controller: the few helpers the clinical rules lean on."""
from __future__ import annotations

from decimal import Decimal

from velora import Document

from . import host


def _floats(obj):
    """Velora hands money back as Decimal; CareMatrix's rules (written against Frappe) do their arithmetic in floats and round with billing_math.money."""
    for k, v in list(vars(obj).items()):
        if isinstance(v, Decimal):
            setattr(obj, k, float(v))
        elif isinstance(v, list):
            for row in v:
                if hasattr(row, "__dict__"):
                    _floats(row)


def _dates(obj):
    """Turn ISO text held in Date / Datetime fields into real date / datetime values (Frappe accepted text; the database layer does not)."""
    import datetime as _dt

    meta = getattr(obj, "meta", None)
    if meta is None:
        return
    for f in getattr(meta, "value_fields", ()):
        if f.fieldtype not in ("Date", "Datetime"):
            continue
        v = getattr(obj, f.fieldname, None)
        if isinstance(v, str) and v:
            try:
                if f.fieldtype == "Date":
                    setattr(obj, f.fieldname, _dt.date.fromisoformat(v[:10]))
                else:
                    setattr(obj, f.fieldname, _dt.datetime.fromisoformat(v.replace("T", " ")[:26]))
            except ValueError:
                pass
    for tf in getattr(meta, "table_fields", ()):
        for row in getattr(obj, tf.fieldname, None) or []:
            _dates(row)


class CareDocument(Document):
    @property
    def flags(self):
        return self.__dict__.setdefault("_cm_flags", host._Flags())

    @flags.setter
    def flags(self, value):
        self.__dict__["_cm_flags"] = host._Flags(**vars(value)) if value is not None else host._Flags()

    def run_method(self, event):
        _floats(self)
        _dates(self)
        try:
            return super().run_method(event)
        finally:
            _dates(self)

    def before_insert(self):
        """Velora names a document after before_insert, so the rules Frappe ran at naming time (before_naming / autoname) run here."""
        for hook in ("before_naming", "autoname"):
            fn = getattr(type(self), hook, None)
            if fn is not None:
                fn(self)

    def check_permission(self, ptype="read"):
        host.has_permission(self.doctype,ptype,self,throw=True)

    def get_doc_before_save(self):
        """The row as it was before this save (None for a new document)."""
        old = getattr(self, "_old", None)
        return host._dict(old) if old else None

    def has_value_changed(self, fieldname: str) -> bool:
        old = self.get_doc_before_save()
        return old is None or old.get(fieldname) != self.get(fieldname)

    def db_set(self, fieldname, value=None, update_modified: bool = True):
        """Change a column of this saved record directly (allowed on a signed record: this is how its status and outcome move)."""
        values = dict(fieldname) if isinstance(fieldname, dict) else {fieldname: value}
        from velora.workflows import managed_state_fields
        for field in set(values) & managed_state_fields(self.doctype):
            if str(values[field] or "") != str(host.db.get_value(self.doctype,self.name,field) or ""):
                host.throw("Use the configured workflow to change " + field)
        host.db.set_value(self.doctype, self.name, values, update_modified=update_modified)
        for k, v in values.items():
            setattr(self, k, v)
        if update_modified and self.name:  # keep-modified
            self.modified = host.db.get_value(self.doctype, self.name, "modified") or self.modified

    def notify_update(self):
        """Nothing to do: the framework publishes changes itself."""

    def add_comment(self, *_a, **_k):
        return None

    def get_title(self):
        t = self.meta.title_field
        return getattr(self, t, None) or self.name
