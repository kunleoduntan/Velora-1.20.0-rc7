from velora import Document, throw
class ERPIntegrationHealthSnapshot(Document):
 def validate(self):
  nums=[int(self.pending_count or 0),int(self.failed_count or 0),int(self.retry_count or 0)]
  if min(nums)<0: throw("Integration counters cannot be negative.")
  if self.integration_status=="Healthy" and nums[1]>0: throw("Integration with failed events cannot be marked Healthy.")
  if self.integration_status=="Failed" and not (self.error_reference or self.remarks or "").strip(): throw("Failed integration snapshot requires error reference or remarks.")
  if self.last_success_at and self.last_failure_at and self.checked_at and max(self.last_success_at,self.last_failure_at)>self.checked_at: throw("Integration event timestamps cannot be later than snapshot time.")
  if self.reconciliation_status=="Differences" and not (self.reconciliation_reference or self.remarks or "").strip(): throw("Reconciliation differences require reference or remarks.")

