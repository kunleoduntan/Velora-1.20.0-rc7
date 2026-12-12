"""Administrator-only academic preparation. No official publication or automated approvals."""
from datetime import time
import json
from decimal import Decimal
from velora import Document, get_doc, throw, db
from velora.db.tables import get_table
from sqlalchemy import select, func
from .lifecycle import lock_school, link, unique, overlap
from .foundation import validate_master

def derive(doc, field, dt):
    obj=get_doc(dt,doc.get(field));doc.school=obj.school;lock_school(doc);return obj

def term_for(doc, term, cls):
    if term.academic_session!=cls.academic_session:throw('Term and class session mismatch.')

def enrollment(doc, term=None):
    e=derive(doc,'enrollment','Student Enrollment')
    if doc.get('student') and doc.student!=e.student:throw('Student and enrollment mismatch.')
    if term and e.academic_session!=term.academic_session:throw('Enrollment session mismatch.')
    return e

def within(day,start,end):
    if day<start or (end and day>end):throw('Date outside permitted range.')

def children(doc, key, field, dt):
    seen=set()
    for row in doc.get(key) or []:
        name=row.get(field)
        if not name or name in seen:throw('Missing or duplicate '+field)
        obj=get_doc(dt,name)
        if obj.school!=doc.school:throw('Cross-school child reference.')
        seen.add(name);yield row,obj

def num(v):
    try:n=Decimal(str(v))
    except Exception:throw('Invalid numeric value.')
    if not n.is_finite():throw('Nonfinite numeric value.')
    return n

class StudentEnrollment(Document):
    def validate(self):
        s=derive(self,'student','Student');c=link(self,'school_class','Class');sec=link(self,'class_section','Class Section');self.academic_session=c.academic_session
        session=link(self,'academic_session','Academic Session');within(self.start_date,session.start_date,session.end_date)
        if self.end_date:within(self.end_date,self.start_date,session.end_date)
        if sec and sec.school_class!=c.name:throw('Section must belong to class.')
        if c.campus!=s.campus:throw('Enrollment campus must match student campus.')
        if self.start_date<s.admission_date:throw('Enrollment predates admission.')
        if s.status!='Active':throw('Student must be active.')
        unique(self,student=s.name,academic_session=session.name)
        # A conservative seat reservation for the entire session; transfers are not yet enabled.
        t=get_table(self.doctype)
        for f,obj in [('school_class',c),('class_section',sec)]:
            if obj and obj.capacity:
                count=db.conn().execute(select(func.count()).select_from(t).where(t.c[f]==obj.name,t.c.name!=self.name)).scalar_one()
                if count>=obj.capacity:throw('Class or section capacity exceeded.')
        old=getattr(self,'_old',None) or {}
        if old and any(old.get(f)!=self.get(f) for f in ('student','school_class','class_section','academic_session','start_date','end_date')):throw('Enrollment changes require a future controlled transfer action.')

    def after_insert(self):
        # Latest registered academic session, not a wall-clock "today" projection.
        # A historical insertion must never move the student backwards.
        student=get_doc('Student',self.student)
        target=get_doc('Academic Session',self.academic_session)
        current=get_doc('Academic Session',student.current_academic_session) if student.current_academic_session else None
        if current and current.start_date>target.start_date:
            return
        student.current_academic_session=self.academic_session
        student.current_class=self.school_class
        student.current_section=self.class_section
        student.save()

class Subject(Document):
    def validate(self):
        validate_master(self,'subject_code');list(children(self,'school_levels','school_level','School Level'))
