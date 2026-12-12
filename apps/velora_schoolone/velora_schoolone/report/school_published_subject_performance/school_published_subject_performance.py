from collections import defaultdict
from decimal import Decimal
from velora import get_doc, throw
from velora.reporting import Column, ReportBuilder
from velora_schoolone.report.school_published_academic_results.school_published_academic_results import execute as published_results
from velora_schoolone.visual_scope import academic_scope, class_in_scope


def execute(filters):
    school, term = academic_scope(filters)
    source = published_results({'school': school, 'academic_term': term})
    groups = defaultdict(list)
    for row in source.rows:
        if row.type != 'data': continue
        v = row.values
        if not v['class']: throw('Published report card class is missing.')
        if not class_in_scope(v['class'], school, filters): continue
        score = Decimal(str(v['score']))
        if not score.is_finite() or not 0 <= score <= 100: throw('Invalid published score; review the report card.')
        groups[(v['term'], v['class'], v['subject'])].append(score)
    rb = ReportBuilder('School Published Subject Performance', [Column('academic_term','Academic Term','Link'), Column('school_class','Class','Link'), Column('subject','Subject','Link'), Column('record_count','Published subject records','Int'), Column('average_score','Average score (%)','Float',total='none')])
    for (academic_term, cl, subj), scores in sorted(groups.items()):
        rb.row(dict(academic_term=academic_term,school_class=cl,subject=subj,record_count=len(scores),average_score=(sum(scores,Decimal(0))/len(scores)).quantize(Decimal('0.01'))),links={'academic_term':{'doctype':'Academic Term','name':academic_term},'school_class':{'doctype':'Class','name':cl},'subject':{'doctype':'Subject','name':subj}})
    return rb.build(summary=[{'label':'Published subject records','value':sum(len(scores) for scores in groups.values()),'fieldtype':'Int'}],notes=['Only published report-card subject records; each recorded score has equal weight within its group. Not a pass rate, a grade ranking, or a unique student count.'])
