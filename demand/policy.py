from django.conf import settings


def calculate_relief_demand(affected_population, days=1):
    rates = settings.DEMAND_RATES
    return {
        "food_kg": affected_population * rates["food_kg_per_person_per_day"] * days,
        "water_litre": affected_population * rates["water_litre_per_person_per_day"] * days,
        "medical_kits": int((affected_population / 1000.0) * rates["medical_kits_per_1000"]),
        "life_jackets": int((affected_population / 100.0) * rates["life_jackets_per_100"]),
        "boats": int((affected_population / 1000.0) * rates["boats_per_1000"]),
        "policy_version": settings.DEMAND_POLICY_VERSION,
    }
