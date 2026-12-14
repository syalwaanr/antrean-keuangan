import csv
import io
import re
from datetime import time, date
from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count, F
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse, FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.core import signing
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.cache import never_cache
from accounts.models import User
from .models import Announcement, DailyCounter, Desk, ServiceControl, Ticket


def waiting_queue_queryset(queryset=None):
    qs = queryset if queryset is not None else Ticket.objects.filter(
        service_date=timezone.localdate(), status=Ticket.WAITING
    )
    return qs.order_by(F('queue_position').asc(nulls_last=True), 'registered_at', 'id')


def ensure_desks():
    for number in range(1, 5):
        Desk.objects.get_or_create(number=number, defaults={'name': f'Loket {number}'})


MAX_ACTIVE_TICKETS = 50


def active_ticket_count():
    # Kapasitas pendaftaran hanya menghitung antrean yang masih menunggu.
    # Tiket berstatus CALLED tidak membatasi pendaftaran baru.
    return Ticket.objects.filter(
        service_date=timezone.localdate(),
        status=Ticket.WAITING,
    ).count()


class QueueCapacityReached(Exception):
    pass


def registration_open():
    # Capacity limit takes priority over manual opening and operating hours.
    active_count = active_ticket_count()
    if active_count >= MAX_ACTIVE_TICKETS:
        return False, (
            'Antrean penuh. Maksimal 50 antrean aktif untuk hari ini. Silakan kembali lagi nanti.'
        )

    control = ServiceControl.current()
    if control.mode == ServiceControl.FORCE_OPEN:
        return True, 'Pendaftaran dibuka oleh Admin.'
    if control.mode == ServiceControl.FORCE_CLOSED:
        return False, 'Pendaftaran ditutup oleh Admin.'
    now = timezone.localtime()
    weekday = now.weekday()  # Monday=0
    current = now.time().replace(tzinfo=None)
    # Jadwal pendaftaran WITA:
    # Senin–Kamis 08.30–10.30 dan 13.30–15.00;
    # Jumat 08.30–10.30; Sabtu–Minggu tutup.
    # Batas akhir setiap sesi bersifat eksklusif.
    if weekday <= 3:
        periods = [(time(8, 30), time(10, 30)), (time(13, 30), time(15, 0))]
    elif weekday == 4:
        periods = [(time(8, 30), time(10, 30))]
    else:
        periods = []
    is_open = any(start <= current < end for start, end in periods)
    if is_open:
        return True, 'Pendaftaran sedang dibuka sesuai jam operasional WITA.'
    return False, 'Pendaftaran tutup di luar jam operasional.<br> Senin–Kamis 08.30–10.30 dan 13.30–15.00 WITA<br>Jumat 08.30–10.30 WITA.'


def home(request):
    ensure_desks()
    open_now, reason = registration_open()
    desks = Desk.objects.all()
    return render(request, 'queues/home.html', {'registration_open': open_now, 'registration_reason': reason, 'desks': desks})


def daily_qr_token():
    signer = signing.Signer(salt='queues.daily-registration-qr.v1')
    return signer.sign(timezone.localdate().isoformat())


def valid_daily_qr_token(token):
    if not token:
        return False
    try:
        return signing.Signer(salt='queues.daily-registration-qr.v1').unsign(token) == timezone.localdate().isoformat()
    except signing.BadSignature:
        return False


def qr_registration_is_active():
    is_open, reason = registration_open()
    return is_open


