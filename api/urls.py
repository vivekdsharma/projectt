from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register("events", views.FloodEventViewSet, basename="events")
router.register("rasters", views.FloodRasterViewSet, basename="rasters")
router.register("clusters", views.FloodClusterViewSet, basename="clusters")
router.register("population-snapshots", views.PopulationSnapshotViewSet, basename="population-snapshots")
router.register("road-segments", views.RoadSegmentViewSet, basename="road-segments")
router.register("relief-demands", views.ReliefDemandViewSet, basename="relief-demands")
router.register("vehicles", views.VehicleViewSet, basename="vehicles")
router.register("route-plans", views.RoutePlanViewSet, basename="route-plans")
router.register("mission-sheets", views.MissionSheetViewSet, basename="mission-sheets")

urlpatterns = router.urls