class TimetablePeriod(Document):
    def validate(self):
        validate_master(self,'period_name');unique(self,sequence=self.sequence)
        try:a,b=time.fromisoformat(self.start_time),time.fromisoformat(self.end_time)
        except ValueError:throw('Use HH:MM time format.')
        if a>=b or self.sequence<1:throw('Invalid period time or sequence.')
        self.start_time=a.strftime('%H:%M:%S');self.end_time=b.strftime('%H:%M:%S')
        if getattr(self,'_old',None):
            entries=get_table('Class Timetable Entry'); headers=get_table('Class Timetable')
            if db.conn().execute(select(entries.c.name).select_from(entries.join(headers,entries.c.class_timetable==headers.c.name)).where(entries.c.timetable_period==self.name,headers.c.docstatus==1)).first():
                throw('Cancel published timetables before editing their periods.')
class ClassTimetable(Document):
    def validate(self):
        sec=derive(self,'class_section','Class Section');cls=get_doc('Class',sec.school_class);term=link(self,'academic_term','Academic Term');term_for(self,term,cls)
        headers=get_table(self.doctype); entries=get_table('Class Timetable Entry')
        if db.conn().execute(select(headers.c.name).where(headers.c.name!=self.name,headers.c.class_section==sec.name,headers.c.academic_term==term.name,headers.c.docstatus!=2)).first():throw('An active timetable already exists for this class section and term.')
        old=getattr(self,'_old',None) or {}
        if old and any(old.get(k)!=self.get(k) for k in ('class_section','academic_term')) and db.conn().execute(select(entries.c.name).where(entries.c.class_timetable==self.name)).first():throw('Timetable identity cannot change after entries exist.')
        self.status='Published' if self.docstatus==1 else 'Draft'
        if self.docstatus==0:self.published_schedule=self.schedule_snapshot()
    def before_submit(self):
        from velora.workflows import managed_state_fields
        if any(self._old.get(k)!=self.get(k) for k in managed_state_fields(self.doctype)):throw('Save workflow changes through native approval actions before publication.')
        if any(self._old.get(k)!=self.get(k) for k in ('class_section','academic_term','description')):throw('Save and review the draft before publication.')
        snapshot=self.schedule_snapshot()
        if not json.loads(snapshot):throw('Add timetable entries before publication.')
        if snapshot!=self._old.get('published_schedule'):throw('Timetable entries changed; save and review the draft before publication.')
        self.published_schedule=snapshot
    def schedule_snapshot(self):
        entries=get_table('Class Timetable Entry')
        names=db.conn().execute(select(entries.c.name).where(entries.c.class_timetable==self.name).order_by(entries.c.name)).scalars().all()
        sec=get_doc('Class Section',self.class_section);cls=get_doc('Class',sec.school_class);term=get_doc('Academic Term',self.academic_term);grade=get_doc('School Grade',cls.school_grade)
        rows=[]
        for name in names:
            row=get_doc('Class Timetable Entry',name);row.validate()
            period=get_doc('Timetable Period',row.timetable_period);subject=get_doc('Subject',row.subject)
            rows.append(dict(entry=row.name,teacher=row.teacher,term=term.term_name,term_id=term.name,term_start=str(term.start_date),term_end=str(term.end_date),grade=grade.grade_name,grade_id=grade.name,section=sec.section_name,section_id=sec.name,class_id=cls.name,day=row.day_of_week,period_id=period.name,start=str(period.start_time),end=str(period.end_time),subject=subject.subject_name,subject_id=subject.name,room=row.room or '',status='Published'))
        return json.dumps(rows,ensure_ascii=False)
    def before_cancel(self):
        lock_school(self);self.status='Cancelled'
