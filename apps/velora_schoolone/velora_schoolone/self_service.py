"""Read-only portal projection. No generic access to education DocTypes."""
from sqlalchemy import select
from velora import Document, get_doc, get_list, db, registry, throw
from velora.exceptions import PermissionDenied
from velora.portal import users, ensure
from .lifecycle import lock_school, link, unique

ROLE = {'Parent':'SchoolOne Parent','Student':'SchoolOne Student','Teacher':'SchoolOne Teacher','Applicant':'SchoolOne Applicant'}
FIELDS = {'Parent':('student','guardian'),'Student':('student',),'Teacher':('teacher',),'Applicant':('applicant',)}
TARGETS = {'student':'Student','guardian':'Guardian','teacher':'Teacher','applicant':'Applicant'}

class SchoolPortalAccess(Document):
    def validate(self):
        lock_school(self)
        required = FIELDS.get(self.portal_role)
        if not required or any(bool(self.get(f)) != (f in required) for f in TARGETS):
            throw('Select exactly the records required for this portal role.')
        if self.allow_fees and self.portal_role!='Parent':throw('Fee statement access is limited to verified parent grants.')
        if self.allow_results and self.portal_role not in ('Parent','Student'):throw('Result access is limited to parent and student grants.')
        if self.allow_attendance and self.portal_role not in ('Parent','Student'):throw('Attendance access is limited to parent and student grants.')
        if self.allow_application_status and self.portal_role!='Applicant':throw('Application status access is limited to applicant grants.')
        if self.allow_teacher_schedule and self.portal_role!='Teacher':throw('Schedule access is limited to teacher grants.')
        for f in required: link(self,f,TARGETS[f])
        ensure()
        account = db.conn().execute(select(users.c.id,users.c.roles,users.c.status).where(users.c.id==self.portal_user_id)).mappings().first()
        if not account or ROLE[self.portal_role] not in account['roles'] or (self.enabled and account['status']!='active'):
            throw('Select an existing portal identity with the correct role.')
        if self.portal_role=='Parent':
            student=get_doc('Student',self.student)
            if self.guardian not in {r.get('guardian') for r in student.guardians or []}:throw('Guardian relationship is missing.')
        unique(self,portal_user_id=self.portal_user_id,portal_role=self.portal_role,student=self.get('student'),guardian=self.get('guardian'),teacher=self.get('teacher'),applicant=self.get('applicant'))


def overview(user, params):
    # The framework authenticates the portal identity; never accept subject identifiers from the client.
    if not registry.exists('School Portal Access') or params != {}:
        raise PermissionDenied('SchoolOne portal resource unavailable.')
    if not user.get('id') or not any(r in user.get('roles',[]) for r in ROLE.values()):
        raise PermissionDenied('SchoolOne portal role required.')
    grants=get_list('School Portal Access',filters={'portal_user_id':user['id'],'enabled':1},fields=['name'],limit=1000,ignore_permissions=True)
    result=[]
    for row in grants:
        grant=get_doc('School Portal Access',row['name'],ignore_permissions=True)
        if ROLE.get(grant.portal_role) not in user['roles']:continue
        school=get_doc('School',grant.school,ignore_permissions=True)
        if school.disabled:continue
        role=grant.portal_role
        key=FIELDS[role][0]
        obj=get_doc(TARGETS[key],grant.get(key),ignore_permissions=True)
        if obj.school!=school.name:continue
        if role=='Parent':
            guardian=get_doc('Guardian',grant.guardian,ignore_permissions=True)
            if guardian.school!=school.name or guardian.name not in {r.get('guardian') for r in obj.guardians or []}:continue
        if role in ('Parent','Student') and obj.status!='Active':continue
        if role=='Teacher':
            if obj.status!='Active':continue
            if obj.employee and 'velora_erp' in registry.apps:
                # Narrow live eligibility check for this explicitly granted teacher.
                # Do not disclose the Employee document or employment details.
                if not registry.exists('Employee'):continue
                rows=get_list('Employee',filters={'name':obj.employee},fields=['employment_status','employee_name'],limit=1,ignore_permissions=True)
                if not rows or rows[0]['employment_status'] not in ('Active','Probation','Notice Period'):continue
                employee_name=rows[0]['employee_name']
            else:employee_name=obj.employee_name
        # Explicit allowlist: no contact details, birth dates, health, discipline, draft grades, or fees.
        profile={'role':role,'school':school.school_name,'display_name':employee_name if role=='Teacher' else obj.full_name}
        if role in ('Parent','Student') and grant.allow_attendance:
            # Bounded read-only projection, never disclose remarks or staff identity.
            records=get_list('Student Attendance',filters={'school':school.name,'student':obj.name},fields=['attendance_date','status','period'],order_by='attendance_date desc, name desc',limit=30,ignore_permissions=True)
            profile['attendance']=[{'date':str(r['attendance_date']),'status':r['status'],'period':r['period']} for r in records]
        if role in ('Parent','Student') and grant.allow_results:
            cards=get_list('Report Card',filters={'school':school.name,'student':obj.name,'docstatus':1},fields=['name'],order_by='creation desc, name desc',limit=10,ignore_permissions=True)
            profile['results']=[]
            for row in cards:
                card=get_doc('Report Card',row['name'],ignore_permissions=True)
                if card.docstatus!=1 or card.school!=school.name or card.student!=obj.name:continue
                term=get_doc('Academic Term',card.academic_term,ignore_permissions=True)
                profile['results'].append({'term':term.term_name,'session':term.academic_session,'average':card.overall_average,'subjects':[{'subject':get_doc('Subject',r.subject,ignore_permissions=True).subject_name,'score':r.score,'grade':r.grade} for r in card.subjects or []]})
        if role=='Parent' and grant.allow_fees:
            from .fee_statements import parent_invoice_rows
            from .erp_billing import erp_available
            if erp_available():profile['fee_invoices']=parent_invoice_rows(school.name,obj.name)
        if role=='Applicant' and grant.allow_application_status:
            profile['applications']=application_status(school.name,obj.name)
        if role=='Teacher' and grant.allow_teacher_schedule:
            profile['planned_schedule']=teacher_schedule(school.name,obj.name)
        result.append(profile)
    return {'profiles':result}


