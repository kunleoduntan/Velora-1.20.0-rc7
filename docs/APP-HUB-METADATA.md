# Declaring a native application hub

In an installed app package, expose `app_hubs` in hooks.py. It can load a JSON file as EnergyOne does. Each hub uses this schema:

```python
app_hubs = [{
    "id": "operations", "title": "Operations", "blurb": "Daily operations",
    "icon": "activity", "color": "#0f766e", "new_tab": True,
    "groups": [{"name": "Daily records", "doctypes": ["Daily Record"], "reports": ["Daily Summary"]}]
}]
```

Use exact registered DocType/report names owned by that application. Hidden and child documents, absent resources, and resources not permitted for the current user are omitted. Hubs with no permitted items are hidden. IDs are namespaced by application; group names and resource assignments must be unique within a hub. Available icons: grid, activity, bank, box, chart, folder, clock, sheet, cart, bag, person, home. Colors are six-digit hex. `new_tab` defaults true; false preserves same-tab navigation. Destinations are constructed by Velora using existing form and report routes. Custom layout behavior, report authorization, export authorization and Excel generation remain with the framework. This contract does not register arbitrary custom React components or dashboard widgets.

No database schema change is needed for the hub metadata itself. Upgrade the framework frontend and backend together, and reload the installed app registry with normal migration/restart. Existing applications that do not declare hubs keep their previous navigation.

## v1.19.5: performance metrics

Overview allows up to 16 widgets per hub. `kind: metric` supports `operation: sum` or `count`, `unit`, `description`, optional `date_field` (Date/Datetime), `submitted_only`, and up to eight fixed `filters` (Select/Data/Link fields; equality or membership only). Sum requires `field` (Int/Float/Currency). Date ranges use inclusive UTC calendar days and default to the last 30 days. A metric must have a date field, fixed filter or submitted-only scope. Stale or incompatible metadata is omitted. Non-submitted-only metrics on submittable documents exclude cancelled records. Counts and sums use the existing permission-aware APIs; no new query engine is added. Null sum is displayed as unavailable numeric data, never zero. Fixed unit filters must be specified by the app for unit-dependent totals. Source register links are not filtered drilldowns. No new notification automation is introduced. Rebuild Desk before deployment.
