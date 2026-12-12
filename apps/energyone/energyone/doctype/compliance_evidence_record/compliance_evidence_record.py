from velora import Document, throw
class ComplianceEvidenceRecord(Document):
 def validate(self):
  if self.verified and (not self.verified_by_reference or not self.verification_date): throw("Verified evidence requires verifier and verification date.")
