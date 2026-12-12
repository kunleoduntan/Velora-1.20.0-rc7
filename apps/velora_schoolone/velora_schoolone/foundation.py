"""Native institution masters. No financial or student data operations."""
from velora import Document, get_doc, throw, db
from velora.db.tables import get_table
from sqlalchemy import select, update

class School(Document):
    def before_insert(self):
        self.abbr = (self.abbr or '').strip().upper()
    def validate(self):
        self.abbr = (self.abbr or '').strip().upper()
        if not self.abbr or self.name != self.abbr:
            throw('School abbreviation is required and cannot change after creation.')

def validate_master(doc, key):
    school = get_doc('School', doc.school)
    if school.disabled:
        throw('Select an active school.')
    t = get_table('School')
    db.conn().execute(update(t).where(t.c.name == school.name).values(abbr=t.c.abbr))
    table = get_table(doc.doctype)
    val = (doc.get(key) or '').strip()
    if not val:
        throw('Enter a nonempty identifier.')
    doc.set(key, val)
    match = select(table.c.name).where(table.c.school == doc.school, table.c[key] == val, table.c.name != doc.name)
    if db.conn().execute(match).first():
        throw('This identifier already exists for the school.')
    old = getattr(doc, '_old', None) or {}
    if old and old.get('school') != doc.school:
        throw('The owning school cannot be changed.')

class Campus(Document):
    def validate(self):
        self.campus_code = (self.campus_code or '').strip().upper()
        validate_master(self, 'campus_code')

class SchoolLevel(Document):
    def validate(self):
        validate_master(self, 'level_name')
        if self.level_name not in ('Nursery','Primary','Secondary'): throw('Select Nursery, Primary or Secondary; subdivisions belong in School Grade.')

class SchoolGrade(Document):
    def validate(self):
        validate_master(self, 'grade_name')
        level = get_doc('School Level', self.school_level)
        if level.school != self.school:
            throw('The school level belongs to another school.')
        if self.age_from is not None and self.age_to is not None and self.age_from > self.age_to:
            throw('Minimum age cannot exceed maximum age.')
        if any(x is not None and x < 0 for x in (self.age_from,self.age_to)):
            throw('Age cannot be negative.')
