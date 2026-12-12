from velora import Document, throw
from velora.permissions import get_session
from energyone.services.erp_adapter import validate_mapping, validate_live_mapping

class ERPIntegrationMapping(Document):
    def validate(self):
        if get_session().user != "Administrator":
            throw("Only Administrator may configure ERP integration mappings.")
        values = self.as_dict()
        try:
            validate_mapping(values)
        except ValueError as exc:
            throw(str(exc))
        live = validate_live_mapping(values)
        if self.is_active and not live["valid"]:
            throw(live["message"])
        self.validated = int(live["valid"])
        self.validation_message = live["message"]
