#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R7: cost-budget enforcement for custom scenes.   (stdlib only; scenes.py calls enforce() once per Check scenes / Build)

A scene whose cost is 'high' renders slowly on the laptop. The script check only WARNED about too many of them. Now the
budget is applied: about one 'high' scene in eight, at least one, never more than two. The first ones in film order keep
their scene; later ones fall back like a failed scene (plain footage for an overlay / inset, the keywords scene for a
replace) and the console says why. Lower the cost in the segment's motion brief (or the scene file) to get it back.

Switch off:  config.json  "r7": {"cost_budget": false}
"""


def allowed_high(n_segments):
    """How many 'high' scenes a film of n segments may have. Same rule as the script check's warning."""
    return max(1, min(2, round(n_segments / 8.0)))


def enabled(cfg):
    r7 = cfg.get("r7") if isinstance(cfg, dict) and isinstance(cfg.get("r7"), dict) else {}
    return r7.get("cost_budget") is not False


def enforce(results, order, n_segments, cfg=None):
    """results: sid -> dict(status, message, messages, cost, ...), changed in place. order: segment ids in film order.
    -> list of sids that were over budget (empty when nothing changed or the switch is off)."""
    if cfg is not None and not enabled(cfg):
        return []
    limit = allowed_high(n_segments)
    kept, dropped = 0, []
    for sid in order:
        res = results.get(sid)
        if not res or res.get("status") != "ok" or res.get("cost") != "high":
            continue
        if kept < limit:
            kept += 1
            continue
        msg = (f"over the cost budget: a film of {n_segments} segments may have {limit} scene(s) with cost 'high' and an earlier "
               "one already uses it. Lower this scene's cost (motion.cost) or switch the budget off with r7.cost_budget=false")
        res["status"] = "budget"
        res["message"] = msg
        res["messages"] = [msg]
        dropped.append(sid)
    return dropped
