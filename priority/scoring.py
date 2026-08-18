from django.conf import settings


def normalize_value(value, min_value, max_value):
    if max_value - min_value < 1e-9:
        return 0.0
    return max(0.0, min(1.0, (value - min_value) / (max_value - min_value)))


def calculate_priority_score(features, feature_ranges, weights=None):
    weights = settings.PRIORITY_WEIGHTS if weights is None else weights
    normalized = {}
    for key, value in features.items():
        lo, hi = feature_ranges.get(key, (0.0, 1.0))
        normalized[key] = normalize_value(value, lo, hi)
    score = 0.0
    total_weight = 0.0
    for key, weight in weights.items():
        if key in normalized:
            score += normalized[key] * weight
            total_weight += weight
    if total_weight > 0:
        score = score / total_weight
    return score, normalized


def priority_level_from_score(score, thresholds=None):
    thresholds = settings.PRIORITY_THRESHOLDS if thresholds is None else thresholds
    if score < thresholds["LOW"]:
        return "LOW"
    if score < thresholds["MODERATE"]:
        return "MODERATE"
    if score < thresholds["HIGH"]:
        return "HIGH"
    return "CRITICAL"
