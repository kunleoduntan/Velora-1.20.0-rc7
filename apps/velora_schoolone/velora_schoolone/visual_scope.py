"""Read-only academic report dimensions; reject inconsistent school selections."""
from velora import get_doc, throw


def academic_scope(filters):
    school=get_doc('School',filters['school']).name
    for field,dt in [('academic_session','Academic Session'),('academic_term','Academic Term'),('campus','Campus'),('school_class','Class')]:
        if filters.get(field) and get_doc(dt,filters[field]).school!=school:throw(f'{dt} must belong to selected school.')
    term=filters.get('academic_term')
    if term and filters.get('academic_session') and get_doc('Academic Term',term).academic_session!=filters['academic_session']:throw('Term must belong to selected session.')
    if filters.get('school_class'):
        cl=get_doc('Class',filters['school_class'])
        if filters.get('campus') and cl.campus!=filters['campus']:throw('Class must belong to selected campus.')
        if filters.get('academic_session') and cl.academic_session!=filters['academic_session']:throw('Class must belong to selected session.')
        if term and cl.academic_session!=get_doc('Academic Term',term).academic_session:throw('Class must belong to term session.')
    return school,term


def class_in_scope(name,school,filters):
    cl=get_doc('Class',name)
    if cl.school!=school:throw('Cross-school class reference.')
    return not any(filters.get(k) and filters[k]!=cl.get(f) for k,f in [('school_class','name'),('campus','campus'),('academic_session','academic_session')])
