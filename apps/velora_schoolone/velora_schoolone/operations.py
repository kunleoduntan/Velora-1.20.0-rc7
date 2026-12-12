"""Native, administrator-only operational preparation; no ledger posting or approvals."""
from decimal import Decimal, ROUND_DOWN
from sqlalchemy import select, func, or_
from velora import Document, get_doc, throw, db
from velora.db.tables import get_table
from .academics import derive, num, within
from .lifecycle import lock_school, link, unique
from .foundation import validate_master

def positive(v):
    v=num(v)
    if v<=0:throw('Amount or capacity must be positive.')
    return v

def money(v):
    v=positive(v)
    if v!=v.quantize(Decimal('.01')):throw('Use at most two decimal places.')
    return v

def same_session(a,b):
    if a!=b:throw('Academic session mismatch.')

def immutable(doc, fields):
    old=getattr(doc,'_old',None) or {}
    if old and any(old.get(f)!=doc.get(f) for f in fields):throw('Source identity cannot change.')

class FeeCategory(Document):
    def validate(self):
        validate_master(self,'category_name')
        old=getattr(self,'_old',None) or {}
        if old and bool(old.get('is_recurring'))!=bool(self.is_recurring):
            lines=get_table('School Fee Bill Item')
            if db.conn().execute(select(lines.c.name).where(lines.c.fee_category==self.name)).first():throw('Fee recurrence cannot change after billing; create a new category.')
class FeeStructure(Document):
    def validate(self):
        lock_school(self); link(self,'academic_session','Academic Session');link(self,'school_grade','School Grade');link(self,'campus','Campus')
        unique(self,academic_session=self.academic_session,school_grade=self.school_grade,campus=self.campus)
        seen=set();oneoff=set();total=Decimal(0)
        for r in self.items or []:
            cat=get_doc('Fee Category',r.fee_category);term=get_doc('Academic Term',r.term)
            if cat.school!=self.school or term.school!=self.school:throw('Cross-school fee reference.')
            same_session(term.academic_session,self.academic_session)
            key=(cat.name,term.name)
            if key in seen or (not cat.is_recurring and cat.name in oneoff):throw('Duplicate charge.')
            seen.add(key);oneoff.add(cat.name);total+=money(r.amount)
        if not seen:throw('Enter fee items.')
        self.total_amount=total
class StudentFeeStructure(Document):
    def validate(self):
        e=derive(self,'enrollment','Student Enrollment');s=link(self,'fee_structure','Fee Structure');c=get_doc('Class',e.school_class)
        same_session(e.academic_session,s.academic_session)
        if c.school_grade!=s.school_grade or c.campus!=s.campus:throw('Fee structure must match enrollment grade and campus.')
        unique(self,enrollment=e.name);seen=set()
        for r in self.subscriptions or []:
            cat=get_doc('Fee Category',r.service_category)
            if cat.school!=self.school or cat.name in seen:throw('Invalid or duplicate subscription.')
            same_session(r.academic_session,e.academic_session);seen.add(cat.name)
            if r.is_opted_in:money(r.amount)
        immutable(self,('enrollment','fee_structure'))
class FeeBillingSchedule(Document):
    def validate(self):
        s=derive(self,'academic_session','Academic Session');unique(self,academic_session=s.name);seen=set()
        for r in self.entries or []:
            t=get_doc('Academic Term',r.academic_term);same_session(t.academic_session,s.name)
            if t.name in seen:throw('Duplicate scheduled term.')
            seen.add(t.name);within(r.billing_date,s.start_date,s.end_date)
