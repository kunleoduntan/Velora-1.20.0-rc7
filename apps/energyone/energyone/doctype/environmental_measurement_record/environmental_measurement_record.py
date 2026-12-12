from velora import Document, throw

def calculate_exceedance(value, operator, limit_value=None, lower_limit=None, upper_limit=None):
    if operator == "Maximum":
        if limit_value is None: throw("Maximum limit is required.")
        return value > limit_value
    if operator == "Minimum":
        if limit_value is None: throw("Minimum limit is required.")
        return value < limit_value
    if operator == "Range":
        if lower_limit is None or upper_limit is None: throw("Range requires both lower and upper limits.")
        if lower_limit > upper_limit: throw("Lower limit cannot exceed upper limit.")
        return value < lower_limit or value > upper_limit
    return False

class EnvironmentalMeasurementRecord(Document):
 def validate(self):
  if self.measured_value is not None and self.measured_value < 0: throw("Measured value cannot be negative.")
  self.exceedance=calculate_exceedance(self.measured_value, self.limit_operator, self.limit_value, self.lower_limit, self.upper_limit)
  if self.exceedance and not (self.exceedance_explanation or "").strip(): throw("Environmental limit exceedance requires explanation.")
  if self.quality_status == "Valid" and not self.reviewer_reference: throw("Valid reviewed measurements require reviewer reference.")
