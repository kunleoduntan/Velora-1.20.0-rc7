from velora import Document, throw

class ProjectRisk(Document):
    def validate(self):
        if self.probability in (None, "") and self.impact in (None, ""):
            self.risk_score = None
            return
        if self.probability not in range(1,6) or self.impact not in range(1,6):
            throw("Risk probability and impact must be integers from 1 to 5.")
        self.risk_score = self.probability * self.impact