class SchoolFeeBill(Document):
    def validate(self):
        sf=derive(self,'student_fee_structure','Student Fee Structure');term=link(self,'academic_term','Academic Term');e=get_doc('Student Enrollment',sf.enrollment);same_session(term.academic_session,e.academic_session)
        t=get_table(self.doctype)
        if db.conn().execute(select(t.c.name).where(t.c.name!=self.name,t.c.student_fee_structure==sf.name,t.c.academic_term==term.name,t.c.docstatus!=2)).first():throw('Duplicate active student-term bill.')
        immutable(self,('student_fee_structure','academic_term'))
        old=getattr(self,'_old',None) or {}
        student=get_doc('Student',e.student);cls=get_doc('Class',e.school_class)
        if student.status!='Active' or student.school!=self.school or e.school!=self.school:throw('Billing requires active student in the same school.')
        if e.start_date>term.end_date or (e.end_date and e.end_date<term.start_date):throw('Enrollment does not overlap billing term.')
        if e.start_date>term.start_date or (e.end_date and e.end_date<term.end_date):throw('Partial-term billing requires controlled proration; full-term charge refused.')
        structure=get_doc('Fee Structure',sf.fee_structure)
        if structure.school!=self.school or structure.academic_session!=e.academic_session or structure.school_grade!=cls.school_grade or structure.campus!=cls.campus:throw('Fee structure no longer matches enrollment.')
        if old:
            persisted=get_doc(self.doctype,self.name)
            snapshot=lambda doc:[(r.fee_category,num(r.amount)) for r in doc.items or []]
            if snapshot(self)!=snapshot(persisted) or num(self.total_amount)!=num(persisted.total_amount):throw('Draft bill snapshot cannot be repriced.')
        else:
            subs={r.service_category:r for r in sf.subscriptions or [] if r.is_opted_in};items=[];total=Decimal(0)
            for r in structure.items or []:
                if r.term!=term.name:continue
                if not r.is_mandatory and r.fee_category not in subs:continue
                amount=money(r.amount if r.is_mandatory else subs[r.fee_category].amount)
                items.append(dict(fee_category=r.fee_category,amount=amount));total+=amount
            if not items:throw('No billable charges for term.')
            self.set('items',items);self.total_amount=total
        guard_one_off_charges(self,e)
        self.status='Submitted' if self.docstatus==1 else 'Draft'
        apply_concession(self)
        from .erp_billing import populate_mapping, prepare_submission, mapping_snapshot
        populate_mapping(self,sf,term)
        if old:
            from velora.workflows import managed_state_fields
            moving=any(old.get(k)!=self.get(k) for k in managed_state_fields(self.doctype))
            if (moving or self.docstatus==1) and mapping_snapshot(self)!=mapping_snapshot(persisted):throw('Billing mapping changed; save and review the draft before approval or submission.')
            if moving and concession_snapshot(self)!=concession_snapshot(persisted):throw('Save and review concession amounts before approving the bill.')
        if self.docstatus==1:
            if any(old.get(k)!=self.get(k) for k in ('invoice_date','due_date','tax_review_reason')):throw('Save and review invoice dates and tax evidence before submission.')
            if concession_snapshot(self)!=concession_snapshot(persisted):throw('Save and review approved concession amounts before submission.')
            plans=get_table('Payment Plan')
            for plan_name in db.conn().execute(select(plans.c.name).where(plans.c.school_fee_bill==self.name)).scalars():
                plan=get_doc('Payment Plan',plan_name)
                if num(plan.total_amount)!=num(self.net_amount):throw('Review installment plan against net bill before submission.')
            prepare_submission(self,sf,term)
    def on_submit(self):
        from .erp_billing import create_draft_invoice
        create_draft_invoice(self)
    def before_cancel(self):
        from .erp_billing import guard_bill_cancellation
        lock_school(self);guard_bill_cancellation(self);self.status='Cancelled'
class Scholarship(Document):
    def validate(self):
        lock_school(self);link(self,'academic_session','Academic Session');unique(self,scholarship_name=self.scholarship_name)
        v=money(self.value)
        if self.basis=='Percentage' and v>100:throw('Percentage cannot exceed 100.')
def guard_one_off_charges(bill,enrollment):
    # One-off fee categories are reserved once per student in this school, across sessions.
    # Cancelled bills do not reserve the charge; the native cancellation guard protects ERP effects.
    categories=[r.fee_category for r in bill.items if not get_doc('Fee Category',r.fee_category).is_recurring]
    if not categories:return
    items=get_table('School Fee Bill Item');bills=get_table('School Fee Bill');structures=get_table('Student Fee Structure');enrollments=get_table('Student Enrollment')
    q=select(items.c.fee_category).select_from(items.join(bills,items.c.parent==bills.c.name).join(structures,bills.c.student_fee_structure==structures.c.name).join(enrollments,structures.c.enrollment==enrollments.c.name)).where(items.c.parenttype=='School Fee Bill',items.c.parentfield=='items',bills.c.school==bill.school,bills.c.name!=bill.name,bills.c.docstatus!=2,enrollments.c.student==enrollment.student,items.c.fee_category.in_(categories))
    if db.conn().execute(q).first():throw('One-off charge already reserved or billed for this student; review existing bill.')

def concession_snapshot(bill):
    return (bill.approved_concession, num(bill.concession_amount or 0),num(bill.net_amount or 0),[(num(r.concession_amount or 0),num(r.net_amount or 0)) for r in bill.items])

