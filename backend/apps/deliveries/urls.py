from django.urls import path
from . import views

urlpatterns = [
    path('', views.DeliveryList.as_view()),
    path('<uuid:pk>/', views.DeliveryDetail.as_view()),
    path('<uuid:pk>/location/', views.DriverLocation.as_view()),
    path('<uuid:pk>/status/', views.DeliveryStatus.as_view()),
    path('<uuid:pk>/documents/', views.DocumentUpload.as_view()),
    path('<uuid:pk>/documents/<uuid:document_id>/', views.DocumentDownload.as_view()),
]
