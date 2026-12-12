from velora import Document, get_doc, new_doc, throw, db, registry
from velora.db.tables import get_table
from sqlalchemy import select, update
from datetime import date
from .foundation import validate_master

def lock_school(doc):
    school=get_doc('School',doc.school)
    if school.disabled: throw('Select an active school.')
    t=get_table('School'); db.conn().execute(update(t).where(t.c.name==school.name).values(abbr=t.c.abbr))
    old=getattr(doc,'_old',None) or {}
    if old and old.get('school') and old['school']!=doc.school: throw('Owning school cannot change.')

def link(doc,field,dt):
    value=doc.get(field)
    if not value:return None
    other=get_doc(dt,value)
    if other.school!=doc.school:throw(f'{field} belongs to another school.')
    return other

def dates(doc):
    if doc.start_date>doc.end_date:throw('Invalid date range.')

def unique(doc,**fields):
    t=get_table(doc.doctype); q=select(t.c.name).where(t.c.name!=doc.name,t.c.school==doc.school)
    for k,v in fields.items():q=q.where(t.c[k]==v)
    if db.conn().execute(q).first():throw('Duplicate school record.')

def overlap(doc,**fields):
    t=get_table(doc.doctype);q=select(t.c.name).where(t.c.name!=doc.name,t.c.school==doc.school,t.c.start_date<=doc.end_date,t.c.end_date>=doc.start_date)
    for k,v in fields.items():q=q.where(t.c[k]==v)
    if db.conn().execute(q).first():throw('Date ranges overlap.')

class AcademicSession(Document):
    def validate(self):
        validate_master(self,'session_name');dates(self);overlap(self)
        if self.is_default:unique(self,is_default=1)
class AcademicTerm(Document):
    def validate(self):
        s=get_doc('Academic Session',self.academic_session);self.school=s.school;lock_school(self);dates(self)
        if self.start_date<s.start_date or self.end_date>s.end_date:throw('Term must be within session.')
        if self.term_number<1:throw('Term number must be positive.')
        unique(self,academic_session=s.name,term_number=self.term_number);overlap(self,academic_session=s.name)
class SchoolSettings(Document):
    def validate(self):
        lock_school(self);unique(self)
        s=link(self,'default_academic_session','Academic Session');t=link(self,'current_term','Academic Term')
        if t and (not s or t.academic_session!=s.name):throw('Current term must belong to default session.')
class Guardian(Document):
    def validate(self):
        lock_school(self);self.full_name=' '.join([self.first_name.strip(),self.last_name.strip()])
class Teacher(Document):
    def validate(self):
        lock_school(self);link(self,'campus','Campus')
        if self.employee:
            unique(self,employee=self.employee)
            # Optional ERP ownership: validate the actual native Employee record,
            # under the caller's ordinary read permission. Do not copy HR details.
            if 'velora_erp' in registry.apps:
                if not registry.exists('Employee'):throw('ERP Employee master is unavailable.')
                employee=get_doc('Employee',self.employee)
                if self.status=='Active' and employee.employment_status not in ('Active','Probation','Notice Period'):
                    throw('Active teacher requires an eligible ERP employee.')
                self.employee_name=employee.employee_name
                self.joining_date=employee.date_of_joining
        from .academics import children
        list(children(self,"subjects","subject","Subject"))
class SchoolClass(Document):
    def validate(self):
        self.school=get_doc('School Grade',self.school_grade).school;lock_school(self)
        link(self,'academic_session','Academic Session');link(self,'campus','Campus');link(self,'class_coordinator','Teacher')
        if self.capacity is not None and self.capacity<0:throw('Capacity cannot be negative.')
        unique(self,school_grade=self.school_grade,academic_session=self.academic_session,campus=self.campus)
