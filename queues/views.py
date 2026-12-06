import csv
import io
import re
from datetime import time
from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import ensure_csrf_cookie
from accounts.models import User
from .models import Announcement, DailyCounter, Desk, ServiceControl, Ticket


def ensure_desks():
    for number in range(1, 5):
        Desk.objects.get_or_create(number=number, defaults={'name': f'Loket {number}'})


def registration_open():
    control = ServiceControl.current()
    if control.mode == ServiceControl.FORCE_OPEN:
        return True, 'Pendaftaran dibuka oleh Admin.'
    if control.mode == ServiceControl.FORCE_CLOSED:
        return False, 'Pendaftaran ditutup oleh Admin.'
    now = timezone.localtime()
    weekday = now.weekday()  # Monday=0
    current = now.time().replace(tzinfo=None)
    if weekday <= 3:
        periods = [(time(8, 0), time(12, 0)), (time(14, 0), time(16, 0))]
    elif weekday == 4:
        periods = [(time(8, 0), time(12, 0))]
    else:
        periods = []
    is_open = any(start <= current < end for start, end in periods)
    return is_open, 'Pendaftaran mengikuti jadwal operasional.' if is_open else 'Pendaftaran sedang tutup, di luar jam operasional.'


def home(request):
    ensure_desks()
    open_now, reason = registration_open()
    desks = Desk.objects.all()
    return render(request, 'queues/home.html', {'registration_open': open_now, 'registration_reason': reason, 'desks': desks})


def register(request):
    ensure_desks()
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

    if request.method == 'POST':
        open_now, reason = registration_open()
        if not open_now:
            messages.error(request, reason)
            return redirect('register')

        form_data = {
            'category': request.POST.get('category', Ticket.STUDENT),
            'visitor_name': request.POST.get('visitor_name', '').strip()[:120],
            'nim': request.POST.get('nim', '').strip(),
        }
        name = form_data['visitor_name']
        category = form_data['category']
        nim = form_data['nim']

        if not name:
            form_error = 'Nama lengkap wajib diisi.'
        elif category not in (Ticket.STUDENT, Ticket.GENERAL):
            form_error = 'Jenis pengunjung tidak valid.'
        elif category == Ticket.STUDENT and not re.fullmatch(r'\d{13}', nim):
            nim_error = 'NIM harus terdiri dari 13 angka.'
            nim_error_kind = 'format'
        elif category == Ticket.STUDENT and Ticket.objects.filter(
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
            except IntegrityError:
                # A simultaneous request may have created an active ticket for this NIM.
                if category == Ticket.STUDENT:
                    nim_error = 'NIM ini sudah memiliki antrean aktif. Mengganti nama tidak membuat antrean baru. Silakan cek tiket menggunakan NIM ini.'
                    nim_error_kind = 'active'
                else:
                    form_error = 'Pendaftaran tidak berhasil. Periksa kembali data Anda.'

    return render(request, 'queues/register.html', {
        'registration_open': open_now,
        'registration_reason': reason,
        'form_data': form_data,
        'nim_error': nim_error,
        'nim_error_kind': nim_error_kind,
        'form_error': form_error,
    })

def ticket_detail(request, token):
    ticket = get_object_or_404(Ticket, public_token=token)
    ahead = Ticket.objects.filter(service_date=ticket.service_date, status=Ticket.WAITING, registered_at__lt=ticket.registered_at).count() if ticket.status == Ticket.WAITING else 0
    return render(request, 'queues/ticket.html', {'ticket': ticket, 'ahead': ahead})


def ticket_lookup(request):
    """Look up student history by NIM only, or general visitor history by name."""
    search_results = []
    search_type = Ticket.STUDENT
    searched_name = ''
    searched_nim = ''

    if request.method == 'POST':
        search_type = request.POST.get('search_type', Ticket.STUDENT).strip()
        searched_name = request.POST.get('visitor_name', '').strip()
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
    ).order_by('registered_at', 'id')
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
    return Ticket.objects.filter(assigned_desk=desk, status=Ticket.CALLED).order_by('service_started_at').first()


def _queue_action_redirect(user, desk_no):
    """Return management users to their combined admin/operator dashboard."""
    if user.role in (User.ADMIN, User.ROOT):
        return redirect(f"{reverse('admin_dashboard')}?desk={desk_no}")
    return redirect('staff_dashboard')