def register(request):
    ensure_desks()
    token = request.GET.get('token') or request.POST.get('qr_token')

    # QR tidak valid/kedaluwarsa tetap diarahkan ke halaman wajib scan QR.
    # Jam tutup dan antrean penuh bukan masalah QR: tampilkan halaman
    # pendaftaran dengan status yang sesuai agar alasannya jelas.
    if not valid_daily_qr_token(token):
        return render(request, 'queues/registration_qr_required.html', {
            'before_open': False,
        }, status=403)

    open_now, reason = registration_open()

    # Keep submitted values in the form if server-side validation fails.
    form_data = {
        'category': Ticket.STUDENT,
        'visitor_name': '',
        'nim': '',
    }
    nim_error = ''
    nim_error_kind = ''
    form_error = ''
    name_error = ''

    if request.method == 'POST':
        open_now, reason = registration_open()
        if not open_now:
            # Jangan redirect tanpa token QR. Pertahankan halaman dan tampilkan
            # status tutup/penuh langsung di form.
            pass
        else:
            form_data = {
                'category': request.POST.get('category', Ticket.STUDENT),
                'visitor_name': request.POST.get('visitor_name', '').strip()[:120],
                'nim': request.POST.get('nim', '').strip(),
            }
            name = form_data['visitor_name']
            category = form_data['category']
            nim = form_data['nim']

            if not name:
                name_error = 'Nama lengkap wajib diisi.'
            elif len(name) < 4:
                name_error = 'Nama minimal 4 karakter.'
            elif category not in (Ticket.STUDENT, Ticket.GENERAL):
                form_error = 'Jenis pengunjung tidak valid.'
            elif category == Ticket.STUDENT and not re.fullmatch(r'\d{13}', nim):
                nim_error = 'NIM harus terdiri dari 13 angka.'
                nim_error_kind = 'format'
            elif category == Ticket.STUDENT and Ticket.objects.filter(
                service_date=timezone.localdate(),
                nim=nim,
                status__in=[Ticket.WAITING, Ticket.CALLED],
            ).exists():
                nim_error = 'NIM ini sudah memiliki antrean aktif. Mengganti nama tidak membuat antrean baru. Silakan cek tiket menggunakan NIM ini.'
                nim_error_kind = 'active'
            else:
                try:
                    with transaction.atomic():
                        today = timezone.localdate()
                        counter, _ = DailyCounter.objects.select_for_update().get_or_create(date=today)
                        # Recheck inside the transaction so concurrent submissions are less
                        # likely to push the active queue beyond the configured limit.
                        if active_ticket_count() >= MAX_ACTIVE_TICKETS:
                            raise QueueCapacityReached
                        counter.last_number += 1
                        counter.save(update_fields=['last_number'])
                        prefix = 'A' if category == Ticket.STUDENT else 'B'
                        ticket = Ticket.objects.create(
                            service_date=today,
                            daily_number=counter.last_number,
                            ticket_number=f'{prefix}{counter.last_number:03d}',
                            category=category,
                            visitor_name=name,
                            nim=nim if category == Ticket.STUDENT else None,
                        )
                    return redirect('ticket_detail', token=ticket.public_token)
                except QueueCapacityReached:
                    open_now = False
                    reason = 'Antrean penuh. Maksimal 50 antrean aktif untuk hari ini.'
                except IntegrityError:
                    # A simultaneous request may have created an active ticket for this NIM.
                    if category == Ticket.STUDENT:
                        nim_error = 'NIM ini sudah memiliki antrean aktif. Mengganti nama tidak membuat antrean baru. Silakan cek tiket menggunakan NIM ini.'
                        nim_error_kind = 'active'
                    else:
                        form_error = 'Pendaftaran tidak berhasil. Periksa kembali data Anda.'

    waiting_count = active_ticket_count()
    return render(request, 'queues/register.html', {
        'registration_open': open_now,
        'registration_reason': reason,
        'waiting_count': waiting_count,
        'max_active_tickets': MAX_ACTIVE_TICKETS,
        'capacity_reached': waiting_count >= MAX_ACTIVE_TICKETS,
        'form_data': form_data,
        'nim_error': nim_error,
        'nim_error_kind': nim_error_kind,
        'form_error': form_error,
        'name_error': name_error,
        'qr_token': token,
    })


@require_GET
def registration_status(request):
    """Live registration status so an already-open form closes at 50 waiting tickets."""
    open_now, reason = registration_open()
    waiting_count = active_ticket_count()
    response = JsonResponse({
        'is_open': open_now,
        'reason': reason,
        'waiting_count': waiting_count,
        'max_active_tickets': MAX_ACTIVE_TICKETS,
        'capacity_reached': waiting_count >= MAX_ACTIVE_TICKETS,
    })
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response

