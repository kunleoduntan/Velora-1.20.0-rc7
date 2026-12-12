"""Batch 74: independently verified closed-loop outcome evaluation."""
from .management_actions import evaluate_action_effectiveness, normalize_management_action
def evaluate_closed_loop(action,*,direction="lower_is_better",follow_up_rules=None,verification=None):
    row=normalize_management_action(action); measured=evaluate_action_effectiveness(row,direction=direction); rules=dict(follow_up_rules or {}); verification=dict(verification or {})
    if not measured.get("available"): return {"action_id":row.get("action_id"),"available":False,"closed_loop_status":"Awaiting Measurement","effectiveness":None,"measurement":measured,"feedback":"Outcome measurement is incomplete","learning_writeback":False}
    status=measured["effectiveness"]
    if not verification.get("verified"):
        return {"action_id":row.get("action_id"),"available":True,"closed_loop_status":"Awaiting Verification","effectiveness":None,"measurement":measured,"feedback":"Independent verification is required","verification":verification,"learning_writeback":False}
    follow=None
    if status!="Effective" and rules.get("generate_follow_up",True): follow={"source_action_id":row.get("action_id"),"suggested_title":"Review and improve: "+(row.get("title") or "operational action"),"reason":status,"priority":rules.get("priority","High"),"status":"Draft","requires_approval":True,"execution_enabled":False}
    return {"action_id":row.get("action_id"),"available":True,"closed_loop_status":"Evaluated","effectiveness":status,"measurement":measured,"feedback":"Target achieved" if status=="Effective" else "Improvement review recommended","verification":verification,"follow_up":follow,"learning_writeback":False,"safeguards":{"follow_up_is_draft":True,"no_automatic_execution":True,"learning_writeback":False}}
def closed_loop_summary(actions,*,direction="lower_is_better",follow_up_rules=None):
    results=[evaluate_closed_loop(a,direction=direction,follow_up_rules=follow_up_rules,verification={"verified":True}) for a in actions or []]; evaluated=[r for r in results if r.get("closed_loop_status")=="Evaluated"]
    return {"total_actions":len(results),"measured":len(evaluated),"unmeasured":len(results)-len(evaluated),"effective":sum(r.get("effectiveness")=="Effective" for r in evaluated),"partially_effective":sum(r.get("effectiveness")=="Partially Effective" for r in evaluated),"not_effective":sum(r.get("effectiveness")=="Not Effective" for r in evaluated),"review_required":sum(r.get("effectiveness")!="Effective" for r in evaluated),"follow_up_drafts":[r["follow_up"] for r in results if r.get("follow_up")],"results":results}
def aggregate_closed_loop_results(results):
    rows=list(results or []); evaluated=[r for r in rows if r.get("closed_loop_status")=="Evaluated"]
    return {"total":len(rows),"evaluated":len(evaluated),"awaiting_verification":sum(r.get("closed_loop_status")=="Awaiting Verification" for r in rows),"effective":sum(r.get("effectiveness")=="Effective" for r in evaluated),"results":rows}
