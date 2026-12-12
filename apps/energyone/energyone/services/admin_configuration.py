"""Validation helpers for administrative configuration and audit snapshots."""
import json
ALLOWED_TYPES={"Text","Integer","Decimal","Boolean","JSON","Reference"}
ALLOWED_SCOPES={"Global","Module","Facility","Role"}
def validate_setting(setting):
 errors=[]
 if not setting.get("setting_key"): errors.append("setting_key is required")
 if setting.get("setting_type") not in ALLOWED_TYPES: errors.append("invalid setting_type")
 if setting.get("setting_scope") not in ALLOWED_SCOPES: errors.append("invalid setting_scope")
 typ=setting.get("setting_type"); val=setting.get("setting_value")
 if typ=="Integer" and val not in (None,""):
  try: int(val)
  except (ValueError,TypeError): errors.append("setting_value must be integer")
 if typ=="Decimal" and val not in (None,""):
  try: float(val)
  except (ValueError,TypeError): errors.append("setting_value must be numeric")
 if typ=="Boolean" and val not in ("true","false","True","False",True,False,None,""): errors.append("setting_value must be boolean")
 if typ=="JSON" and val not in (None,""):
  try: json.loads(val)
  except (ValueError,TypeError): errors.append("setting_value must be valid JSON")
 if setting.get("sensitive_value"):
  if setting.get("setting_value"): errors.append("sensitive values must be stored through secret reference, not plaintext")
  if not setting.get("secret_reference"): errors.append("secret_reference required for sensitive setting")
 return not errors,errors
def validate_change_record(record):
 errors=[]
 for key in ("change_reference","configuration_type","configuration_reference","change_status","change_summary"):
  if not record.get(key): errors.append(f"{key} is required")
 if record.get("change_status")=="Applied" and not record.get("applied_at"): errors.append("applied_at required for Applied change")
 if record.get("sensitive_data_redacted") is not True: errors.append("sensitive data must be redacted")
 if record.get("change_status")=="Approved" and not record.get("approval_reference"): errors.append("Framework approval reference required")
 return not errors,errors
