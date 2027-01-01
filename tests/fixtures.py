"""Realistic NWS /alerts/active features for tests (shape matches api.weather.gov GeoJSON)."""

from __future__ import annotations

import copy

POLY_OAX = {"type": "Polygon", "coordinates": [[[-96.7, 40.8], [-96.4, 40.8], [-96.4, 41.0], [-96.7, 41.0], [-96.7, 40.8]]]}
POLY_LZK = {"type": "Polygon", "coordinates": [[[-92.4, 34.7], [-92.1, 34.7], [-92.1, 34.9], [-92.4, 34.9], [-92.4, 34.7]]]}
POLY_OUN = {"type": "Polygon", "coordinates": [[[-98.0, 35.3], [-97.6, 35.3], [-97.6, 35.6], [-98.0, 35.6], [-98.0, 35.3]]]}


def feature(id_, event, *, sender="NWS Omaha NE", office_vtec=None, phen=None, sig=None, etn="0001",
            action="NEW", message_type="Alert", severity="Severe", sent="2026-06-01T17:42:00-05:00",
            expires="2026-06-01T18:15:00-05:00", area="Lancaster, NE; Saunders, NE", ugc=("NEC109", "NEC155"),
            same=("031109", "031155"), description="", headline=None, instruction="", params=None,
            geometry=None, references=(), status="Actual", awips=None):
    p = dict(params or {})
    if office_vtec:
        p["VTEC"] = [f"/O.{action}.{office_vtec}.{phen}.{sig}.{etn}.260601T2242Z-260601T2315Z/"]
    if awips:
        p["AWIPSidentifier"] = [awips]
    full_id = f"urn:oid:2.49.0.1.840.0.{id_}"
    return {
        "id": f"https://api.weather.gov/alerts/{full_id}",
        "type": "Feature",
        "geometry": copy.deepcopy(geometry),
        "properties": {
            "@id": f"https://api.weather.gov/alerts/{full_id}",
            "id": full_id,
            "areaDesc": area,
            "geocode": {"SAME": list(same), "UGC": list(ugc)},
            "references": [{"identifier": f"urn:oid:2.49.0.1.840.0.{r}", "sender": "w-nws.webmaster@noaa.gov",
                            "sent": sent} for r in references],
            "sent": sent, "effective": sent, "onset": sent, "expires": expires, "ends": expires,
            "status": status, "messageType": message_type, "category": "Met",
            "severity": severity, "certainty": "Observed", "urgency": "Immediate",
            "event": event, "sender": "w-nws.webmaster@noaa.gov", "senderName": sender,
            "headline": headline or f"{event} issued June 1 at 5:42PM CDT by {sender}",
            "description": description, "instruction": instruction, "response": "Shelter",
            "parameters": p,
        },
    }


def collection() -> dict:
    feats = [
        feature("tor1", "Tornado Warning", office_vtec="KOAX", phen="TO", sig="W", etn="0012",
                description="At 542 PM CDT, a severe thunderstorm capable of producing a tornado was located near Waverly.",
                params={"tornadoDetection": ["RADAR INDICATED"], "maxHailSize": ["1.00"],
                        "NWSheadline": ["TORNADO WARNING FOR LANCASTER AND SAUNDERS COUNTIES"]},
                geometry=POLY_OAX),
        feature("tor1u", "Tornado Warning", office_vtec="KOAX", phen="TO", sig="W", etn="0012", action="CON",
                message_type="Update", sent="2026-06-01T17:55:00-05:00", references=("tor1",),
                description="At 555 PM CDT, a confirmed tornado was located near Waverly.",
                params={"tornadoDetection": ["OBSERVED"], "maxHailSize": ["1.50"]}, geometry=POLY_OAX),
        feature("tor2", "Tornado Warning", sender="NWS Little Rock AR", office_vtec="KLZK", phen="TO", sig="W",
                etn="0044", sent="2026-06-01T17:42:00-05:00", expires="2026-06-01T18:15:00-05:00",
                area="Pulaski, AR", ugc=("ARC119",), same=("005119",), severity="Extreme",
                description="...TORNADO EMERGENCY FOR LITTLE ROCK...\nThis is a PARTICULARLY DANGEROUS SITUATION. TAKE COVER NOW!",
                params={"tornadoDetection": ["OBSERVED"], "tornadoDamageThreat": ["CATASTROPHIC"]},
                geometry=POLY_LZK),
        feature("svr1", "Severe Thunderstorm Warning", sender="NWS Norman OK", office_vtec="KOUN", phen="SV",
                sig="W", etn="0201", sent="2026-06-01T17:30:00-05:00", area="Oklahoma, OK", ugc=("OKC109",),
                same=("040109",),
                description="Destructive winds and baseball size hail expected.",
                params={"thunderstormDamageThreat": ["DESTRUCTIVE"], "maxHailSize": ["2.75"],
                        "maxWindGust": ["80 MPH"]}, geometry=POLY_OUN),
        feature("svr2", "Severe Thunderstorm Warning", sender="NWS Dodge City KS", office_vtec="KDDC", phen="SV",
                sig="W", etn="0090", sent="2026-06-01T17:10:00-05:00", area="Ford, KS", ugc=("KSC057",),
                same=("020057",), description="Quarter size hail and 60 mph winds.",
                params={"maxHailSize": ["1.00"], "maxWindGust": ["60 MPH"]}),
        feature("toa1", "Tornado Watch", sender="NWS Wichita KS", office_vtec="KICT", phen="TO", sig="A",
                etn="0412", severity="Severe", sent="2026-06-01T14:00:00-05:00",
                expires="2026-06-01T22:00:00-05:00", area="Sedgwick, KS; Butler, KS", ugc=("KSC173", "KSC015"),
                same=("020173", "020015"), description="Tornado Watch 412 remains in effect."),
        feature("sps1", "Special Weather Statement", awips="SPSOAX", severity="Moderate",
                description="Pea size hail and gusty winds to 40 mph are possible with this storm."),
        feature("sps2", "Special Weather Statement", awips="SPSOAX", severity="Moderate",
                sent="2026-06-01T17:50:00-05:00",
                description="Half dollar size hail and funnel clouds are possible with this strong thunderstorm."),
        feature("wwy1", "Winter Weather Advisory", office_vtec="KOAX", phen="WW", sig="Y", etn="0003",
                severity="Minor", description="Snow expected, 2 to 4 inches."),
        feature("flw1", "Flood Warning", sender="NWS Quad Cities IA IL", office_vtec="KDVN", phen="FL", sig="W",
                etn="0101", severity="Moderate", area="Rock Island, IL", ugc=("ILC161",), same=("017161",),
                description="The Mississippi River at Rock Island is expected to rise above flood stage."),
        feature("test1", "Tornado Warning", office_vtec="KOAX", phen="TO", sig="W", etn="9999", status="Test",
                description="THIS IS A TEST MESSAGE."),
    ]
    return {"type": "FeatureCollection", "features": feats}


def by_id(short: str) -> dict:
    for f in collection()["features"]:
        if f["properties"]["id"].endswith("." + short):
            return f
    raise KeyError(short)
