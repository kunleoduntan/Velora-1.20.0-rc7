"""Compatibility facade for embedded ERP adapter detection."""
from energyone.services.erp_adapter import detect_adapter

def detect_velora_erp():
    return detect_adapter()
