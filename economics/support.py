"""Monthly hosted-control and license support sensitivities. No external prices."""
import json
from fractions import Fraction
from .optimize import CONFIG, KEEP, U, ceil, floor_sales


def sensitivity(cfg=CONFIG):
    plan = cfg["automation"]
    count = plan["accounts"]
    fixed = plan["monthly_usd"] * U
    hour = cfg["hourly_support"] * U
    if any(type(x) is not int or x <= 0 for x in (count, fixed, hour)):
        raise ValueError("positive integer assumptions required")
    for offer in cfg["contracts"][:2]:
        price, overhead = offer["fee"] * U, offer["control"] * U
        for minutes in plan["minutes_per_account"]:
            for pct in plan["saved_pct"]:
                if type(minutes) is not int or minutes < 0 or type(pct) is not int or not 0 <= pct <= 100:
                    raise ValueError("invalid sensitivity")
                labor = Fraction(minutes * hour, 60)
                saved = labor * pct / 100
                cost = ceil((overhead + labor - saved) * count) + (fixed if pct else 0)
                net = int(price * count * KEEP) - cost
                yield dict(offer=offer["name"], minutes=minutes, saved_pct=pct,
                           automation_break_even_accounts=ceil(fixed / saved) if saved else None,
                           contribution_u=net, margin_bp=net * 10000 // (price * count),
                           minimum_fee_u=ceil(Fraction(floor_sales(cost, cfg["target_bp"]), count)))


if __name__ == "__main__":
    print(json.dumps(list(sensitivity()), indent=2))