class ClassTimetableEntry(Document):
    def validate(self):
        tt=derive(self,'class_timetable','Class Timetable');tt=get_doc('Class Timetable',tt.name)
        if tt.docstatus!=0:throw('Entries of published or cancelled timetables cannot change.')
        old=getattr(self,'_old',None) or {}
        if old and old.get('class_timetable')!=self.class_timetable:throw('Timetable entry cannot move between timetables.')
        period=link(self,'timetable_period','Timetable Period');subject=link(self,'subject','Subject');teacher=link(self,'teacher','Teacher')
        if period.is_break or teacher.status!='Active':throw('Invalid teaching period or teacher.')
        if subject.name not in {r.get('subject') for r in teacher.subjects or []}:throw('Teacher not allocated to subject.')
        t=get_table(self.doctype);h=get_table('Class Timetable');p=get_table('Timetable Period')
        q=select(t.c.name).select_from(t.join(h,t.c.class_timetable==h.c.name).join(p,t.c.timetable_period==p.c.name)).where(t.c.name!=self.name,h.c.academic_term==tt.academic_term,h.c.docstatus!=2,t.c.day_of_week==self.day_of_week,p.c.start_time<period.end_time,p.c.end_time>period.start_time)
        from sqlalchemy import or_
        conflicts=[t.c.teacher==teacher.name,h.c.class_section==tt.class_section]
        if self.room:conflicts.append(t.c.room==self.room)
        if db.conn().execute(q.where(or_(*conflicts))).first():throw('Timetable teacher, section or room conflict.')
    def before_delete(self):
        tt=derive(self,'class_timetable','Class Timetable');tt=get_doc('Class Timetable',tt.name)
        if tt.docstatus!=0:throw('Published or cancelled timetable entries cannot be deleted.')
class StudentAttendance(Document):
    def validate(self):
        e=enrollment(self);term=link(self,'academic_term','Academic Term');term_for(self,term,get_doc('Class',e.school_class));within(self.attendance_date,term.start_date,term.end_date);within(self.attendance_date,e.start_date,e.end_date)
        self.set('class',e.school_class);self.section=e.class_section;self.period=(self.period or 'Daily').strip();unique(self,student=e.student,attendance_date=self.attendance_date,period=self.period)
        from velora.permissions import get_session
        self.marked_by=get_session().user
class AssessmentType(Document):
    def validate(self):validate_master(self,'type_name')
class GradingScale(Document):
    def validate(self):
        validate_master(self,'scale_name')
        if self.is_default:unique(self,is_default=1)
        if getattr(self,'_old',None):
            plans=get_table('Assessment Plan'); results=get_table('Assessment Result')
            if db.conn().execute(select(results.c.name).select_from(results.join(plans,results.c.assessment_plan==plans.c.name)).where(plans.c.grading_scale==self.name)).first():
                throw('Grading scale cannot be edited after results exist; create a new scale.')
        ranges=sorted((num(r.min_score),num(r.max_score)) for r in self.intervals or [])
        if not ranges or ranges[0][0]!=0 or ranges[-1][1]!=100:throw('Scale must cover 0 through 100.')
        for i,(a,b) in enumerate(ranges):
            if a>=b or a<0 or b>100 or (i and a!=ranges[i-1][1]):throw('Scale intervals must be contiguous and nonoverlapping (upper bound exclusive except 100).')
class AssessmentPlan(Document):
    def validate(self):
        c=derive(self,'class','Class');term=link(self,'academic_term','Academic Term');term_for(self,term,c);link(self,'subject','Subject');link(self,'grading_scale','Grading Scale');unique(self,**{'class':c.name,'subject':self.subject,'academic_term':term.name})
        total=Decimal(0)
        for r,_ in children(self,'components','assessment_type','Assessment Type'):
            m,w=num(r.max_score),num(r.weight_percentage)
            if m<=0 or w<=0:throw('Positive maximum and weight required.')
            total+=w
        if total!=100:throw('Assessment weights must total 100%.')
        self.total_weight=float(total)
        if getattr(self,'_old',None):
            t=get_table('Assessment Result')
            if db.conn().execute(select(t.c.name).where(t.c.assessment_plan==self.name)).first():
                throw('Assessment plan cannot be edited after results exist; controlled revision required.')
