"""
URL configuration for atmosfera project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.contrib.auth.views import LoginView, LogoutView
from studio import four_page_views
from studio import support_views
from studio import workspace_views
from studio import weekly_views
from studio import assistant_views
from studio import policy_views
from studio import participant_views
from studio import content_views
from studio import views
from studio import series_views
from studio.model_views import model_forecast, model_sample
from studio.insight_views import insights, model_experiment

urlpatterns = [
    path('trainer/model/history/',weekly_views.weekly_review,name='weekly_review'),
    path('account/',workspace_views.account_home,name='account_home'),
    path('trainer/login/',workspace_views.trainer_login,name='trainer_login'),
    path('trainer/participants/',workspace_views.participants,name='participants'),
    path('trainer/settings/',workspace_views.studio_settings,name='studio_settings'),
    path('support/',support_views.inbox,name='support_inbox'),
    path('support/<int:pk>/',support_views.support_thread,name='support_thread'),
    path('trainer/support/',support_views.studio_inbox,name='studio_inbox'),
    path('trainer/cancellations/<int:pk>/review/', four_page_views.page_return(policy_views.cancellation_review,'insights','journal'), name='cancellation_review'),
    path('prices/', content_views.prices, name='prices'),
    path('profile/', participant_views.profile, name='profile'),
    path('bookings/<int:pk>/feedback/', participant_views.feedback, name='feedback'),
    path('trainer/feedback/<int:pk>/', participant_views.trainer_feedback, name='trainer_feedback'),
    path('sessions/<int:pk>/meeting/', participant_views.meeting, name='meeting'),
    path('about/', content_views.about, name='about'),
    path('rules/', content_views.rules, name='rules'),
    path('assistant/',four_page_views.assistant,name='assistant'),
    path('notifications/',assistant_views.notifications,name='notifications'),
    path('notifications/<int:pk>/read/',assistant_views.notification_read,name='notification_read'),
    path('assistant/support/',assistant_views.support_create,name='support_create'),
    path('trainer/assistant/stats/',assistant_views.assistant_stats,name='assistant_stats'),
    path("trainer/series/new/", series_views.series_create, name="series_create"),
    path("trainer/series/<int:pk>/", series_views.series_detail, name="series_detail"),
    path("trainer/series/<int:pk>/extend/", series_views.series_extend, name="series_extend"),
    path("", content_views.about, name="home"),
    path("classes/", four_page_views.schedule, name="schedule"),
    path("login/", LoginView.as_view(template_name="studio/login.html", next_page="/account/"), name="login"),
    path("register/", views.register, name="register"),
    path("logout/", LogoutView.as_view(next_page="/account/"), name="logout"),
    path("sessions/<int:pk>/booking/<str:action>/", views.change_booking, name="booking"),
    path("trainer/model/forecast/", model_forecast, name="model_forecast"),
    path("trainer/model/sample/", model_sample, name="model_sample"),
    path("trainer/model/", model_experiment, name="model_experiment"),
    path("trainer/analysis/", four_page_views.analytics, name="insights"),
    path("trainer/", views.dashboard, name="dashboard"),
    path("trainer/session/<int:pk>/<str:action>/", four_page_views.page_return(views.change_session,'insights','journal'), name="session_action"),
    path("trainer/booking/<int:pk>/", four_page_views.page_return(views.attendance,'insights','journal'), name="attendance"),
    path('admin/', admin.site.urls),
]
