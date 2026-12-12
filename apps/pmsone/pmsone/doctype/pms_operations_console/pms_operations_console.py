from velora import Document, get_doc
from pmsone.operations import immutable

class PMSOperationsConsole(Document):
    def validate(self):
        immutable(self, "property")
        get_doc("Hospitality Property", self.property)