class AssessmentResult(Document):
    def validate(self):
        e=enrollment(self);plan=link(self,'assessment_plan','Assessment Plan');term=link(plan,'academic_term','Academic Term')
        if plan.get('class')!=e.school_class or term.academic_session!=e.academic_session:throw('Assessment plan does not match enrollment.')
        if e.start_date>term.end_date or (e.end_date and e.end_date<term.start_date):throw('Enrollment does not overlap assessment term.')
        if getattr(self,'_old',None):
            cards=get_table('Report Card'); rows=get_table('Report Card Subject')
            if db.conn().execute(select(cards.c.name).select_from(cards.join(rows,cards.c.name==rows.c.parent)).where(cards.c.docstatus==1,rows.c.assessment_result==self.name)).first():
                throw('Assessment result is referenced by a published report card; cancel the card before correction.')
            if any(self._old.get(f)!=self.get(f) for f in ('student','enrollment','assessment_plan')):throw('Assessment source identity cannot change.')
        self.subject=plan.subject;self.academic_term=term.name;unique(self,student=e.student,assessment_plan=plan.name)
        components={r.assessment_type:r for r in plan.components};seen=set();total=Decimal(0)
        for r in self.components or []:
            k=r.assessment_type
            if k in seen or k not in components:throw('Unexpected or duplicate assessment component.')
            seen.add(k);p=components[k];score=num(r.score_obtained);m=num(p.max_score);w=num(p.weight_percentage)
            if not 0<=score<=m:throw('Score outside allowed range.')
            r.max_score=float(m);r.weight_percentage=float(w);r.weighted_score=float(score/m*w);total+=score/m*w
        if seen!=set(components):throw('Enter all assessment components.')
        self.total_score=float(total);self.grade=''
        for r in get_doc('Grading Scale',plan.grading_scale).intervals:
            if num(r.min_score)<=total<num(r.max_score) or total==100==num(r.max_score):self.grade=r.grade_letter;break
class ReportCard(Document):
    def validate(self):
        e=enrollment(self);term=link(self,'academic_term','Academic Term');term_for(self,term,get_doc('Class',e.school_class));self.set('class',e.school_class);self.section=e.class_section
        t=get_table(self.doctype)
        if db.conn().execute(select(t.c.name).where(t.c.name!=self.name,t.c.student==e.student,t.c.academic_term==term.name,t.c.docstatus!=2)).first():throw('An active report card already exists for this student and term.')
        self.status='Published' if self.docstatus==1 else 'Draft'
        scores=[];seen=set()
        for r in self.subjects or []:
            result=get_doc('Assessment Result',r.assessment_result)
            if result.school!=e.school or result.enrollment!=e.name or result.student!=e.student or result.academic_term!=term.name or result.subject!=r.subject or result.subject in seen:throw('Invalid or duplicate result.')
            seen.add(result.subject);r.score=result.total_score;r.grade=result.grade;scores.append(num(r.score))
        self.overall_average=float(sum(scores)/len(scores)) if scores else 0;self.overall_grade='';self.class_position=None;self.days_present=None;self.days_absent=None
        if getattr(self,'_old',None):
            from velora.workflows import managed_state_fields
            moving=any(self._old.get(k)!=self.get(k) for k in managed_state_fields(self.doctype))
            if moving or self.docstatus==1:
                saved=get_doc(self.doctype,self.name)
                snapshot=lambda card:[(r.subject,r.assessment_result,num(r.score),r.grade,r.subject_teacher_comment or '') for r in card.subjects or []]
                if snapshot(self)!=snapshot(saved) or any(self.get(k)!=saved.get(k) for k in ('student','enrollment','academic_term','teacher_comment','principal_comment')):throw('Report card content changed; save and review the draft before approval or publication.')
        if self.docstatus==1:
            plans=get_table('Assessment Plan')
            expected=set(db.conn().execute(select(plans.c.subject).where(plans.c['class']==e.school_class,plans.c.academic_term==term.name)).scalars())
            if not expected or seen!=expected:throw('Publication requires results for every configured subject assessment plan.')
    def before_submit(self):
        from velora.workflows import managed_state_fields
        for field in managed_state_fields(self.doctype):
            if self._old.get(field)!=self.get(field):throw('Save workflow changes through native approval actions before submission.')
    def before_cancel(self):
        lock_school(self);self.status='Cancelled'
