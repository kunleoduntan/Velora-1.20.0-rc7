from velora import Document, get_list, throw


class FinancialYear(Document):
    def validate(self):
        if not self.year_name or not self.year_name.strip():
            throw("Financial Year is required.")
        if not self.start_date or not self.end_date:
            throw("Both Start Date and End Date are required.")
        if self.end_date < self.start_date:
            throw("End Date cannot be earlier than Start Date.")
        years = get_list("Financial Year", fields=["name", "start_date", "end_date", "is_current"], limit=1000, ignore_permissions=True)
        for row in years:
            if row["name"] == self.name:
                continue
            if self.start_date <= row["end_date"] and self.end_date >= row["start_date"]:
                throw(f"This date range overlaps Financial Year {row['name']}.")
            if self.is_current and row.get("is_current"):
                throw(f"Financial Year {row['name']} is already marked as the current year.")
        old = getattr(self, "_old", None) or {}
        if old.get("status") == "Closed":
            if self.status != "Closed":
                throw("A closed Financial Year cannot be reopened by editing its status.")
            if any(getattr(self, key) != old.get(key) for key in ("start_date", "end_date", "closing_date")):
                throw("The dates of a closed Financial Year are protected.")
        if old and any(getattr(self, key) != old.get(key) for key in ("start_date", "end_date")):
            from sqlalchemy import select
            from velora import db
            from velora.db.tables import get_table
            ledger = get_table("Account Ledger Record")
            period = get_table("Financial Period")
            with db.transaction() as conn:
                used = conn.execute(select(ledger.c.name).where(ledger.c.financial_year == self.name).limit(1)).first()
                outside = conn.execute(select(period.c.name).where(period.c.financial_year == self.name, (period.c.start_date < self.start_date) | (period.c.end_date > self.end_date)).limit(1)).first()
            if used:
                throw("A Financial Year with accounting postings cannot have its dates changed.")
            if outside:
                throw("Financial Year dates must contain all its existing periods.")
        if self.status == "Closed":
            periods = get_list("Financial Period", filters=[["financial_year", "=", self.name]], fields=["name", "status"], limit=1000, ignore_permissions=True)
            if any(p["status"] != "Closed" for p in periods):
                throw("All Financial Periods must be closed before the Financial Year can be closed.")
        if self.status == "Closed" and not self.closing_date:
            # Closing workflow will set this date when the period-control service is implemented.
            throw("A closed Financial Year must have a Date Closed.")
