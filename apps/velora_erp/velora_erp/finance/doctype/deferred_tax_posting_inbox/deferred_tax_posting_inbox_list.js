velora.listview_settings["Deferred Tax Posting Inbox"] = {
  add_fields: ["status", "approval_status"],
  get_indicator(doc) { return [doc.status || "Pending Review", doc.status === "Posted" ? "green" : doc.status === "Rejected" || doc.status === "Superseded" ? "red" : "orange"]; }
};
