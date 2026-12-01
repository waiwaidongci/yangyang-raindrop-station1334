"""Handoff criterion for 雨滴谱观测帧剔除."""


RULE = {"metric": 'candidate_fraction', "operator": '<=', "threshold": 0.25,
        "success_action": 'send_disdrometer_review_queue', "fallback_action": 'collect_rain_regime_controls'}


def handoff(result):
    value = result["metrics"][RULE["metric"]]
    eligible = value <= RULE["threshold"]
    return {
        **RULE, "observed": value, "eligible": eligible,
        "action": RULE["success_action"] if eligible else RULE["fallback_action"],
        "review_ids": [row["id"] for row in result["records"] if row["review"]],
    }
