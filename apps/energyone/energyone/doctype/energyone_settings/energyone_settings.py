from velora import Document, throw
from energyone.services.integration_capabilities import detect_velora_erp

class EnergyOneSettings(Document):
    def validate(self):
        if (self.settings_key or "").strip().upper() != "ENERGYONE": throw("EnergyOne Settings is a singleton record; Settings Key must be ENERGYONE.")
        self.settings_key = "ENERGYONE"
        if int(self.volume_precision or 0) < 0 or int(self.volume_precision or 0) > 6: throw("Volume Precision must be between 0 and 6.")
        detection = detect_velora_erp()
        self.erp_integration_detected = 1 if detection["detected"] else 0
        self.erp_integration_status = detection["status"]
        self.erp_capabilities_summary = ", ".join(detection["capabilities"]) or "None detected"
        self.erp_last_detection = detection["detected_at"]
        if self.default_country_code:
            self.default_country_code = self.default_country_code.strip().upper()
            if len(self.default_country_code) != 2 or not self.default_country_code.isalpha(): throw("Default Country Code must be ISO 3166-1 alpha-2.")