def ticket_detail(request, token):
    ticket = get_object_or_404(Ticket, public_token=token)
    ahead = Ticket.objects.filter(service_date=ticket.service_date, status=Ticket.WAITING, registered_at__lt=ticket.registered_at).count() if ticket.status == Ticket.WAITING else 0
    return render(request, 'queues/ticket.html', {'ticket': ticket, 'ahead': ahead})



@require_GET
def ticket_live_status(request, token):
    """Minimal public status endpoint for the ticket holder's own unguessable token."""
    ticket = get_object_or_404(
        Ticket.objects.select_related('assigned_desk'),
        public_token=token,
    )
    response = JsonResponse({
        'ticket_number': ticket.ticket_number,
        'status': ticket.status,
        'status_label': ticket.get_status_display(),
        'desk': ticket.assigned_desk.name if ticket.assigned_desk else None,
        'last_called_at': timezone.localtime(ticket.last_called_at).isoformat() if ticket.last_called_at else None,
        'call_count': ticket.call_count,
    })
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response


def ticket_lookup(request):
    """Look up student history by NIM only, or general visitor history by name."""
    search_results = []
    search_type = Ticket.STUDENT
    searched_name = ''
    searched_nim = ''

    if request.method == 'POST':
        search_type = request.POST.get('search_type', Ticket.STUDENT).strip()
        searched_name = (request.POST.get('visitor_name') or request.POST.get('name') or '').strip()
        searched_nim = request.POST.get('nim', '').strip()

        if search_type == Ticket.STUDENT:
            if not re.fullmatch(r'\d{13}', searched_nim):
                messages.error(request, 'NIM harus terdiri dari 13 angka.')
            else:
                # Student history is identified by NIM alone. A different name
                # entered on a later attempt must not hide an existing ticket.
                search_results = list(
                    Ticket.objects.filter(
                        nim=searched_nim,
                        category=Ticket.STUDENT,
                    ).select_related('assigned_desk').order_by(
                        '-service_date', '-registered_at', '-id'
                    )[:50]
                )
                if not search_results:
                    messages.error(request, 'Tiket dengan NIM tersebut tidak ditemukan. Periksa kembali NIM yang digunakan saat mendaftar.')
        elif search_type == Ticket.GENERAL:
            if not searched_name:
                messages.error(request, 'Masukkan nama yang digunakan saat mendaftar.')
            else:
                search_results = list(
                    Ticket.objects.filter(
                        category=Ticket.GENERAL,
                        nim__isnull=True,
                        visitor_name__iexact=searched_name,
                    ).select_related('assigned_desk').order_by(
                        '-service_date', '-registered_at', '-id'
                    )[:50]
                )
                if not search_results:
                    messages.error(request, 'Tiket dengan nama tersebut tidak ditemukan. Periksa kembali nama yang digunakan saat mendaftar.')
        else:
            search_type = Ticket.STUDENT
            messages.error(request, 'Pilih jenis pengunjung yang sesuai.')

    return render(request, 'queues/lookup.html', {
        'search_results': search_results,
        'search_type': search_type,
        'searched_name': searched_name,
        'searched_nim': searched_nim,
    })


@login_required
@require_GET
def live_queue_data(request):
    """Return the current waiting list for live dashboard updates."""
    user = request.user
    if user.role not in (User.STAFF, User.ADMIN, User.ROOT):
        return HttpResponseForbidden('Akses ditolak.')

    tickets_qs = Ticket.objects.filter(
        service_date=timezone.localdate(),
        status=Ticket.WAITING,
    ).order_by(F('queue_position').asc(nulls_last=True), 'registered_at', 'id')
    total = tickets_qs.count()
    tickets = []
    for ticket in tickets_qs[:30]:
        tickets.append({
            'ticket_number': ticket.ticket_number,
            'visitor_name': ticket.visitor_name,
            'registered_at': timezone.localtime(ticket.registered_at).strftime('%H:%M:%S'),
            'category': ticket.get_category_display(),
        })

    response = JsonResponse({'count': total, 'tickets': tickets})
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response


