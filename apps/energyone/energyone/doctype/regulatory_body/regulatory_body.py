from velora import Document, throw

class RegulatoryBody(Document):
    def validate(self):
        self.body_name = (self.body_name or "").strip()
        if not self.body_name:
            throw("Body Name is required.")
        if self.country_code:
            self.country_code = self.country_code.strip().upper()
            if len(self.country_code) != 2 or not self.country_code.isalpha():
                throw("Country Code must be an ISO 3166-1 alpha-2 code.")
