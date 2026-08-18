from django.contrib import admin
from core.models import (
    FloodEvent, FloodRaster, FloodCluster, PopulationSnapshot,
    RoadSegment, ReliefDemand, Vehicle, RoutePlan, MissionSheet,
)

admin.site.register(FloodEvent)
admin.site.register(FloodRaster)
admin.site.register(FloodCluster)
admin.site.register(PopulationSnapshot)
admin.site.register(RoadSegment)
admin.site.register(ReliefDemand)
admin.site.register(Vehicle)
admin.site.register(RoutePlan)
admin.site.register(MissionSheet)
