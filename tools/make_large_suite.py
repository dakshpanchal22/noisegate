#!/usr/bin/env python3
"""Generate the 500-case suite used for the suite-size experiment.

The 48-case suite in examples/support-triage is hand-written. This one is
generated from phrasings per intent, so that the noise-floor experiment can be
measured at the sizes people actually use. Generated is stated wherever the
numbers appear: it is a different suite and its accuracy is not comparable with
the hand-written one.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

PH = {
    "billing": [
        "i was charged twice for ORD-{oid}, please refund the extra",
        "the invoice for ORD-{oid} shows {amt} but i paid less",
        "can you send a gst invoice for ORD-{oid}",
        "the coupon did not apply on ORD-{oid} and i paid full price",
        "refund for ORD-{oid} has not arrived after {days} days",
        "why is there a delivery charge of {small} on ORD-{oid}",
        "my card was declined twice then it went through on ORD-{oid}",
        "the subscription renewed at full price on ORD-{oid}",
        "please cancel auto renewal, i do not want another charge",
        "i need a refund for ORD-{oid}, the item came damaged",
        "billing address on the receipt is my old office",
        "the price on ORD-{oid} is different from what the site showed",
    ],
    "technical": [
        "the app crashes when i open the orders tab",
        "i am not getting the otp so i cannot log in",
        "uploading a photo fails at the end",
        "the api returns 500 on /v1/orders since this morning",
        "the dashboard takes {days} seconds to load a report",
        "search returns nothing for orders i know exist, tried ORD-{oid}",
        "the payment page spins forever after i press pay",
        "the app logs me out every time i close it",
        "push notifications stopped after the update",
        "the invoice pdf downloads blank",
        "two factor codes are rejected as expired",
        "the tracking map shows a blank grey box",
    ],
    "account": [
        "please change the email on my account",
        "i need to add team members with limited access",
        "i want to delete my account and all my data",
        "i have two accounts, please merge them",
        "my name is spelled wrong on the profile and on ORD-{oid}",
        "how do i transfer workspace ownership to a colleague",
        "someone changed my delivery address without asking",
        "i lost access to the phone number on the account",
        "please remove my saved card from the account",
        "my company details are missing from the invoice header",
        "unsubscribe me from marketing but keep order updates",
        "i want to upgrade my plan from next month",
    ],
    "shipping": [
        "where is ORD-{oid}, it says delivered but nothing came",
        "wrong colour arrived on ORD-{oid}",
        "the box was crushed and one item is missing from ORD-{oid}",
        "delivery for ORD-{oid} has been delayed {days} days",
        "i want to return ORD-{oid}, the size is wrong",
        "can you deliver ORD-{oid} to a different address",
        "the tracking number for ORD-{oid} does not work",
        "ORD-{oid} is stuck at out for delivery since monday",
        "please hold the shipment for ORD-{oid}, i am travelling",
        "two of three items in ORD-{oid} arrived",
        "do you deliver on sundays, i need ORD-{oid} sooner",
        "the courier says address not found but it is correct on ORD-{oid}",
    ],
}


def main() -> int:
    rng = random.Random(7)
    cases = []
    n = 500
    for i in range(n):
        intent = ["billing", "technical", "account", "shipping"][i % 4]
        text = rng.choice(PH[intent])
        has_oid = rng.random() < 0.62
        oid = f"ORD-{rng.randrange(10000, 99999)}"
        body = text.format(oid=oid, amt=rng.randrange(300, 4000),
                           days=rng.randrange(2, 14), small=rng.randrange(40, 150))
        if has_oid and "ORD-" not in body:
            body += f" (order {oid})"
        expected_oid = oid if (has_oid or "ORD-" in text) else "none"
        if "ORD-" not in body:
            expected_oid = "none"
        cases.append({
            "id": f"g-{i + 1:04d}",
            "input": body,
            "check": {"type": "json", "required": {"intent": intent, "order_id": expected_oid}},
            "tags": ["triage"],
        })
    suite = {
        "suite": "support-triage-500",
        "description": ("Generated extension of the hand-written 48-case suite: 500 tickets, "
                        "125 per intent, generated from phrasings so the suite-size experiment "
                        "can be measured at n up to 500. Accuracy here is not comparable with "
                        "the hand-written suite."),
        "defaults": {"repeats": 5},
        "cases": cases,
    }
    out = Path("examples/support-triage-500/suite.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(suite, indent=1), encoding="utf-8")
    print(f"wrote {out} with {len(cases)} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
