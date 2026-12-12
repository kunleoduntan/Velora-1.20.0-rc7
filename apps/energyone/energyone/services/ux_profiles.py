"""Validation for navigation and workbench profile JSON configuration."""
import json
def _json_obj(raw,label):
 try: value=json.loads(raw or "{}")
 except (ValueError,TypeError): return None,[f"{label} must be valid JSON"]
 if not isinstance(value,dict): return None,[f"{label} must be an object"]
 return value,[]
def validate_navigation_items(items):
 errors=[]; seen=set()
 if not isinstance(items,list): return False,["navigation_items must be a list"]
 for i,item in enumerate(items):
  route=item.get("route","")
  if not route.startswith("#/app/"): errors.append(f"item {i}: route must be internal app route")
  label=item.get("label")
  if not label: errors.append(f"item {i}: label required")
  if label in seen: errors.append(f"item {i}: duplicate label")
  seen.add(label)
 return not errors,errors
def validate_workbench_profile(profile):
 errors=[]; widgets=profile.get("widgets",[])
 if not isinstance(widgets,list): errors.append("widgets must be list")
 else:
  codes=set()
  for i,w in enumerate(widgets):
   code=w.get("widget_code")
   if not code: errors.append(f"widget {i}: widget_code required")
   if code in codes: errors.append(f"widget {i}: duplicate widget_code")
   codes.add(code)
   if w.get("widget_type") not in {"Number Card","Chart","Report List","Alert List","Shortcut Group","Activity Feed"}: errors.append(f"widget {i}: invalid widget_type")
   width=w.get("layout_width",1)
   if not isinstance(width,int) or not 1<=width<=12: errors.append(f"widget {i}: layout_width must be 1..12")
 refresh=profile.get("refresh_seconds",60)
 if not isinstance(refresh,int) or refresh<15: errors.append("refresh_seconds must be integer >= 15")
 return not errors,errors
