"""Read-only submitted production analytics. Units are never implicitly converted."""
from collections import defaultdict
from decimal import Decimal
from velora import get_list, throw
from velora.reporting import ReportBuilder, Column


def rows(filters):
    conditions = [["docstatus", "=", 1]]
    for k, op in (("from_date", ">="), ("to_date", "<=")):
        if filters.get(k): conditions.append(["production_date", op, str(filters[k])])
    if filters.get("from_date") and filters.get("to_date") and filters["from_date"] > filters["to_date"]:
        throw("From Date cannot be after To Date.")
    if filters.get("well"): conditions.append(["well", "=", filters["well"]])
    fields = ["name", "well", "production_date", "hours_on", "hours_down", "oil_volume", "oil_volume_unit", "gas_volume", "gas_volume_unit", "water_volume", "water_volume_unit"]
    out = []
    for offset in range(0, 10001, 1000):
        page = get_list("Well Production Daily Report", filters=conditions, fields=fields, order_by="production_date asc, name asc", limit=1000, offset=offset)
        out.extend(page)
        if len(out)>10000: throw("More than 10,000 production records. Narrow your date range or select a well.")
        if len(page)<1000: return out
    return out


def dec(v):
    return Decimal(str(v)) if v is not None and v != "" else None


def availability(data):
    groups=defaultdict(lambda:{"records":0,"complete":0,"on":Decimal(0),"down":Decimal(0)})
    for row in data:
        g=groups[row["well"]];g["records"]+=1
        on,down=dec(row.get("hours_on")),dec(row.get("hours_down"))
        if on is None or down is None or on<0 or down<0 or on+down>Decimal("24.0001"): continue
        g["complete"]+=1;g["on"]+=on;g["down"]+=down
    result=[]
    for well,g in sorted(groups.items()):
        denominator=g["on"]+g["down"]
        result.append({"well":well,"records":g["records"],"complete":g["complete"],"on":g["on"] if g["complete"] else None,"down":g["down"] if g["complete"] else None,"availability":g["on"]/denominator if denominator>0 and g["complete"]==g["records"] else None})
    return result


def production(data, daily):
    groups=defaultdict(lambda:{"volume":Decimal(0),"samples":0,"missing":0})
    for row in data:
        for stream in ("oil","gas","water"):
            unit=row.get(stream+"_volume_unit") or "Unspecified"
            key=(row["well"],str(row["production_date"]) if daily else "",stream.title(),unit)
            g=groups[key];v=dec(row.get(stream+"_volume"))
            if v is None: g["missing"]+=1
            else: g["volume"]+=v;g["samples"]+=1
    for (well,day,stream,unit),g in sorted(groups.items()):
        yield {"well":well,"date":day or None,"stream":stream,"unit":unit,"volume":g["volume"] if g["samples"] and unit!="Unspecified" else None,"samples":g["samples"],"missing":g["missing"]}


def production_report(filters,title,daily):
    columns=[Column("well","Well","Link")]
    data=rows(filters)
    facilities={}
    if not daily:
        columns.insert(0,Column("facility","Current Facility","Link"))
        wells=sorted({row["well"] for row in data if row.get("well")})
        for i in range(0,len(wells),200):
            profiles=get_list("Well Operational Profile",filters=[["name","in",wells[i:i+200]]],fields=["name","operational_facility"],limit=200)
            facilities.update({w["name"]:w.get("operational_facility") for w in profiles})
    if daily: columns.append(Column("date","Production Date","Date"))
    columns.extend([Column("stream","Stream"),Column("unit","Measurement Unit"),Column("volume","Volume","Float",total="none"),Column("samples","Recorded Values","Int"),Column("missing","Missing Values","Int")])
    rb=ReportBuilder(title,columns)
    for row in production(data,daily):
        if not daily: row["facility"]=facilities.get(row["well"]) or "Unavailable"
        rb.row(row)
    return rb.build(notes=["Submitted records only. No total across incompatible streams or measurement units. Unspecified units are not totalled. Missing values are disclosed.", "Facility is the current well profile mapping, not a historical facility snapshot."] if not daily else ["Submitted records only. No total across incompatible streams or measurement units. Unspecified units are not totalled. Missing values are disclosed."])


def availability_report(filters):
    rb=ReportBuilder("Well Operating Availability",[Column("well","Well","Link"),Column("records","Records","Int"),Column("complete","Complete Hour Records","Int"),Column("on","Operating Hours","Float"),Column("down","Downtime Hours","Float"),Column("availability","Recorded Time Availability","Percent",total="none")])
    for row in availability(rows(filters)): rb.row(row)
    return rb.build(notes=["Availability = operating hours / (operating hours + downtime hours). Based on recorded submitted hours, not theoretical calendar capacity. Blank if hours are incomplete or denominator is zero."])