@login_required
def staff_dashboard(request):
    ensure_desks()
    user = request.user
    if user.role not in (User.STAFF, User.ADMIN, User.ROOT):
        return HttpResponseForbidden('Akses ditolak.')
    desk_no = user.assigned_desk
    if user.role in (User.ADMIN, User.ROOT):
        try:
            desk_no = int(request.GET.get('desk', desk_no or 1))
        except ValueError:
            desk_no = 1
    desk = Desk.objects.filter(number=desk_no).first()
    if not desk:
        return HttpResponseForbidden('Pilih loket yang valid.')
    current = _active_ticket_for_desk(desk)
    waiting = Ticket.objects.filter(service_date=timezone.localdate(), status=Ticket.WAITING).order_by('registered_at', 'id')[:30]
    context = {
        'desk': desk, 'current': current, 'waiting': waiting,
        'waiting_count': Ticket.objects.filter(service_date=timezone.localdate(), status=Ticket.WAITING).count(),
        'all_desks': Desk.objects.all(),
        'can_choose_desk': user.role in (User.ADMIN, User.ROOT),
        'registration_open': registration_open()[0],
        'missed_ready': bool(current and current.call_count >= 2 and current.last_called_at and (timezone.now() - current.last_called_at).total_seconds() >= 120),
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
        if Ticket.objects.filter(assigned_desk=desk, status=Ticket.CALLED).exists():
            messages.error(request, 'Selesaikan antrean yang sedang ditangani sebelum memanggil nomor berikutnya.')
            return _queue_action_redirect(user, desk_no)
        ticket = Ticket.objects.select_for_update().filter(service_date=timezone.localdate(), status=Ticket.WAITING).order_by('registered_at', 'id').first()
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
        ticket = Ticket.objects.select_for_update().filter(assigned_desk=desk, status=Ticket.CALLED).first()
        if not ticket:
            messages.error(request, 'Tidak ada antrean aktif di loket ini.')
            return _queue_action_redirect(user, desk_no)
        now = timezone.now()
        ticket.status = Ticket.DONE
        ticket.completed_at = now
        ticket.save(update_fields=['status', 'completed_at'])
        if call_next_after and desk.status == Desk.OPEN:
            next_ticket = Ticket.objects.select_for_update().filter(service_date=timezone.localdate(), status=Ticket.WAITING).order_by('registered_at', 'id').first()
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
    user = request.user
    try:
        desk_no = int(request.POST.get('desk_no') or user.assigned_desk or 0)
    except ValueError:
        desk_no = 0
    if user.role == User.STAFF and user.assigned_desk != desk_no:
        return HttpResponseForbidden('Akses loket ditolak.')
    ticket = Ticket.objects.filter(assigned_desk_id=desk_no, status=Ticket.CALLED).first()
    if not ticket:
        messages.error(request, 'Tidak ada antrean yang dapat dipanggil ulang.')
    elif ticket.call_count >= 2:
        messages.error(request, 'Panggilan ulang hanya dapat dilakukan satu kali.')
    elif not ticket.last_called_at or (timezone.now() - ticket.last_called_at).total_seconds() < 120:
        messages.error(request, 'Tunggu dua menit sebelum panggilan ulang.')
    else:
        ticket.call_count = 2
        ticket.last_called_at = timezone.now()
        ticket.save(update_fields=['call_count', 'last_called_at'])
        messages.success(request, f'Panggilan ulang {ticket.ticket_number} dikirim.')
    return _queue_action_redirect(user, desk_no)

@login_required
@require_POST
def mark_missed(request):
    user = request.user
    try:
        desk_no = int(request.POST.get('desk_no') or user.assigned_desk or 0)
    except ValueError:
        desk_no = 0
    if user.role == User.STAFF and user.assigned_desk != desk_no:
        return HttpResponseForbidden('Akses loket ditolak.')
    ticket = Ticket.objects.filter(assigned_desk_id=desk_no, status=Ticket.CALLED).first()
    if ticket and ticket.call_count >= 2 and ticket.last_called_at and (timezone.now() - ticket.last_called_at).total_seconds() >= 120:
        ticket.status = Ticket.MISSED
        ticket.save(update_fields=['status'])
        messages.success(request, f'{ticket.ticket_number} ditandai Terlewat.')
    else:
        messages.error(request, 'Panggilan ulang dan waktu tunggu dua menit harus dipenuhi terlebih dahulu.')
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
        display_staff = (current.handled_by if current and current.handled_by else None) or desk.active_operator or User.objects.filter(role=User.STAFF, assigned_desk=desk.number, is_active=True).first()
        photo_url = None
        if display_staff and display_staff.profile_photo:
            photo_url = request.build_absolute_uri(display_staff.profile_photo.url)
        staff_name = display_staff.display_name if display_staff and display_staff.show_name_on_display else None
        payload.append({'number': desk.number, 'name': desk.name, 'status': desk.get_status_display(), 'status_code': desk.status,
                        'ticket': current.ticket_number if current else None,
                        'staff': staff_name,
                        'photo': photo_url})
    today = Ticket.objects.filter(service_date=timezone.localdate())
    waiting = list(today.filter(status=Ticket.WAITING).order_by('registered_at', 'id').values_list('ticket_number', flat=True)[:8])
    announcement = Announcement.objects.filter(is_active=True).first()
    return JsonResponse({'desks': payload, 'waiting': waiting, 'announcement': {'title': announcement.title, 'body': announcement.body} if announcement else None})

@require_GET
def display_qr(request):
    try:
        import qrcode
        from django.http import HttpResponse
        url = request.build_absolute_uri(reverse('register'))
        image = qrcode.make(url)
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        return HttpResponse(buffer.getvalue(), content_type='image/png')
    except ImportError:
        return HttpResponse('Install dependency qrcode[pil] terlebih dahulu.', status=503)

@login_required
@require_GET
def export_csv(request):
    if request.user.role not in (User.ROOT, User.ADMIN):
        return HttpResponseForbidden('Akses hanya untuk Admin/Root.')
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = 'attachment; filename="laporan_antrean_umkt.csv"'
    writer = csv.writer(response)
    writer.writerow(['Tanggal', 'Nomor Antrean', 'Nama', 'Kategori', 'NIM', 'Waktu Daftar', 'Waktu Mulai Dilayani (saat dipanggil)', 'Waktu Selesai', 'Waktu Tunggu (detik)', 'Waktu Pelayanan (detik)', 'Status', 'Loket', 'Petugas'])
    for t in Ticket.objects.select_related('assigned_desk', 'handled_by').order_by('service_date', 'daily_number'):
        writer.writerow([t.service_date, t.ticket_number, t.visitor_name, t.get_category_display(), t.nim or '', t.registered_at, t.service_started_at or '', t.completed_at or '', t.wait_seconds if t.wait_seconds is not None else '', t.service_seconds if t.service_seconds is not None else '', t.get_status_display(), t.assigned_desk.name if t.assigned_desk else '', t.handled_by.display_name if t.handled_by else ''])
    return response
