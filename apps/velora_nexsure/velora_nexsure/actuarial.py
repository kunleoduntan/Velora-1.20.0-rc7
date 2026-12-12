"""Non-posting actuarial scenarios; no assertion of IFRS 17 compliance."""
from decimal import Decimal as D
import re
from velora import Document, throw
from .underwriting import linked, day, key, money
from .claims import cash, required_text
from .controls import amount
from .life import integer

class ActuarialScenario(Document):
    def validate(self):
        if not self.is_new(): throw('Preserved scenario; create a new record for revisions')
        k=self.doctype
        self.processing_status='Scenario only - not approved valuation or accounting'
        required_text(self,'evidence_reference')
        if k in ('Actuarial Discount Curve','Claims Development Estimate','IFRS 17 Contract Group'):
            if not re.fullmatch('[A-Z]{3}', str(self.currency or '')): throw('Currency code required')
        if k=='Actuarial Discount Curve':
            day(self.valuation_date); seen=set()
            for r in self.points or []:
                n=integer(r.year,'year',100)
                if not n or n in seen: throw('Unique positive annual tenor required')
                seen.add(n); amount(r.spot_rate_percent,'nonnegative spot rate',100)
            if not seen: throw('Curve points required')
        elif k=='Claims Development Estimate':
            date=day(self.valuation_date); cells={}
            for r in self.cells or []:
                y=integer(r.origin_year,'origin year',date.year); age=integer(r.development_year,'development year',100)
                if y<1900 or y+age>date.year or (y,age) in cells: throw('Invalid or duplicate triangle cell')
                cells[y,age]=cash(r.cumulative_paid,'cumulative paid')
            years=sorted({y for y,a in cells})
            if len(years)<2 or years!=list(range(years[0],years[-1]+1)) or years[-1]!=date.year: throw('Consecutive annual cohorts through valuation year required')
            if (date.month,date.day)!=(12,31): throw('Year-end valuation required')
            max_age=date.year-years[0]
            for y in years:
                ages=list(range(date.year-y+1))
                if sorted(a for yr,a in cells if yr==y)!=ages: throw('Complete triangular annual observations required')
                if any(cells[y,a]<cells[y,a-1] for a in ages[1:]): throw('Cumulative paid must not decrease in this model')
            factors=[]
            for a in range(max_age):
                eligible=[y for y in years if (y,a+1) in cells]; den=sum((cells[y,a] for y in eligible),D(0)); num=sum((cells[y,a+1] for y in eligible),D(0))
                if den<=0: throw('Positive development denominator required')
                factors.append(num/den)
            paid=ultimate=D(0)
            for y in years:
                age=date.year-y; latest=cells[y,age]; projected=latest
                for f in factors[age:]: projected*=f
                paid+=latest; ultimate+=money(projected)
            self.latest_paid=float(paid); self.estimated_ultimate=float(ultimate); self.estimated_unpaid=float(ultimate-paid)
            self.processing_status='Paid chain ladder - unpaid estimate includes reported and unreported claims; no tail'
        elif k=='IFRS 17 Contract Group':
            required_text(self,'portfolio_reference','group_reference'); day(self.cohort_start); day(self.cohort_end)
            if day(self.cohort_end)<day(self.cohort_start) or (day(self.cohort_end)-day(self.cohort_start)).days>365: throw('Cohort period must not exceed one year')
            if self.measurement_model not in ('GMM','PAA','VFA'): throw('Unsupported measurement model')
            if self.profitability_category not in ('Onerous','No significant possibility of becoming onerous','Other'): throw('Profitability category required')
        elif k=='IFRS 17 Initial Measurement':
            g=linked('IFRS 17 Contract Group',self.measurement_group); curve=linked('Actuarial Discount Curve',self.discount_curve)
            if g.measurement_model!='GMM': throw('Only simplified GMM initial scenario supported; PAA and VFA disabled')
            date=day(self.valuation_date)
            if not day(g.cohort_start)<=date<=day(g.cohort_end) or day(curve.valuation_date)!=date or curve.currency!=g.currency: throw('Group or curve date/currency mismatch')
            self.currency=g.currency; rates={r.year:amount(r.spot_rate_percent,'rate',100)/100 for r in curve.points}; seen=set(); pv_in=pv_out=D(0)
            for r in self.cashflows or []:
                n=integer(r.year,'year',100)
                if n in seen or (n and n not in rates): throw('Unique cashflow tenor and exact curve point required')
                seen.add(n); inflow=cash(r.expected_inflow,'expected inflow'); outflow=cash(r.expected_outflow,'expected outflow'); divisor=(1+rates[n])**n if n else D(1)
                pv_in+=inflow/divisor; pv_out+=outflow/divisor
            if not seen: throw('Cashflows required')
            pv_in=money(pv_in); pv_out=money(pv_out); ra=cash(self.documented_risk_adjustment,'risk adjustment'); net=pv_out-pv_in+ra
            self.pv_inflows=float(pv_in); self.pv_outflows=float(pv_out); self.net_fulfilment_cashflows=float(net); self.estimated_csm=float(max(D(0),-net)); self.estimated_initial_loss=float(max(D(0),net))
            self.processing_status='Simplified GMM inception scenario - no pre-recognition balances or prior cashflows; not IFRS 17 certification'
        else: throw('Unknown actuarial scenario')
    def before_delete(self): throw('Deletion disabled for preserved scenarios')