def apply_concession(bill):
    t=get_table('Fee Concession')
    records=db.conn().execute(select(t.c.name,t.c.docstatus).where(t.c.school_fee_bill==bill.name,t.c.docstatus!=2)).all()
    if len(records)>1:throw('Multiple active concessions require review.')
    approved=None
    if records and records[0].docstatus==1:approved=get_doc('Fee Concession',records[0].name)
    amount=num(approved.requested_amount) if approved else Decimal(0)
    gross=num(bill.total_amount)
    if amount<0 or amount>gross:throw('Invalid approved concession amount.')
    bill.approved_concession=approved.name if approved else None
    bill.concession_amount=amount;bill.net_amount=gross-amount
    # Cumulative proportional allocation, rounded down at each boundary; the final line absorbs the exact residual.
    cumulative=Decimal(0);allocated=Decimal(0)
    for row in bill.items:
        value=money(row.amount);cumulative+=value
        target=(amount*cumulative/gross).quantize(Decimal('.01'),rounding=ROUND_DOWN)
        row.concession_amount=target-allocated;row.net_amount=value-row.concession_amount;allocated=target
    if allocated!=amount or any(num(r.net_amount)<0 for r in bill.items):throw('Concession allocation failed.')

class FeeConcession(Document):
    def validate(self):
        b=derive(self,'school_fee_bill','School Fee Bill');s=link(self,'scholarship','Scholarship');t=get_doc('Academic Term',b.academic_term);same_session(t.academic_session,s.academic_session)
        if b.docstatus!=0:throw('Concessions may only be proposed against draft bills; use a controlled ERP correction for posted fees.')
        immutable(self,('school_fee_bill','scholarship'))
        table=get_table(self.doctype)
        if db.conn().execute(select(table.c.name).where(table.c.school_fee_bill==b.name,table.c.name!=self.name,table.c.docstatus!=2)).first():throw('Duplicate active concession.')
        v=money(s.value);total=num(b.total_amount)
        calculated=(total*v/100).quantize(Decimal('.01')) if s.basis=='Percentage' else v
        if calculated>total:throw('Concession exceeds bill.')
        old=getattr(self,'_old',None) or {}
        from velora.workflows import managed_state_fields
        moving=bool(old) and any(old.get(k)!=self.get(k) for k in managed_state_fields(self.doctype))
        if moving and num(old.get('requested_amount') or 0)!=calculated:throw('Concession amount changed; save and review before approval.')
        if self.docstatus==1:
            if moving:throw('Use native workflow actions before submitting the concession.')
            if num(old.get('requested_amount') or 0)!=calculated or old.get('reason')!=self.reason:throw('Save and review the concession before submission.')
        self.requested_amount=calculated
        self.status='Approved' if self.docstatus==1 else 'Draft'
    def before_cancel(self):
        lock_school(self)
        b=get_doc('School Fee Bill',self.school_fee_bill)
        if b.docstatus==1:
            from .erp_billing import guard_bill_cancellation
            guard_bill_cancellation(b)
            # Native incoming link requires concession cancellation before bill cancellation.
            # Invoice creation is refused while the source concession is cancelled.
        self.status='Cancelled'

class PaymentPlan(Document):
    def validate(self):
        b=derive(self,'school_fee_bill','School Fee Bill');unique(self,school_fee_bill=b.name);total=sum((money(r.amount) for r in self.installments or []),Decimal(0))
        if b.docstatus==2:throw('Cannot plan payments against a cancelled bill.')
        if b.docstatus==0:
            apply_concession(b)
            target=num(b.net_amount)
        else:
            if b.approved_concession and get_doc('Fee Concession',b.approved_concession).docstatus!=1:throw('Resolve cancellation of the submitted fee bill before changing installments.')
            target=num(b.net_amount if b.approved_concession else (b.net_amount or b.total_amount))
        if target==0:throw('A fully waived bill does not require a payment plan.')
        if total!=target:throw('Installments must equal net bill after approved concession.')
        if len({r.due_date for r in self.installments})!=len(self.installments):throw('Duplicate installment date.')
        self.total_amount=total
class LibraryBook(Document):
    def validate(self):lock_school(self)
class LibraryBookCopy(Document):
    def validate(self):derive(self,'library_book','Library Book');unique(self,barcode=self.barcode)
class LibraryTransaction(Document):
    def validate(self):
        c=derive(self,'book_copy','Library Book Copy');link(self,'student','Student');within(self.due_date,self.issue_date,None)
        if self.return_date:within(self.return_date,self.issue_date,None)
        immutable(self,('book_copy','student','issue_date'))
        t=get_table(self.doctype)
        # A completed historical loan must not overlap another loan either.
        q=select(t.c.name).where(t.c.book_copy==c.name,t.c.name!=self.name,or_(t.c.return_date.is_(None),t.c.return_date>=self.issue_date))
        if self.return_date:q=q.where(t.c.issue_date<=self.return_date)
        if db.conn().execute(q).first():throw('Copy already on loan during requested dates.')