def _active_ticket_for_desk(desk):
    # Only today's tickets are active for the live desk panel. Old CALLED
    # records must not appear on today's display after the service date changes.
    return Ticket.objects.filter(
        service_date=timezone.localdate(), assigned_desk=desk, status=Ticket.CALLED
    ).order_by('service_started_at').first()


def _queue_action_redirect(user, desk_no):
    """Return management users to their combined admin/operator dashboard."""
    if user.role in (User.ADMIN, User.ROOT):
        return redirect(f"{reverse('admin_dashboard')}?desk={desk_no}")
    return redirect('staff_dashboard')

@never_cache
@ensure_csrf_cookie
@login_required
def staff_dashboard(request):
    ensure_desks()
    user = request.user
    is_management_user = (
        user.is_superuser or user.is_staff
        or user.role in (User.ADMIN, User.ROOT)
    )
    if user.role not in (User.STAFF, User.ADMIN, User.ROOT) and not is_management_user:
        return HttpResponseForbidden('Akses ditolak.')
    desk_no = user.assigned_desk
    if is_management_user:
        # Admin/Root tidak wajib memilih loket.
        # Jika membuka /petugas/ tanpa parameter desk, langsung ke Dashboard Admin.
        selected_desk = request.GET.get('desk')
        if selected_desk in (None, '', 'none'):
            return redirect('admin_dashboard')
        try:
            desk_no = int(selected_desk)
        except (TypeError, ValueError):
            return redirect('admin_dashboard')
    desk = Desk.objects.filter(number=desk_no).first()
    if not desk:
        if is_management_user:
            return render(request, 'queues/desk_selection.html', {
                'all_desks': Desk.objects.all().order_by('number'),
                'selection_error': 'Loket tidak ditemukan. Silakan pilih kembali.',
            })
        return HttpResponseForbidden('Akun petugas belum memiliki loket penugasan yang valid.')
    current = _active_ticket_for_desk(desk)
    today = timezone.localdate()  # Asia/Makassar (WITA), from Django settings.
    waiting = waiting_queue_queryset(
        Ticket.objects.filter(service_date=today, status=Ticket.WAITING)
    )[:30]
    context = {
        'desk': desk, 'current': current, 'waiting': waiting,
        'waiting_count': Ticket.objects.filter(service_date=timezone.localdate(), status=Ticket.WAITING).count(),
        'all_desks': Desk.objects.all(),
        'can_choose_desk': is_management_user,
        'registration_open': registration_open()[0],
        'skip_last_called_at': current.last_called_at.isoformat() if current and current.last_called_at else '',
        'completed_tickets': Ticket.objects.filter(
            service_date=timezone.localdate(), status=Ticket.DONE
        ).select_related('assigned_desk', 'handled_by').order_by('-completed_at', '-id')[:20],
        'missed_tickets': Ticket.objects.filter(
            service_date=timezone.localdate(), status=Ticket.MISSED
        ).select_related('assigned_desk', 'handled_by').order_by('-last_called_at', '-id')[:20],
        # Rekap pribadi petugas: hanya tiket yang ditangani akun yang sedang login.
        'completed_count': Ticket.objects.filter(
            service_date=timezone.localdate(), status=Ticket.DONE,
            handled_by=user
        ).count(),
        'missed_count': Ticket.objects.filter(
            service_date=timezone.localdate(), status=Ticket.MISSED,
            handled_by=user
        ).count(),
        'personal_called_count': Ticket.objects.filter(
            service_date=timezone.localdate(), status=Ticket.CALLED,
            handled_by=user
        ).count(),
        'personal_total_count': Ticket.objects.filter(
            service_date=timezone.localdate(), handled_by=user
        ).exclude(status=Ticket.CANCELLED).count(),
    }
    return render(request, 'queues/staff_dashboard.html', context)

