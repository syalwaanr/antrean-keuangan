
from functools import wraps
from io import BytesIO
from PIL import Image, ImageOps
from django.core.files.base import ContentFile
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth import get_user_model
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.cache import never_cache
from django.utils import timezone
from queues.models import Announcement, Desk, ServiceControl, Ticket

User = get_user_model()


def prepare_profile_photo(user, uploaded):
    if not uploaded:
        return

    image = ImageOps.exif_transpose(Image.open(uploaded)).convert('RGB')
    image.thumbnail((600, 600))

    output = BytesIO()
    image.save(output, format='WEBP', quality=82, method=6)

    safe_name = ''.join(
        ch for ch in user.username if ch.isalnum() or ch in ('-', '_')
    ) or 'petugas'

    user.profile_photo.save(
        f'{safe_name}.webp',
        ContentFile(output.getvalue()),
        save=False
    )


def management_required(view):
    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        if (
            request.user.role not in (User.ROOT, User.ADMIN)
            and not (request.user.is_staff or request.user.is_superuser)
        ):
            return HttpResponseForbidden('Akses hanya untuk Admin atau Root.')
        return view(request, *args, **kwargs)
    return wrapped


@never_cache
@ensure_csrf_cookie
def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        user = authenticate(request, username=username, password=password)

        if user is not None and user.is_active:
            login(request, user)
            return redirect('dashboard')

        messages.error(
            request,
            'Username atau password salah, atau akun sedang nonaktif.'
        )

    return render(request, 'registration/login.html')


@login_required
@require_POST
def logout_view(request):
    logout(request)
    return redirect('home')


@login_required
@require_POST
def toggle_display_name(request):
    request.user.show_name_on_display = not request.user.show_name_on_display
    request.user.save(update_fields=['show_name_on_display'])

    state = 'ditampilkan' if request.user.show_name_on_display else 'disembunyikan'

    messages.success(
        request,
        f'Nama petugas sekarang {state} pada tampilan mahasiswa dan Display TV.'
    )

    if request.user.role in (User.ROOT, User.ADMIN):
        desk = request.POST.get('desk', '1')

        try:
            desk = int(desk)
        except (TypeError, ValueError):
            desk = 1

        return redirect(f"{reverse('admin_dashboard')}?desk={desk}")

    return redirect('staff_dashboard')


@login_required
def dashboard(request):
    # Admin/Root and Django staff/superusers go straight to the admin dashboard.
    if (
        request.user.is_superuser
        or request.user.is_staff
        or request.user.role in (User.ROOT, User.ADMIN)
    ):
        return redirect('admin_dashboard')

    return redirect('staff_dashboard')


