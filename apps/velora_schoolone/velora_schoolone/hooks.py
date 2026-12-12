app_name = 'velora_schoolone'
app_title = 'SchoolOne'
app_description = 'Native education management foundation'
required_apps = []
required_velora = '>=1.20.0rc7,<=1.20.0rc7'
after_install = 'velora_schoolone.setup.ensure_roles'
after_migrate = 'velora_schoolone.setup.ensure_roles'
app_hubs = [{'id':'schoolone-foundation','title':'SchoolOne','icon':'grid','blurb':'Nursery, primary and secondary education','groups':[{'name': 'Institution', 'doctypes': ['School', 'Campus', 'School Level', 'School Grade', 'School Settings', 'Academic Session', 'Academic Term'], 'reports': []}, {'name': 'Student and staff', 'doctypes': ['Student', 'Guardian', 'Teacher', 'Class', 'Class Section'], 'reports': []}, {'name': 'Admissions', 'doctypes': ['Admission Campaign', 'Applicant', 'Admission Application', 'Admission Offer'], 'reports': []}]}]

app_hubs[0]["groups"].extend([{'name': 'Academic planning', 'doctypes': ['Subject', 'Timetable Period', 'Class Timetable', 'Class Timetable Entry', 'Student Attendance'], 'reports': []}, {'name': 'Assessment', 'doctypes': ['Assessment Type', 'Grading Scale', 'Assessment Plan', 'Assessment Result', 'Report Card'], 'reports': []}, {'name': 'Digital learning', 'doctypes': ['Question Bank', 'Question', 'Learning Lesson', 'Learning Resource', 'Assignment', 'Assignment Submission', 'Learning Quiz'], 'reports': []}, {'name': 'Enrollment & nursery', 'doctypes': ['Student Enrollment', 'Nursery Observation'], 'reports': []}])

app_hubs[0]["groups"].extend([{'name': 'Fees and billing', 'doctypes': ['Fee Category', 'Fee Structure', 'Student Fee Structure', 'Fee Billing Schedule', 'School Fee Bill', 'Scholarship', 'Fee Concession', 'Payment Plan'], 'reports': []}, {'name': 'Student services', 'doctypes': ['Library Book', 'Library Book Copy', 'Library Transaction', 'Transport Route', 'Student Transport Assignment', 'Hostel', 'Hostel Room', 'Hostel Allocation', 'Student Medical Profile', 'Clinic Visit', 'Discipline Category', 'Disciplinary Incident', 'School Activity', 'Activity Participation', 'Meal Plan', 'Student Meal Enrollment'], 'reports': []}])

api_routes_provider = "velora_schoolone.api_routes"
app_hubs[0]["groups"].append({"name":"Self-service access", "doctypes":["School Portal Access"], "reports":[]})
app_hubs[0]["groups"].append({"name":"School management reports", "doctypes":[], "reports":['School Enrollment Register Summary', 'School Attendance Record Summary', 'School Draft Fee Billing Summary', 'School Admission Application Summary', 'School Library Loan Summary', 'School Transport Assignment Summary', 'School Hostel Allocation Summary']})
app_hubs[0]["overview"] = [{'id': 'student-records', 'kind': 'count', 'target': 'Student', 'label': 'Student records'}, {'id': 'admission-records', 'kind': 'count', 'target': 'Admission Application', 'label': 'Admission application records'}, {'id': 'draft-bills', 'kind': 'count', 'target': 'School Fee Bill', 'label': 'Fee bill records'}, {'id': 'library-loans', 'kind': 'count', 'target': 'Library Transaction', 'label': 'Library loan records'}]
app_hubs[0]["groups"].append({"name":"Supporting school records", "doctypes":[], "reports":[]})
scheduler_events = {'daily':['velora_schoolone.billing_automation.generate_daily']}
app_hubs[0]['groups'][-2]['reports'].append('School Draft Billing Readiness')

# Trusted optional ERP extension. No ERP runtime import in standalone mode.
erp_sales_invoice_sources = {'School Fee Bill': 'velora_schoolone.erp_billing.validate_invoice'}
doc_events = {'Sales Invoice': {'validate':'velora_schoolone.erp_billing.guard_invoice_source'}, 'School': {'after_insert':'velora_schoolone.starter.school_created'}}

app_hubs[0]["groups"][-2]["reports"].append("School Outstanding Fees")
app_hubs[0]['groups'][-2]['reports'].append('School Enrollment Integrity')

app_hubs[0]['groups'][-2]['reports'].extend(['School Fee Concession Register','School Published Academic Results'])

# Native visualisation closure: register additional read-only reports and honest record counters.
app_hubs[0]['groups'][-2]['reports'].extend(['School Nursery Observation Summary', 'School Admission Offer Summary', 'School Clinic Visit Summary', 'School Meal Enrollment Summary', 'School Published Subject Performance', 'School Published Teacher Workload', 'School Fee Settlement Position'])
app_hubs[0]['overview'].extend([
    {'id':'admissions-status','kind':'status','target':'Admission Application','label':'Applications by recorded status'},
    {'id':'attendance-status','kind':'status','target':'Student Attendance','label':'Attendance events by status'},
    {'id':'published-reports','kind':'metric','target':'Report Card','label':'Published report cards','operation':'count','unit':'cards','description':'Accessible submitted cards only, all schools and dates within the current company.','submitted_only':True},
    {'id':'published-timetables','kind':'metric','target':'Class Timetable','label':'Published timetables','operation':'count','unit':'timetables','description':'Accessible submitted schedules only, all schools and dates within the current company.','submitted_only':True},
])

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))
print_formats = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'print_formats.json').read_text(encoding='utf-8'))
erp_chart_packs = ['chart_packs/chart_pack.json']
# business-insight reports
for _hub in app_hubs[:1]:
    _hub['groups'].append({'name': 'Business insight reports', 'reports': ['School Fees Billed by Term', 'School Fees by Status', 'School Students by Class', 'School Admissions by Source', 'School Attendance by Class']})


# Long hub groups are split into named sections (rules: hub_sections.json).
from velora.hub_sections import sectionise as _sectionise
app_hubs = _sectionise(app_name, app_hubs, __import__("json").loads((__import__("pathlib").Path(__file__).parent / "hub_sections.json").read_text(encoding="utf-8")))