@login_required
@require_POST
def call_next(request):
    user = request.user
    if user.role not in (User.STAFF, User.ADMIN, User.ROOT):
        return HttpResponseForbidden('Akses ditolak.')
    try:
        desk_no = int(request.POST.get('desk_no') or user.assigned_desk or 0)
    except ValueError:
        desk_no = 0
    if user.role == User.STAFF and user.assigned_desk != desk_no:
        return HttpResponseForbidden('Petugas hanya dapat menggunakan loket penugasannya.')
    desk = get_object_or_404(Desk, number=desk_no)
    with transaction.atomic():
        desk = Desk.objects.select_for_update().get(pk=desk_no)
        if desk.status != Desk.OPEN:
            messages.error(request, 'Loket sedang tidak berstatus Buka.')
            return _queue_action_redirect(user, desk_no)
        if Ticket.objects.filter(
            service_date=timezone.localdate(), assigned_desk=desk, status=Ticket.CALLED
        ).exists():
            messages.error(request, 'Selesaikan antrean yang sedang ditangani sebelum memanggil nomor berikutnya.')
            return _queue_action_redirect(user, desk_no)
        ticket = waiting_queue_queryset(
            Ticket.objects.select_for_update().filter(
                service_date=timezone.localdate(), status=Ticket.WAITING
            )
        ).first()
        if not ticket:
            messages.info(request, 'Belum ada antrean yang menunggu.')
        else:
            now = timezone.now()
            ticket.status = Ticket.CALLED
            ticket.assigned_desk = desk
            ticket.handled_by = user
            desk.active_operator = user
            desk.save(update_fields=['active_operator', 'updated_at'])
            ticket.service_started_at = now
            ticket.last_called_at = now
            ticket.call_count = 1
            ticket.save(update_fields=['status', 'assigned_desk', 'handled_by', 'service_started_at', 'last_called_at', 'call_count'])
            messages.success(request, f'{ticket.ticket_number} dipanggil ke {desk.name}. Waktu mulai pelayanan tercatat.')
    return _queue_action_redirect(user, desk_no)

@login_required
@require_POST
def finish_current(request):
    user = request.user
    try:
        desk_no = int(request.POST.get('desk_no') or user.assigned_desk or 0)
    except ValueError:
        desk_no = 0
    if user.role == User.STAFF and user.assigned_desk != desk_no:
        return HttpResponseForbidden('Akses loket ditolak.')
    desk = get_object_or_404(Desk, number=desk_no)
    call_next_after = request.POST.get('next') == '1'
    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().filter(
            service_date=timezone.localdate(), assigned_desk=desk, status=Ticket.CALLED
        ).first()
        if not ticket:
            messages.error(request, 'Tidak ada antrean aktif di loket ini.')
            return _queue_action_redirect(user, desk_no)
        now = timezone.now()
        ticket.status = Ticket.DONE
        ticket.completed_at = now
        ticket.save(update_fields=['status', 'completed_at'])
        if call_next_after and desk.status == Desk.OPEN:
            next_ticket = waiting_queue_queryset(
                Ticket.objects.select_for_update().filter(
                    service_date=timezone.localdate(), status=Ticket.WAITING
                )
            ).first()
            if next_ticket:
                next_ticket.status = Ticket.CALLED
                next_ticket.assigned_desk = desk
                next_ticket.handled_by = user
                next_ticket.service_started_at = now
                next_ticket.last_called_at = now
                next_ticket.call_count = 1
                next_ticket.save(update_fields=['status', 'assigned_desk', 'handled_by', 'service_started_at', 'last_called_at', 'call_count'])
                messages.success(request, f'{ticket.ticket_number} selesai. {next_ticket.ticket_number} langsung dipanggil.')
            else:
                messages.success(request, f'{ticket.ticket_number} selesai. Belum ada antrean berikutnya.')
        else:
            messages.success(request, f'{ticket.ticket_number} selesai. Loket siap menunggu instruksi berikutnya.')
    return _queue_action_redirect(user, desk_no)

