from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from accounts import views as account_views
from queues import views as queue_views


urlpatterns = [
    path('', queue_views.home, name='home'),
    path('login/', account_views.login_view, name='login'),
    path('logout/', account_views.logout_view, name='logout'),
    path('dashboard/', account_views.dashboard, name='dashboard'),
    path('profil/', account_views.profile, name='profile'),
    path('profil/tampilan-nama/', account_views.toggle_display_name, name='toggle_display_name'),
    path('admin-panel/', account_views.admin_dashboard, name='admin_dashboard'),
    path('admin-panel/akun/tambah/', account_views.account_create, name='account_create'),
    path('admin-panel/pendaftaran/mode/', account_views.registration_mode, name='registration_mode'),
    path('admin-panel/pengumuman/', account_views.announcement_manage, name='announcement_manage'),
    path('admin-panel/akun/<int:user_id>/ubah/', account_views.account_edit, name='account_edit'),
    path('admin-panel/akun/<int:user_id>/status/', account_views.account_toggle, name='account_toggle'),
    path('admin-panel/akun/<int:user_id>/hapus/', account_views.account_delete, name='account_delete'),
    path('admin-panel/loket/<int:desk_no>/status/', account_views.desk_status, name='desk_status'),
    path('sy311lt28mv33cl16/', queue_views.register, name='register'),
    path('pendaftaran/status/', queue_views.registration_status, name='registration_status'),
    path('tiket/<uuid:token>/', queue_views.ticket_detail, name='ticket_detail'),
    path('tiket/<uuid:token>/status/', queue_views.ticket_live_status, name='ticket_live_status'),
    path('cek-antrean/', queue_views.ticket_lookup, name='ticket_lookup'),
    path('petugas/', queue_views.staff_dashboard, name='staff_dashboard'),
    path('petugas/data-antrean/', queue_views.live_queue_data, name='live_queue_data'),
    path('petugas/panggil/', queue_views.call_next, name='call_next'),
    path('petugas/selesai/', queue_views.finish_current, name='finish_current'),
    path('petugas/panggil-ulang/', queue_views.recall_current, name='recall_current'),
    path('petugas/terlewat/', queue_views.mark_missed, name='mark_missed'),
    path('petugas/lewati-selanjutnya/', queue_views.skip_and_call_next, name='skip_and_call_next'),
    path('display/', queue_views.display, name='display'),
    path('display/data/', queue_views.display_data, name='display_data'),
    path('display/pengumuman/<int:pk>/pdf/', queue_views.announcement_pdf, name='announcement_pdf'),
    path('display/qr.png', queue_views.display_qr, name='display_qr'),
    path('laporan-harian/', queue_views.daily_report, name='daily_report'),
    path('laporan.csv', queue_views.export_csv, name='export_csv'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