class TransportRoute(Document):
    def validate(self):
        validate_master(self,'route_name');link(self,'campus','Campus');positive(self.capacity);names=set();seq=set()
        for r in self.stops or []:
            if not r.stop_name.strip() or r.stop_name in names or r.sequence in seq or r.sequence<1:throw('Invalid or duplicate stop.')
            names.add(r.stop_name);seq.add(r.sequence)
        if not names:throw('Enter route stops.')
class StudentTransportAssignment(Document):
    def validate(self):
        e=derive(self,'enrollment','Student Enrollment');r=link(self,'transport_route','Transport Route');c=get_doc('Class',e.school_class)
        if c.campus!=r.campus:throw('Route campus mismatch.')
        stops={s.stop_name for s in r.stops or []}
        if self.pickup_stop_name not in stops or self.drop_stop_name not in stops:throw('Select configured stops.')
        unique(self,enrollment=e.name)
        t=get_table(self.doctype);en=get_table('Student Enrollment');count=db.conn().execute(select(func.count()).select_from(t.join(en,t.c.enrollment==en.c.name)).where(t.c.transport_route==r.name,t.c.name!=self.name,en.c.academic_session==e.academic_session)).scalar_one()
        if count>=r.capacity:throw('Route capacity exceeded.')
class Hostel(Document):
    def validate(self):validate_master(self,'hostel_name');link(self,'campus','Campus')
class HostelRoom(Document):
    def validate(self):derive(self,'hostel','Hostel');positive(self.capacity);unique(self,hostel=self.hostel,room_number=self.room_number)
class HostelAllocation(Document):
    def validate(self):
        e=derive(self,'enrollment','Student Enrollment');r=link(self,'hostel_room','Hostel Room');h=get_doc('Hostel',r.hostel);s=get_doc('Student',e.student);c=get_doc('Class',e.school_class)
        if c.campus!=h.campus or (h.gender_type!='Mixed' and {'Boys':'Male','Girls':'Female'}[h.gender_type]!=s.gender):throw('Hostel eligibility mismatch.')
        within(self.check_in_date,e.start_date,e.end_date or get_doc('Academic Session',e.academic_session).end_date)
        if self.check_out_date:within(self.check_out_date,self.check_in_date,e.end_date or get_doc('Academic Session',e.academic_session).end_date)
        immutable(self,('enrollment','hostel_room','check_in_date'))
        t=get_table(self.doctype);end=self.check_out_date or get_doc('Academic Session',e.academic_session).end_date
        from sqlalchemy import or_
        q=select(func.count()).select_from(t).where(t.c.name!=self.name,t.c.check_in_date<=end,or_(t.c.check_out_date.is_(None),t.c.check_out_date>=self.check_in_date))
        if db.conn().execute(q.where(t.c.enrollment==e.name)).scalar_one():throw('Overlapping allocation.')
        if db.conn().execute(q.where(t.c.hostel_room==r.name)).scalar_one()>=r.capacity:throw('Room capacity exceeded.')
class StudentMedicalProfile(Document):
    def validate(self):derive(self,'student','Student');unique(self,student=self.student)
class ClinicVisit(Document):
    def validate(self):derive(self,'student','Student')
class DisciplineCategory(Document):
    def validate(self):
        validate_master(self,'category_name')
        old=getattr(self,'_old',None) or {}
        if old and bool(old.get('is_recurring'))!=bool(self.is_recurring):
            lines=get_table('School Fee Bill Item')
            if db.conn().execute(select(lines.c.name).where(lines.c.fee_category==self.name)).first():throw('Fee recurrence cannot change after billing; create a new category.')
class DisciplinaryIncident(Document):
    def validate(self):
        derive(self,'student','Student');link(self,'discipline_category','Discipline Category')
        if self.status!='Draft':throw('Disciplinary decisions are not enabled.')
class SchoolActivity(Document):
    def validate(self):lock_school(self);link(self,'campus','Campus')
class ActivityParticipation(Document):
    def validate(self):
        a=derive(self,'school_activity','School Activity');link(self,'student','Student');unique(self,school_activity=a.name,student=self.student)
class MealPlan(Document):
    def validate(self):derive(self,'academic_term','Academic Term');unique(self,academic_term=self.academic_term,plan_name=self.plan_name)
class StudentMealEnrollment(Document):
    def validate(self):
        e=derive(self,'enrollment','Student Enrollment');p=link(self,'meal_plan','Meal Plan');same_session(get_doc('Academic Term',p.academic_term).academic_session,e.academic_session);unique(self,enrollment=e.name,meal_plan=p.name)
