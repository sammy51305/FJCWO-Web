from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = 'events'

urlpatterns = [
    path('', views.event_list, name='event_list'),
    path('create/', views.event_create, name='event_create'),
    path('<int:pk>/', views.event_detail, name='event_detail'),
    path('<int:pk>/edit/', views.event_edit, name='event_edit'),
    path('<int:pk>/delete/', views.event_delete, name='event_delete'),
    path('<int:event_pk>/rehearsal/create/', views.rehearsal_create, name='rehearsal_create'),
    path('rehearsal/journal/', views.rehearsal_journal, name='rehearsal_journal'),
    path('checkin/', views.checkin_entry, name='checkin_entry'),
    path('attendance/mine/', views.my_attendance, name='my_attendance'),
    # 舊網址（我的簽到記錄、我的請假，2026-12-05 合併成我的出席）：書籤與舊連結轉過去
    path('checkin/mine/', RedirectView.as_view(pattern_name='events:my_attendance')),
    path('rehearsal/<int:pk>/', views.rehearsal_detail, name='rehearsal_detail'),
    path('rehearsal/<int:pk>/edit/', views.rehearsal_edit, name='rehearsal_edit'),
    path('rehearsal/<int:pk>/roll-call/', views.rehearsal_roll_call, name='rehearsal_roll_call'),
    path('rehearsal/<int:pk>/roll-call/edit/', views.rehearsal_roll_call_edit, name='rehearsal_roll_call_edit'),
    path('rehearsal/<int:rehearsal_pk>/extra-practice/', views.extra_practice_edit, name='extra_practice_edit'),
    path('rehearsal/<int:rehearsal_pk>/extra-practice/respond/', views.extra_practice_respond, name='extra_practice_respond'),
    path('rehearsal/<int:rehearsal_pk>/leave/', views.leave_request_create, name='leave_request_create'),
    path('leave/mine/', RedirectView.as_view(pattern_name='events:my_attendance')),
    path('leave/review/', views.leave_review_list, name='leave_review_list'),
    path('leave/<int:pk>/delete/', views.leave_delete, name='leave_delete'),
    path('leave/<int:pk>/cancel/', views.leave_cancel, name='leave_cancel'),
    path('<int:event_pk>/intent/', views.performance_intent_set, name='performance_intent_set'),
    path('<int:pk>/intent/report/', views.performance_intent_report, name='performance_intent_report'),
    path('rehearsal/<int:pk>/qr/', views.qr_manage, name='qr_manage'),
    path('rehearsal/<int:pk>/qr/generate/', views.qr_generate, name='qr_generate'),
    path('rehearsal/<int:pk>/qr/toggle/', views.qr_toggle, name='qr_toggle'),
    path('checkin/<uuid:token>/', views.qr_checkin, name='qr_checkin'),
    # 舊的「確認簽到」網址（2026-12-06 起打開簽到頁即簽到）：轉回簽到頁
    path('checkin/<uuid:token>/confirm/', RedirectView.as_view(pattern_name='events:qr_checkin')),
    path('<int:pk>/setlist/', views.setlist_manage, name='setlist_manage'),
    path('<int:pk>/score-folders/', views.score_folders_manage, name='score_folders_manage'),
    path('<int:pk>/attendance/', views.attendance_report, name='attendance_report'),
    path('attendance/', views.attendance_report_latest, name='attendance_report_latest'),
    path('leave/stats/', views.attendance_report_latest),  # 舊「請假統計」網址
]
