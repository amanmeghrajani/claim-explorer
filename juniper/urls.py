from django.conf import settings
from django.urls import path, re_path
from django.views.static import serve

from claims import views

dist = settings.BASE_DIR / "dist"
urlpatterns = [
    path("api/overview", views.overview),
    path("api/example/<str:kind>", views.example),
    path("", serve, {"document_root": dist, "path": "index.html"}),
    re_path(r"^(?P<path>assets/.*)$", serve, {"document_root": dist}),
]