class SchoolClassSection(Document):
    def validate(self):
        self.school=get_doc('Class',self.school_class).school;lock_school(self);link(self,'section_teacher','Teacher')
        if self.capacity is not None and self.capacity<0:throw('Capacity cannot be negative.')
        unique(self,school_class=self.school_class,section_name=self.section_name)
def person(doc):
    lock_school(doc);doc.full_name=' '.join(v.strip() for v in [doc.first_name,doc.middle_name,doc.last_name] if v and v.strip())
    if str(doc.date_of_birth)>date.today().isoformat():throw('Birth date cannot be in future.')
    seen=set();primary=0
    for row in doc.guardians or []:
        g=get_doc('Guardian',row.get('guardian'))
        if g.school!=doc.school or g.name in seen:throw('Invalid or duplicate guardian.')
        seen.add(g.name);row.set('guardian_name',g.full_name);primary+=bool(row.get('is_primary_contact'))
    if primary>1:throw('Only one primary contact is allowed.')
class Student(Document):
    def validate(self):
        person(self);unique(self,admission_number=self.admission_number)
        link(self,'campus','Campus');s=link(self,'current_academic_session','Academic Session');c=link(self,'current_class','Class');section=link(self,'current_section','Class Section')
        if c and (not s or c.academic_session!=s.name or c.campus!=self.campus):throw('Class must match session and campus.')
        if section and (not c or section.school_class!=c.name):throw('Section must belong to class.')
        if str(self.admission_date)<str(self.date_of_birth):throw('Admission predates birth.')
        old=getattr(self,'_old',None) or {}
        if old and any(old.get(k)!=self.get(k) for k in ('source_applicant','source_admission_offer')):throw('Admission source cannot be changed.')
        if bool(self.source_applicant)!=bool(self.source_admission_offer):throw('Both admission source references are required.')
        if self.source_admission_offer:
            offer=link(self,'source_admission_offer','Admission Offer');link(self,'source_applicant','Applicant')
            if offer.docstatus!=1 or offer.applicant!=self.source_applicant:throw('Student must reference a submitted admission offer for the applicant.')
            unique(self,source_applicant=self.source_applicant);unique(self,source_admission_offer=self.source_admission_offer)

class Applicant(Document):
    def validate(self):person(self)
class AdmissionCampaign(Document):
    def validate(self):
        validate_master(self,'campaign_name');dates(self);link(self,'academic_session','Academic Session')
class AdmissionApplication(Document):
    def validate(self):
        a=get_doc('Applicant',self.applicant);self.school=a.school;lock_school(self);self.applicant_name=a.full_name
        link(self,'academic_session','Academic Session');link(self,'applying_for_grade','School Grade');link(self,'campus_preference','Campus');c=link(self,'admission_campaign','Admission Campaign')
        if c and c.academic_session!=self.academic_session:throw('Campaign session mismatch.')
        unique(self,applicant=self.applicant,academic_session=self.academic_session)
        old=getattr(self,'_old',None) or {}
        if old.get('status')=='Enrolled':throw('Converted admission applications are historical records.')
        offers=get_table('Admission Offer');students=get_table('Student')
        converted=db.conn().execute(select(students.c.name).select_from(students.join(offers,students.c.source_admission_offer==offers.c.name)).where(offers.c.admission_application==self.name,offers.c.docstatus==1)).first()
        if self.status!=('Enrolled' if converted else 'Draft'):throw('Application status is controlled by native admission conversion.')