@login_required
def profile(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        return_to_admin = request.POST.get('return_to') == 'admin'

        if action == 'profile':
            request.user.full_name = request.POST.get(
                'full_name', ''
            ).strip()[:120]

            old_photo_name = (
                request.user.profile_photo.name
                if request.user.profile_photo else ''
            )

            # UPLOAD FOTO BARU
            if request.FILES.get('profile_photo'):
                try:
                    uploaded_photo = request.FILES['profile_photo']

                    if uploaded_photo.size > 8 * 1024 * 1024:
                        messages.error(
                            request,
                            'Ukuran foto maksimal 8 MB sebelum kompresi.'
                        )
                        return redirect(
                            'admin_dashboard' if return_to_admin else 'profile'
                        )

                    prepare_profile_photo(request.user, uploaded_photo)
                    request.user.save()

                    # Hapus foto lama setelah foto baru berhasil disimpan.
                    new_photo_name = (
                        request.user.profile_photo.name
                        if request.user.profile_photo else ''
                    )

                    if old_photo_name and old_photo_name != new_photo_name:
                        request.user.profile_photo.storage.delete(old_photo_name)

                except Exception:
                    messages.error(
                        request,
                        'File foto tidak dapat dibaca. Gunakan JPG, PNG, atau WebP.'
                    )
                    return redirect(
                        'admin_dashboard' if return_to_admin else 'profile'
                    )

                messages.success(
                    request,
                    'Foto dan profil berhasil diperbarui.'
                )

            # HAPUS FOTO PROFIL
            elif request.POST.get('remove_profile_photo') == '1':
                if request.user.profile_photo:
                    request.user.profile_photo.delete(save=False)

                request.user.save()

                messages.success(
                    request,
                    'Foto profil berhasil dihapus.'
                )

            # SIMPAN NAMA TANPA MENGUBAH FOTO
            else:
                request.user.save()

                messages.success(
                    request,
                    'Informasi profil berhasil diperbarui.'
                )

        # UBAH PASSWORD
        elif action == 'password':
            form = PasswordChangeForm(request.user, request.POST)

            if form.is_valid():
                user = form.save()
                update_session_auth_hash(request, user)

                messages.success(
                    request,
                    'Password berhasil diubah.'
                )
            else:
                for field_errors in form.errors.values():
                    for error in field_errors:
                        messages.error(request, error)

        return redirect(
            'admin_dashboard' if return_to_admin else 'profile'
        )

    return render(request, 'accounts/profile.html')


@never_cache
@ensure_csrf_cookie
@management_required
def admin_dashboard(request):
    # Admin and Root can also work as the operator of any selected desk.
    for n in (1, 2, 3, 4):
        Desk.objects.get_or_create(
            number=n,
            defaults={'name': f'Loket {n}'}
        )

    desks = Desk.objects.all()

    try:
        selected_no = int(request.GET.get('desk', '1'))
    except (TypeError, ValueError):
        selected_no = 1

    if selected_no not in (1, 2, 3, 4):
        selected_no = 1

    selected_desk = Desk.objects.get(number=selected_no)
    control = ServiceControl.current()

    today_tickets = Ticket.objects.filter(
        service_date=timezone.localdate()
    )

    current_ticket = today_tickets.filter(
        assigned_desk=selected_desk,
        status=Ticket.CALLED
    ).select_related('handled_by').first()

    waiting_tickets = today_tickets.filter(
        status=Ticket.WAITING
    ).order_by('registered_at', 'id')[:30]

    missed_ready = bool(
        current_ticket
        and current_ticket.call_count >= 2
        and current_ticket.last_called_at
        and (timezone.now() - current_ticket.last_called_at).total_seconds() >= 120
    )

    staff_recap = User.objects.filter(
        role=User.STAFF, is_active=True
    ).annotate(
        done_today=Count(
            'handled_tickets',
            filter=Q(handled_tickets__service_date=timezone.localdate(),
                     handled_tickets__status=Ticket.DONE)
        ),
        missed_today=Count(
            'handled_tickets',
            filter=Q(handled_tickets__service_date=timezone.localdate(),
                     handled_tickets__status=Ticket.MISSED)
        ),
        active_today=Count(
            'handled_tickets',
            filter=Q(handled_tickets__service_date=timezone.localdate(),
                     handled_tickets__status=Ticket.CALLED)
        ),
        total_today=Count(
            'handled_tickets',
            filter=Q(handled_tickets__service_date=timezone.localdate())
                 & ~Q(handled_tickets__status=Ticket.CANCELLED)
        ),
    ).order_by('assigned_desk', 'full_name', 'username')

    context = {
        'staff_recap': staff_recap,
        'users': User.objects.all().order_by('role', 'username'),
        'desks': desks,
        'selected_desk': selected_desk,
        'current_ticket': current_ticket,
        'waiting_tickets': waiting_tickets,
        'missed_ready': missed_ready,
        'control': control,
        'waiting_count': today_tickets.filter(status=Ticket.WAITING).count(),
        'called_count': today_tickets.filter(status=Ticket.CALLED).count(),
        'done_count': today_tickets.filter(status=Ticket.DONE).count(),
        'recent_tickets': today_tickets.order_by('-registered_at')[:12],
        'announcements': Announcement.objects.order_by('-created_at')[:5],
    }

    return render(request, 'accounts/admin_dashboard.html', context)


@management_required
@require_POST
def announcement_manage(request):
    action = request.POST.get('action')
    if action == 'add':
        title = request.POST.get('title', '').strip()[:150]
        body = request.POST.get('body', '').strip()
        uploaded_pdf = request.FILES.get('pdf_file')
        if not title:
            messages.error(request, 'Judul pengumuman wajib diisi.')
        elif not body and not uploaded_pdf:
            messages.error(request, 'Isi pengumuman atau file PDF wajib diisi.')
        elif uploaded_pdf and (not uploaded_pdf.name.lower().endswith('.pdf') or uploaded_pdf.content_type not in ('application/pdf', 'application/x-pdf')):
            messages.error(request, 'File harus berupa PDF.')
        elif uploaded_pdf and uploaded_pdf.size > 10 * 1024 * 1024:
            messages.error(request, 'Ukuran PDF maksimal 10 MB.')
        else:
            Announcement.objects.create(title=title, body=body, pdf_file=uploaded_pdf, is_active=True)
            messages.success(request, 'Pengumuman berhasil ditambahkan ke Display TV.')
    elif action == 'toggle':
        item = get_object_or_404(Announcement, pk=request.POST.get('announcement_id'))
        item.is_active = not item.is_active
        item.save(update_fields=['is_active'])
        messages.success(request, 'Status pengumuman diperbarui.')
    elif action == 'delete':
        item = get_object_or_404(Announcement, pk=request.POST.get('announcement_id'))
        item.delete()
        messages.success(request, 'Pengumuman dihapus.')
    return redirect('admin_dashboard')


@management_required
@require_POST
def registration_mode(request):
    control = ServiceControl.current()
    mode = request.POST.get('mode')

    if mode not in (
        ServiceControl.AUTO,
        ServiceControl.FORCE_OPEN,
        ServiceControl.FORCE_CLOSED
    ):
        messages.error(request, 'Mode pendaftaran tidak valid.')
    else:
        control.mode = mode
        control.updated_by = request.user
        control.save()

        messages.success(
            request,
            'Pengaturan pendaftaran berhasil diperbarui.'
        )

    return redirect('admin_dashboard')


@management_required
def account_create(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        full_name = request.POST.get('full_name', '').strip()
        password = request.POST.get('password', '')
        role = request.POST.get('role', User.STAFF)
        desk = request.POST.get('assigned_desk') or None

        if role not in (User.ADMIN, User.STAFF):
            messages.error(
                request,
                'Akun Root hanya dapat dibuat melalui pengaturan awal server.'
            )

        elif not username or not password or not full_name:
            messages.error(
                request,
                'Nama, username, dan password wajib diisi.'
            )

        elif len(password) < 8:
            messages.error(request, 'Password minimal 8 karakter.')

        elif User.objects.filter(username=username).exists():
            messages.error(request, 'Username sudah digunakan.')

        elif role == User.STAFF and not desk:
            messages.error(
                request,
                'Petugas harus ditetapkan ke loket.'
            )

        else:
            created = User.objects.create_user(
                username=username,
                password=password,
                full_name=full_name,
                role=role,
                assigned_desk=desk if role == User.STAFF else None
            )

            if request.FILES.get('profile_photo'):
                try:
                    prepare_profile_photo(
                        created,
                        request.FILES['profile_photo']
                    )
                    created.save()
                except Exception:
                    messages.warning(
                        request,
                        'Akun dibuat, tetapi foto tidak dapat diproses.'
                    )

            messages.success(
                request,
                f'Akun {username} berhasil dibuat.'
            )

            return redirect('admin_dashboard')

    return render(
        request,
        'accounts/account_form.html',
        {'mode': 'Tambah', 'desks': Desk.objects.all()}
    )


@management_required
def account_edit(request, user_id):
    target = get_object_or_404(User, pk=user_id)

    if target.role == User.ROOT and request.user.role != User.ROOT:
        return HttpResponseForbidden('Akun Root dilindungi.')

    if target.role == User.ROOT and request.user.pk == target.pk:
        messages.info(
            request,
            'Pengaturan identitas Root tersedia di halaman Profil Saya.'
        )
        return redirect('profile')

    if request.method == 'POST':
        new_username = request.POST.get('username', '').strip()

        if not new_username or User.objects.exclude(pk=target.pk).filter(
            username=new_username
        ).exists():
            messages.error(
                request,
                'Username kosong atau sudah digunakan.'
            )
            return redirect('account_edit', user_id=target.id)

        target.username = new_username
        target.full_name = request.POST.get('full_name', '').strip()[:120]

        new_role = request.POST.get('role', target.role)

        if target.role != User.ROOT and new_role in (User.ADMIN, User.STAFF):
            target.role = new_role

        selected_desk = request.POST.get('assigned_desk') or None

        if target.role == User.STAFF and not selected_desk:
            messages.error(
                request,
                'Petugas harus memiliki penempatan loket.'
            )
            return redirect('account_edit', user_id=target.id)

        target.assigned_desk = (
            selected_desk if target.role == User.STAFF else None
        )

        if request.FILES.get('profile_photo'):
            try:
                if request.FILES['profile_photo'].size > 8 * 1024 * 1024:
                    messages.error(
                        request,
                        'Ukuran foto maksimal 8 MB sebelum kompresi.'
                    )
                    return redirect('account_edit', user_id=target.id)

                prepare_profile_photo(
                    target,
                    request.FILES['profile_photo']
                )

            except Exception:
                messages.error(
                    request,
                    'File foto tidak dapat dibaca.'
                )
                return redirect('account_edit', user_id=target.id)

        target.save()

        new_password = request.POST.get('new_password', '')

        if new_password:
            if len(new_password) < 8:
                messages.error(
                    request,
                    'Password baru minimal 8 karakter. Profil lainnya sudah tersimpan.'
                )
                return redirect('account_edit', user_id=target.id)

            target.set_password(new_password)
            target.save(update_fields=['password'])

        messages.success(request, 'Akun berhasil diperbarui.')

        return redirect('admin_dashboard')

    return render(
        request,
        'accounts/account_form.html',
        {
            'mode': 'Edit',
            'target': target,
            'desks': Desk.objects.all()
        }
    )


@management_required
@require_POST
def account_toggle(request, user_id):
    target = get_object_or_404(User, pk=user_id)

    if target.role == User.ROOT:
        messages.error(
            request,
            'Akun Root tidak dapat dinonaktifkan.'
        )

    elif target.pk == request.user.pk:
        messages.error(
            request,
            'Kamu tidak dapat menonaktifkan akun sendiri.'
        )

    else:
        target.is_active = not target.is_active
        target.save(
            update_fields=['is_active', 'is_staff', 'is_superuser']
        )

        messages.success(
            request,
            f'Akun {target.username} '
            + ('diaktifkan.' if target.is_active else 'dinonaktifkan.')
        )

    return redirect('admin_dashboard')


@management_required
@require_POST
def account_delete(request, user_id):
    target = get_object_or_404(User, pk=user_id)

    if target.role == User.ROOT or target.pk == request.user.pk:
        messages.error(
            request,
            'Akun Root atau akun yang sedang digunakan tidak dapat dihapus.'
        )

    else:
        username = target.username
        target.delete()

        messages.success(
            request,
            f'Akun {username} berhasil dihapus.'
        )

    return redirect('admin_dashboard')


@login_required
@require_POST
def desk_status(request, desk_no):
    desk = get_object_or_404(Desk, number=desk_no)

    if request.user.role == User.STAFF:
        if request.user.assigned_desk != desk.number:
            return HttpResponseForbidden(
                'Petugas hanya dapat mengubah loket penugasannya.'
            )

    status = request.POST.get('status')

    if status not in (Desk.OPEN, Desk.BREAK, Desk.CLOSED):
        messages.error(request, 'Status loket tidak valid.')

    else:
        from queues.models import Ticket

        active = Ticket.objects.filter(
            service_date=timezone.localdate(),
            assigned_desk=desk,
            status=Ticket.CALLED
        ).exists()

        if active and status != Desk.OPEN:
            messages.error(
                request,
                'Selesaikan atau teruskan antrean yang sedang dipanggil sebelum mengubah status loket.'
            )

        else:
            desk.status = status
            desk.save(update_fields=['status', 'updated_at'])

            messages.success(
                request,
                f'{desk.name} sekarang {desk.get_status_display()}.'
            )

    if request.user.role in (User.ROOT, User.ADMIN):
        try:
            return_desk = int(
                request.POST.get('return_desk', desk.number)
            )
        except (TypeError, ValueError):
            return_desk = desk.number

        return redirect(f"/admin-panel/?desk={return_desk}")

    return redirect('staff_dashboard')