@login_required
@require_POST
def recall_current(request):
    """Allow repeated recalls, with a 30-second interval between each call."""
    user = request.user
    if user.role not in (User.STAFF, User.ADMIN, User.ROOT):
        return HttpResponseForbidden('Akses ditolak.')
    try:
        desk_no = int(request.POST.get('desk_no') or user.assigned_desk or 0)
    except (TypeError, ValueError):
        desk_no = 0
    if user.role == User.STAFF and user.assigned_desk != desk_no:
        return HttpResponseForbidden('Akses loket ditolak.')

    with transaction.atomic():
        desk = get_object_or_404(Desk.objects.select_for_update(), number=desk_no)
        ticket = Ticket.objects.select_for_update().filter(
            service_date=timezone.localdate(), assigned_desk=desk, status=Ticket.CALLED
        ).first()
        if not ticket:
            messages.error(request, 'Tidak ada antrean yang dapat dipanggil ulang.')
        elif not ticket.last_called_at or (timezone.now() - ticket.last_called_at).total_seconds() < 30:
            messages.error(request, 'Panggilan ulang tersedia 30 detik setelah panggilan terakhir.')
        else:
            ticket.call_count += 1
            ticket.last_called_at = timezone.now()
            ticket.save(update_fields=['call_count', 'last_called_at'])
            messages.success(request, f'Panggilan ulang ke-{ticket.call_count} untuk {ticket.ticket_number} dikirim.')
    return _queue_action_redirect(user, desk_no)

@login_required
@require_POST
def mark_missed(request):
    user = request.user
    if user.role not in (User.STAFF, User.ADMIN, User.ROOT):
        return HttpResponseForbidden('Akses ditolak.')
    try:
        desk_no = int(request.POST.get('desk_no') or user.assigned_desk or 0)
    except (TypeError, ValueError):
        desk_no = 0
    if user.role == User.STAFF and user.assigned_desk != desk_no:
        return HttpResponseForbidden('Petugas hanya dapat menggunakan loket penugasannya.')

    with transaction.atomic():
        desk = get_object_or_404(Desk.objects.select_for_update(), number=desk_no)
        ticket = Ticket.objects.select_for_update().filter(
            service_date=timezone.localdate(), assigned_desk=desk, status=Ticket.CALLED
        ).first()
        if not ticket:
            messages.error(request, 'Tidak ada antrean aktif yang bisa di-skip.')
        else:
            waiting = list(waiting_queue_queryset(
                Ticket.objects.select_for_update().filter(service_date=timezone.localdate(), status=Ticket.WAITING)
            ))
            waiting.insert(min(3, len(waiting)), ticket)
            ticket.status = Ticket.WAITING
            ticket.assigned_desk = None
            ticket.handled_by = None
            ticket.service_started_at = None
            ticket.last_called_at = None
            ticket.call_count = 0
            ticket.skip_count += 1
            for position, queued_ticket in enumerate(waiting, start=1):
                queued_ticket.queue_position = position
                if queued_ticket.pk == ticket.pk:
                    queued_ticket.save(update_fields=[
                        'status','assigned_desk','handled_by','service_started_at',
                        'last_called_at','call_count','skip_count','queue_position'
                    ])
                else:
                    queued_ticket.save(update_fields=['queue_position'])
            messages.success(request, f'{ticket.ticket_number} di-skip dan dipindahkan setelah tiga nomor antrean berikutnya.')
    return _queue_action_redirect(user, desk_no)

