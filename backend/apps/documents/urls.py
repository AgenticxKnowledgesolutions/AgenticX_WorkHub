from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import DocumentCategoryViewSet, DocumentFileViewSet

router = DefaultRouter()
router.register('categories', DocumentCategoryViewSet, basename='document-categories')
router.register('files', DocumentFileViewSet, basename='document-files')

urlpatterns = [
    path('', include(router.urls)),
]

