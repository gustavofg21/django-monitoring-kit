from rest_framework import routers

from .views import MonitoringViewSet

app_name = 'monitoring_kit'

router = routers.SimpleRouter()
router.register(r'monitoring', MonitoringViewSet, basename='monitoring')

urlpatterns = router.urls