def application_status(school, applicant):
    # The grant and ownership have already been verified by overview.
    applications=get_list('Admission Application',filters={'school':school,'applicant':applicant},fields=['academic_session','application_date','status','applying_for_grade'],limit=20,order_by='application_date desc, name desc',ignore_permissions=True)
    result=[]
    for r in applications:
        session=get_doc('Academic Session',r['academic_session'],ignore_permissions=True)
        grade=get_doc('School Grade',r['applying_for_grade'],ignore_permissions=True)
        if session.school!=school or grade.school!=school:continue
        # Draft means application recorded, not acceptance or a published offer.
        result.append({'session':session.session_name,'grade':grade.grade_name,'date':str(r['application_date']),'status':'Enrolled' if r['status']=='Enrolled' else 'Application recorded'})
    return result


def teacher_schedule(school,teacher):
    # Own planning and published records only. Published rows use the reviewed snapshot.
    rows=get_list('Class Timetable Entry',filters={'school':school,'teacher':teacher},fields=['class_timetable','day_of_week','timetable_period','subject'],order_by='creation desc, name desc',limit=50,ignore_permissions=True)
    result=[]
    published_seen=set()
    for r in rows:
        timetable=get_doc('Class Timetable',r['class_timetable'],ignore_permissions=True)
        if timetable.school!=school or timetable.docstatus==2:continue
        if timetable.docstatus==1:
            if timetable.name in published_seen:continue
            published_seen.add(timetable.name)
            import json
            for item in json.loads(timetable.published_schedule or '[]'):
                if item.get('teacher')==teacher:result.append({k:item[k] for k in ('term','grade','section','day','start','end','subject','status')})
            continue
        section=get_doc('Class Section',timetable.class_section,ignore_permissions=True)
        cls=get_doc('Class',section.school_class,ignore_permissions=True)
        term=get_doc('Academic Term',timetable.academic_term,ignore_permissions=True)
        period=get_doc('Timetable Period',r['timetable_period'],ignore_permissions=True)
        subject=get_doc('Subject',r['subject'],ignore_permissions=True)
        grade=get_doc('School Grade',cls.school_grade,ignore_permissions=True)
        if not (timetable.school==section.school==cls.school==term.school==period.school==subject.school==grade.school==school) or term.academic_session!=cls.academic_session:continue
        if timetable.status!='Draft':continue
        result.append({'term':term.term_name,'grade':grade.grade_name,'section':section.section_name,'day':r['day_of_week'],'start':str(period.start_time),'end':str(period.end_time),'subject':subject.subject_name,'status':'Draft planning'})
    return result[:50]
