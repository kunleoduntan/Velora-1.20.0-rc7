from velora import Document, throw, db
from velora.db.tables import get_table
from sqlalchemy import select

class ProjectTimesheet(Document):
    def validate(self):
        rows = self.entries or []
        if any(r.hours is None or r.hours <= 0 or r.hours > 24 for r in rows):
            throw("Time entry hours must be greater than zero and no more than 24.")
        previous_rows = False
        if not rows and getattr(self, "_old", None):
            table = get_table("Project Timesheet Entry")
            previous_rows = bool(db.conn().execute(select(table.c.name).where(table.c.parent == self.name, table.c.parenttype == self.doctype, table.c.parentfield == "entries").limit(1)).first())
        if rows or previous_rows:
            self.total_hours = sum(float(r.hours) for r in rows)
            self.billable_hours = sum(float(r.hours) for r in rows if r.billable)
