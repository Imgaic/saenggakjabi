from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path('', views.TalkView.as_view(), name='talk'),          # 켜면 바로 말할 수 있게 첫 화면은 말하기
    path('memos/', views.HomeView.as_view(), name='home'),
    path('talk/', RedirectView.as_view(pattern_name='talk', query_string=True)),
    path('api/speech/hear/', views.Hear.as_view()),
    path('api/speech/turn/', views.Turn.as_view()),
    path('api/speech/say/', views.Say.as_view()),
    path('api/memos/', views.MemoList.as_view()),
    path('api/memos/<int:pk>/', views.MemoDetail.as_view()),
    path('api/memos/<int:pk>/organize/', views.MemoOrganize.as_view()),
    path('api/memos/<int:pk>/reply/', views.MemoReply.as_view()),
]