class NurseryObservation(Document):
    def validate(self):
        e=enrollment(self);term=link(self,'academic_term','Academic Term');c=get_doc('Class',e.school_class);term_for(self,term,c);g=get_doc('School Grade',c.school_grade);level=get_doc('School Level',g.school_level)
        if level.level_name!='Nursery':throw('Observation is restricted to nursery enrollment.')
        link(self,'teacher','Teacher');within(self.observation_date,term.start_date,term.end_date);within(self.observation_date,e.start_date,e.end_date)
class QuestionBank(Document):
    def validate(self):validate_master(self,'bank_name');link(self,'subject','Subject')
class Question(Document):
    def validate(self):
        derive(self,'question_bank','Question Bank')
        if num(self.marks)<=0:throw('Marks must be positive.')
        if self.question_type in ('Multiple Choice','True/False'):
            opts=self.options or []
            if len(opts)<2 or sum(bool(r.is_correct) for r in opts)!=1 or len({r.option_text.strip().casefold() for r in opts})!=len(opts):throw('Provide distinct choices with exactly one correct answer.')
            if self.question_type=='True/False' and {r.option_text.strip().casefold() for r in opts}!={'true','false'}:throw('True/False choices required.')
        elif not (self.correct_answer or '').strip():throw('Provide model answer.')
class LearningQuiz(Document):
    def validate(self):
        derive(self,'subject','Subject');sec=link(self,'class_section','Class Section');term=link(self,'academic_term','Academic Term');total=Decimal(0)
        if sec and term:term_for(self,term,get_doc('Class',sec.school_class))
        if self.status!='Draft':throw('Quiz delivery is not enabled.')
        for r,q in children(self,'questions','question','Question'):
            bank=get_doc('Question Bank',q.question_bank)
            if bank.subject and bank.subject!=self.subject:throw('Question subject mismatch.')
            r.marks=q.marks;total+=num(q.marks)
        self.total_marks=float(total)
        if any(x is not None and x<0 for x in (self.time_limit_minutes,self.max_attempts)):throw('Negative quiz limits not permitted.')
class LearningResource(Document):
    def validate(self):
        lock_school(self);link(self,'subject','Subject');link(self,'school_level','School Level');link(self,'created_by_teacher','Teacher')
        if self.is_published:throw('Resource publication is not enabled.')
class LearningLesson(Document):
    def validate(self):
        derive(self,'subject','Subject');link(self,'school_grade','School Grade');link(self,'academic_term','Academic Term');link(self,'created_by_teacher','Teacher');list(children(self,'resources','learning_resource','Learning Resource'))
        if self.status!='Draft':throw('Lesson publication is not enabled.')
class Assignment(Document):
    def validate(self):
        sec=derive(self,'class_section','Class Section');c=get_doc('Class',sec.school_class);term=link(self,'academic_term','Academic Term');term_for(self,term,c);link(self,'subject','Subject');link(self,'assigned_by','Teacher');within(self.assigned_date,term.start_date,term.end_date);within(self.due_date,self.assigned_date,term.end_date)
        if num(self.max_score or 0)<0 or self.status!='Draft':throw('Invalid assignment or publication not enabled.')
class AssignmentSubmission(Document):
    def validate(self):
        e=enrollment(self);a=link(self,'assignment','Assignment');t=get_doc('Academic Term',a.academic_term)
        if a.class_section!=e.class_section or t.academic_session!=e.academic_session:throw('Assignment enrollment mismatch.')
        unique(self,student=e.student,assignment=a.name)
        if self.status!='Not Submitted' or self.submission_date or self.score_obtained or self.text_submission or self.attachment:throw('Submission execution is not enabled in this preview.')
