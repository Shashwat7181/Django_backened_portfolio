from django.urls import path
from . import views

urlpatterns = [
    path('health/', views.health_check),
    path('projects/', views.project_list),
    path('notes/', views.note_list),
    path('contact/', views.contact_submit, name='contact-submit'),
    path('contact/<int:pk>/send-confirmation/', views.send_client_confirmation, name='send-client-confirmation'),
]