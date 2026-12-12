from velora import Document, throw

LEVELS = {"Low": 1, "Medium": 2, "High": 3, "Critical": 4}

def risk_rating(probability, impact):
    if probability not in LEVELS or impact not in LEVELS:
        throw("Select a valid risk probability and impact.")
    score = LEVELS[probability] * LEVELS[impact]
    return score, "Critical" if score >= 12 else "High" if score >= 8 else "Medium" if score >= 4 else "Low"

class RiskRegister(Document):
    def validate(self):
        self.risk_score, self.risk_level = risk_rating(self.probability, self.impact)