class AdmissionOffer(Document):
    def validate(self):
        a=get_doc('Admission Application',self.admission_application);self.school=a.school;lock_school(self);self.applicant=a.applicant;self.academic_session=a.academic_session
        link(self,'offered_grade','School Grade');link(self,'offered_campus','Campus');unique(self,admission_application=a.name)
        old=getattr(self,'_old',None) or {}
        if old and old.get('admission_application')!=self.admission_application:throw('Offer source application cannot change.')
        self.status='Accepted' if self.docstatus==1 else 'Draft'
        cls=link(self,'offered_class','Class');section=link(self,'offered_section','Class Section')
        if cls and (cls.school_grade!=self.offered_grade or cls.academic_session!=self.academic_session or cls.campus!=self.offered_campus):throw('Offered class must match grade, campus and session.')
        if section and (not cls or section.school_class!=cls.name):throw('Offered section must belong to class.')
        if self.offer_date<a.application_date:throw('Offer predates admission application.')
        if self.offer_expiry_date and self.offer_expiry_date<self.offer_date:throw('Offer expiry precedes offer date.')
        if self.scholarship_percentage is not None and not 0<=self.scholarship_percentage<=100:throw('Invalid scholarship percentage.')

    def before_submit(self):
        from velora.workflows import managed_state_fields
        old=self._old
        for k in ('offered_grade','offered_campus','offered_class','offered_section','admission_number','enrollment_start_date','offer_date','offer_expiry_date','acceptance_date','acceptance_evidence','scholarship_offered','scholarship_percentage',*managed_state_fields(self.doctype)):
            if old.get(k)!=self.get(k):throw('Save and review admission terms and acceptance before submission.')
        a=get_doc('Admission Application',self.admission_application);applicant=get_doc('Applicant',a.applicant)
        if a.status!='Draft':throw('Application is already converted.')
        if not self.offered_class or not self.offered_campus or not (self.admission_number or '').strip() or not self.enrollment_start_date or not self.acceptance_date or not (self.acceptance_evidence or '').strip():throw('Complete class allocation, admission number, enrollment date and documented acceptance before submission.')
        if self.acceptance_date<self.offer_date or self.acceptance_date>date.today() or (self.offer_expiry_date and self.acceptance_date>self.offer_expiry_date):throw('Acceptance date must fall within offer validity and cannot be in the future.')
        session=get_doc('Academic Session',self.academic_session)
        if self.enrollment_start_date<max(session.start_date,self.acceptance_date) or self.enrollment_start_date>session.end_date:throw('Enrollment start must fall within the accepted academic session.')
        if any(r.status not in ('Verified','Not Applicable') for r in a.checklist or []):throw('Verify admission checklist items before conversion.')
        if not any(r.is_primary_contact for r in applicant.guardians or []):throw('Record a primary guardian before enrolling the applicant.')
        if self.scholarship_offered:throw('Resolve the scholarship offer through the reviewed fee concession process before conversion.')
        t=get_table('Student')
        if db.conn().execute(select(t.c.name).where(t.c.source_applicant==applicant.name)).first():throw('Applicant already converted; use existing student lifecycle records.')
    def on_submit(self):
        a=get_doc('Admission Application',self.admission_application);applicant=get_doc('Applicant',a.applicant)
        values={f:applicant.get(f) for f in ('first_name','middle_name','last_name','gender','date_of_birth','nationality','address_line_1','city','state_province','previous_school_name')}
        guardians=[{**{f:r.get(f) for f in ('guardian','relationship','is_primary_contact','is_emergency_contact')},'authorized_pickup':0} for r in applicant.guardians or []]
        student=new_doc('Student',**values,school=self.school,campus=self.offered_campus,admission_number=self.admission_number,admission_date=self.enrollment_start_date,current_academic_session=self.academic_session,current_class=self.offered_class,current_section=self.offered_section,source_applicant=applicant.name,source_admission_offer=self.name,guardians=guardians).insert()
        new_doc('Student Enrollment',student=student.name,school_class=self.offered_class,class_section=self.offered_section,start_date=self.enrollment_start_date).insert()
        a.status='Enrolled';a.save()
    def before_cancel(self):
        lock_school(self)
        t=get_table('Student')
        if db.conn().execute(select(t.c.name).where(t.c.source_admission_offer==self.name)).first():throw('Converted admission cannot be cancelled while student history exists; use controlled student withdrawal.')
        self.status='Cancelled'
