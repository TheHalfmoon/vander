"""Trusted in-process import from the local demo task into one synthetic wallet."""
import hashlib
import json

from control.service import Service
from control.store import DEN

SCOPE = dict(task="demo-task", project="demo", agent="demo-agent", org="demo-org")


def finish_trial(sim, service, token, *, job, event, at):
    if type(service) is not Service or service.path.startswith(("postgres://", "postgresql://")):
        raise ValueError("local service required")
    identity = service.request("GET", "/v1/system", token)[1]
    if any(identity.get(k) != v for k, v in SCOPE.items()):
        raise ValueError("wrong scope")
    receipt = service.request("GET", "/v1/tasks/demo-task/receipt", token)[1]
    if receipt["task"] != SCOPE["task"] or not receipt["attempts"]:
        raise ValueError("wrong receipt")
    total = 0
    seen = set()
    for attempt in receipt["attempts"]:
        if attempt["sandbox"] in seen:
            raise ValueError("duplicate attempt")
        seen.add(attempt["sandbox"])
        days = set()
        for row in attempt["periods"]:
            if row["utc_day"] in days:
                raise ValueError("duplicate day")
            days.add(row["utc_day"])
            for key in ("cpu_us", "ram_mib_us", "refund_u", "gross_u", "residual"):
                if type(row[key]) is not int or row[key] < 0:
                    raise ValueError("invalid meter")
            units = (row["cpu_us"] * 1024 * receipt["cpu_u_per_hour"]
                     + row["ram_mib_us"] * receipt["ram_u_per_gib_hour"])
            if (divmod(units, DEN) != (row["gross_u"], row["residual"])
                    or row["refund_u"] > row["gross_u"] or row["stored_mib_us"] or row["absorbed_u"]):
                raise ValueError("unsupported meter")
            total += row["gross_u"] - row["refund_u"]
    if type(receipt["net_u"]) is not int or total != receipt["net_u"] or total > receipt["cap_u"]:
        raise ValueError("invalid receipt total")
    raw = json.dumps([identity, receipt], sort_keys=True, separators=(",", ":")).encode()
    fingerprint = hashlib.sha256(raw).hexdigest()
    result = sim._post("test-1", event, "finish", at, total, job, (receipt["task"], fingerprint))
    return dict(result, net_u=total, fingerprint=fingerprint, receipt_version=receipt["receipt_version"])
