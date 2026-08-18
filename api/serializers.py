from rest_framework import serializers
from rest_framework_gis.serializers import GeoFeatureModelSerializer
from core.models import (
    FloodEvent, FloodRaster, FloodCluster, PopulationSnapshot,
    RoadSegment, ReliefDemand, Vehicle, RoutePlan, MissionSheet,
)


class FloodEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = FloodEvent
        fields = "__all__"


class FloodRasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = FloodRaster
        fields = "__all__"


class FloodClusterSerializer(GeoFeatureModelSerializer):
    class Meta:
        model = FloodCluster
        geo_field = "geom"
        fields = "__all__"


class PopulationSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = PopulationSnapshot
        fields = "__all__"


class RoadSegmentSerializer(GeoFeatureModelSerializer):
    class Meta:
        model = RoadSegment
        geo_field = "geom"
        fields = "__all__"


class ReliefDemandSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReliefDemand
        fields = "__all__"


class VehicleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vehicle
        fields = "__all__"


class RoutePlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = RoutePlan
        fields = "__all__"


class MissionSheetSerializer(serializers.ModelSerializer):
    class Meta:
        model = MissionSheet
        fields = "__all__"