@login_required
@require_POST
def skip_and_call_next(request):
    user = request.user
    if user.role not in (User.STAFF, User.ADMIN, User.ROOT):
        return HttpResponseForbidden('Akses ditolak.')
    try:
        desk_no = int(request.POST.get('desk_no') or user.assigned_desk or 0)
    except (TypeError, ValueError):
        desk_no = 0
    if user.role == User.STAFF and user.assigned_desk != desk_no:
        return HttpResponseForbidden('Petugas hanya dapat menggunakan loket penugasannya.')
    with transaction.atomic():
        desk = get_object_or_404(Desk.objects.select_for_update(), number=desk_no)
        ticket = Ticket.objects.select_for_update().filter(service_date=timezone.localdate(), assigned_desk=desk, status=Ticket.CALLED).first()
        if not ticket:
            messages.error(request, 'Tidak ada antrean aktif yang bisa dilewati.')
            return _queue_action_redirect(user, desk_no)
        now = timezone.now()
        ticket.status = Ticket.MISSED
        ticket.completed_at = now
        ticket.save(update_fields=['status', 'completed_at'])
        next_ticket = waiting_queue_queryset(Ticket.objects.select_for_update().filter(service_date=timezone.localdate(), status=Ticket.WAITING)).first()
        if next_ticket and desk.status == Desk.OPEN:
            next_ticket.status = Ticket.CALLED
            next_ticket.assigned_desk = desk
            next_ticket.handled_by = user
            next_ticket.service_started_at = now
            next_ticket.last_called_at = now
            next_ticket.call_count = 1
            next_ticket.save(update_fields=['status','assigned_desk','handled_by','service_started_at','last_called_at','call_count'])
            messages.success(request, f'{ticket.ticket_number} ditandai Terlewat. {next_ticket.ticket_number} dipanggil berikutnya.')
        else:
            messages.success(request, f'{ticket.ticket_number} ditandai Terlewat.')
    return _queue_action_redirect(user, desk_no)

@ensure_csrf_cookie
def display(request):
    ensure_desks()
    return render(request, 'queues/display.html', {'desks': Desk.objects.all()})

@require_GET
def display_data(request):
    ensure_desks()
    payload = []
    for desk in Desk.objects.all():
        current = _active_ticket_for_desk(desk)
        display_staff = None
        if desk.status == Desk.OPEN:
            display_staff = (current.handled_by if current and current.handled_by else None) or desk.active_operator or User.objects.filter(role=User.STAFF, assigned_desk=desk.number, is_active=True).first()
        staff_name = display_staff.display_name if display_staff and display_staff.show_name_on_display else None
        last_called_at = timezone.localtime(current.last_called_at).isoformat() if current and current.last_called_at else None
        payload.append({'number': desk.number, 'name': desk.name, 'status': desk.get_status_display(), 'status_code': desk.status,
                        'ticket': current.ticket_number if current else None,
                        'call_count': current.call_count if current else 0,
                        'last_called_at': last_called_at,
                        'staff': staff_name})
    # Pengumuman selalu mengikuti panggilan paling baru dari loket mana pun.
    # Panggilan tetap ditampilkan meskipun tiketnya sudah selesai dilayani.
    latest_call_ticket = Ticket.objects.filter(
        service_date=timezone.localdate(),
        status__in=(Ticket.CALLED, Ticket.DONE),
        last_called_at__isnull=False,
        assigned_desk__isnull=False,
    ).select_related('assigned_desk').order_by('-last_called_at', '-id').first()
    latest_call = ({
        'ticket': latest_call_ticket.ticket_number,
        'desk': latest_call_ticket.assigned_desk.name,
        'last_called_at': timezone.localtime(latest_call_ticket.last_called_at).isoformat(),
        'call_count': latest_call_ticket.call_count,
        'status': latest_call_ticket.status,
    } if latest_call_ticket else None)
    today_date = timezone.localdate()  # The queue day changes at 00:00 WITA.
    today = Ticket.objects.filter(service_date=today_date)
    waiting_qs = waiting_queue_queryset(today.filter(status=Ticket.WAITING))
    waiting_count = waiting_qs.count()
    waiting = list(waiting_qs.values_list('ticket_number', flat=True)[:8])
    announcement = Announcement.objects.filter(is_active=True).order_by('-created_at', '-id').first()
    response = JsonResponse({
        'desks': payload,
        'waiting': waiting,
        'waiting_count': waiting_count,
        'latest_call': latest_call,
        'announcement': {
            'title': announcement.title,
            'body': announcement.body,
            'pdf_url': request.build_absolute_uri(reverse('announcement_pdf', args=[announcement.pk])) if announcement and announcement.pdf_file else None,
        } if announcement else None,
    })
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response

@require_GET
def announcement_pdf(request, pk):
    announcement = get_object_or_404(
        Announcement,
        pk=pk,
        is_active=True
    )

    if not announcement.pdf_file:
        return HttpResponse('PDF tidak ditemukan.', status=404)

    try:
        response = FileResponse(
            announcement.pdf_file.open('rb'),
            content_type='application/pdf'
        )
        response['Content-Disposition'] = 'inline; filename="pengumuman.pdf"'
        response['Cache-Control'] = 'no-store'
        return response
    except (FileNotFoundError, OSError):
        return HttpResponse('File PDF tidak tersedia.', status=404)

@require_GET
def display_qr(request):
    try:
        import qrcode
        from django.http import HttpResponse
        url = request.build_absolute_uri(reverse('register') + '?token=' + daily_qr_token())
        image = qrcode.make(url)
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        return HttpResponse(buffer.getvalue(), content_type='image/png')
    except ImportError:
        return HttpResponse('Install dependency qrcode[pil] terlebih dahulu.', status=503)


@login_required
@require_GET
def daily_report(request):
    """Laporan harian dan pencarian seluruh tiket berdasarkan tanggal."""
    if request.user.role not in (User.ROOT, User.ADMIN) and not (request.user.is_staff or request.user.is_superuser):
        return HttpResponseForbidden('Akses hanya untuk Admin/Root.')

    raw_date = (request.GET.get('date') or timezone.localdate().isoformat()).strip()
    try:
        selected_date = date.fromisoformat(raw_date)
    except (TypeError, ValueError):
        selected_date = timezone.localdate()
        messages.error(request, 'Format tanggal tidak valid. Menampilkan laporan hari ini.')

    tickets = Ticket.objects.filter(service_date=selected_date).select_related(
        'assigned_desk', 'handled_by'
    ).order_by('daily_number', 'id')

    all_count = tickets.count()
    waiting_count = tickets.filter(status=Ticket.WAITING).count()
    called_count = tickets.filter(status=Ticket.CALLED).count()
    done_count = tickets.filter(status=Ticket.DONE).count()
    missed_count = tickets.filter(status=Ticket.MISSED).count()
    cancelled_count = tickets.filter(status=Ticket.CANCELLED).count()

    service_durations = [t.service_seconds for t in tickets if t.service_seconds is not None]
    average_service_seconds = round(sum(service_durations) / len(service_durations)) if service_durations else 0

    return render(request, 'queues/daily_report.html', {
        'selected_date': selected_date,
        'tickets': tickets,
        'all_count': all_count,
        'waiting_count': waiting_count,
        'called_count': called_count,
        'done_count': done_count,
        'missed_count': missed_count,
        'cancelled_count': cancelled_count,
        'average_service_seconds': average_service_seconds,
        'average_service_minutes': round(average_service_seconds / 60, 1),
    })

@login_required
@require_GET
def export_csv(request):
    if request.user.role not in (User.ROOT, User.ADMIN):
        return HttpResponseForbidden('Akses hanya untuk Admin/Root.')
    raw_date = (request.GET.get('date') or timezone.localdate().isoformat()).strip()
    try:
        selected_date = date.fromisoformat(raw_date)
    except (TypeError, ValueError):
        selected_date = timezone.localdate()
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = f'attachment; filename="laporan_antrean_{selected_date.isoformat()}.csv"'
    writer = csv.writer(response)
    writer.writerow(['Tanggal', 'Nomor Antrean', 'Nama', 'Kategori', 'NIM', 'Waktu Daftar', 'Waktu Mulai Dilayani (saat dipanggil)', 'Waktu Selesai', 'Waktu Tunggu (detik)', 'Waktu Pelayanan (detik)', 'Status', 'Loket', 'Petugas'])
    for t in Ticket.objects.filter(service_date=selected_date).select_related('assigned_desk', 'handled_by').order_by('daily_number'):
        writer.writerow([t.service_date, t.ticket_number, t.visitor_name, t.get_category_display(), t.nim or '', t.registered_at, t.service_started_at or '', t.completed_at or '', t.wait_seconds if t.wait_seconds is not None else '', t.service_seconds if t.service_seconds is not None else '', t.get_status_display(), t.assigned_desk.name if t.assigned_desk else '', t.handled_by.display_name if t.handled_by else ''])
    return response
