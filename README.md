# Sistem Antrean Keuangan UMKT — Django Prototype

Versi pengembangan ulang dari prototipe PHP yang dikirim untuk diuji secara lokal sebelum dipasang ke hosting. Aplikasi ini menggunakan Django, SQLite untuk uji lokal, dan siap dikonfigurasi ke PostgreSQL saat deployment.

## Fitur dalam prototipe

- Tema antarmuka ungu dan layout responsif untuk laptop/ponsel.
- Peran Root, Admin, dan Petugas.
- Root dibuat melalui perintah khusus dan dilindungi dari penghapusan/nonaktif melalui panel aplikasi. Hak Root dikelola oleh aplikasi, bukan akses superuser Django yang dapat melewati perlindungan akun.
- Admin dapat membuat, mengedit, menonaktifkan, mengaktifkan, dan menghapus akun Admin/Petugas lain. Admin tidak dapat menghapus atau menonaktifkan Root.
- Petugas hanya dapat mengubah status loket yang ditugaskan kepadanya.
- Admin dapat mengatur status semua loket dan mode pendaftaran: otomatis, buka manual, atau tutup manual.
- Jam otomatis: Senin–Kamis 08.00–12.00 dan 14.00–16.00 WITA; Jumat 08.00–12.00 WITA; Sabtu–Minggu tutup.
- Pendaftaran mahasiswa melalui NIM 13 digit dan kategori pengunjung umum.
- Satu NIM tidak dapat memiliki lebih dari satu tiket aktif.
- Nomor antrean harian memakai satu urutan angka bersama, dengan awalan A untuk mahasiswa dan B untuk pengunjung umum.
- Petugas menekan **Panggil Berikutnya**. Saat panggilan dibuat, sistem mencatat waktu mulai pelayanan.
- Petugas kemudian memilih **Selesai** atau **Selesai & Panggil Berikutnya**. Pilihan kedua menyelesaikan tiket saat ini dan langsung memanggil tiket yang menunggu berikutnya.
- Panggilan ulang satu kali setelah dua menit; tiket dapat ditandai Terlewat setelah dua menit berikutnya.
- Profil petugas dapat mengubah nama dan foto sendiri. Admin juga dapat mengubah foto melalui manajemen akun. Foto otomatis diperkecil dan dikonversi ke WebP, lalu dapat tampil di Display TV.
- Display TV menampilkan nomor di empat loket, status loket, nama/foto petugas, daftar antrean menunggu, jam, dan QR Code pendaftaran. Data display diperbarui otomatis setiap lima detik.
- Tiket memiliki tautan unik untuk dibuka kembali. Mahasiswa dapat mencari tiket hari ini menggunakan NIM + nama lengkap tanpa mengingat nomor antrean; pengunjung umum tetap menggunakan nomor antrean + nama lengkap karena tidak memiliki NIM.
- Tidak ada penguncian berdasarkan perangkat/browser. Mahasiswa tetap dapat membuka website dari HP atau perangkat lain. Jika lupa nomor atau tautan tiket, gunakan menu Cek Tiket dengan NIM + nama lengkap; untuk pengunjung umum gunakan nomor antrean + nama lengkap. Satu NIM tetap dibatasi hanya memiliki satu antrean aktif. Karena tidak ada ikatan perangkat, fitur Admin untuk melepas kunci perangkat tidak diperlukan.
- Admin dapat mengunduh CSV riwayat antrean.

## Pembaruan versi 4

- Validasi NIM 13 digit ditampilkan sebagai peringatan kuning tepat di bawah kolom NIM.
- Validasi panjang/format NIM dilakukan langsung di browser sebelum formulir dikirim, sehingga kesalahan jumlah digit tidak memuat ulang halaman dan isian nama/NIM tetap ada.
- Validasi di server tetap aktif. Jika NIM masih memiliki antrean aktif atau terjadi konflik saat pengiriman bersamaan, halaman menampilkan kembali nama dan NIM yang sudah diisi beserta peringatan di bawah kolom NIM.

## Persyaratan

- Python 3.10 atau lebih baru.
- Koneksi internet saat pertama kali memasang dependencies.
- Windows 10/11 dapat menjalankan aplikasi ini tanpa XAMPP.

## Cara menjalankan di Windows

1. Ekstrak ZIP ini ke folder yang mudah ditemukan, misalnya `C:\\Sistem_Antrean_UMKT_Django`.
2. Buka folder tersebut, klik address bar File Explorer, ketik `cmd`, lalu tekan Enter.
3. Buat virtual environment:

   ```bat
   py -m venv .venv
   ```

4. Aktifkan:

   ```bat
   .venv\\Scripts\\activate
   ```

5. Pasang paket:

   ```bat
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

6. Buat tabel database:

   ```bat
   python manage.py migrate
   python manage.py check
   ```

7. Buat akun Root pertama:

   ```bat
   python manage.py create_root
   ```

   Masukkan username, nama, dan password Root saat diminta. Password tidak ditampilkan saat diketik.

8. Jalankan server lokal:

   ```bat
   python manage.py runserver
   ```

9. Buka `http://127.0.0.1:8000/`.

Login petugas/admin: `http://127.0.0.1:8000/login/`.
Display TV: `http://127.0.0.1:8000/display/`.

## Uji dari HP atau TV di jaringan Wi-Fi yang sama

1. Pastikan laptop dan HP/TV berada pada Wi-Fi yang sama.
2. Jalankan server dengan:

   ```bat
   python manage.py runserver 0.0.0.0:8000
   ```

3. Di Windows, jalankan `ipconfig`, cari IPv4 Address pada adapter Wi-Fi, misalnya `192.168.1.10`.
4. Dari HP/TV buka `http://192.168.1.10:8000/display/` atau halaman pendaftaran.
5. QR di Display TV akan menggunakan alamat yang dipakai saat membuka display. Jika firewall Windows bertanya, izinkan Python untuk jaringan privat.

## Akun dan hak akses

- **Root**: akun utama. Dibuat pertama kali dengan `python manage.py create_root`. Root tidak dapat dihapus atau dinonaktifkan melalui panel.
- **Admin**: dapat mengelola akun Admin/Petugas lain, jadwal pendaftaran, dan seluruh loket. Admin dapat menonaktifkan atau menghapus admin lain, tetapi tidak dapat mengubah/menghapus Root.
- **Petugas**: ditetapkan ke satu loket oleh Admin. Petugas dapat mengubah status loket sendiri, memperbarui foto/nama profil sendiri, memanggil, menyelesaikan, dan menandai tiket terlewat di loket tersebut.

## Catatan tentang pengukuran waktu

Dalam versi prototipe ini, tindakan **Panggil** mencatat `service_started_at` dan diperlakukan sebagai awal pelayanan, sesuai alur yang dipilih untuk mengurangi klik petugas. Dengan demikian:

- Waktu tunggu = `service_started_at - registered_at`.
- Waktu pelayanan = `completed_at - service_started_at`.

Definisi ini harus diselaraskan pada dokumen proposal/lembar observasi dan disetujui dosen pembimbing sebelum pengumpulan data sesudah penerapan. Jangan menggabungkan data dengan definisi waktu yang berbeda tanpa penyesuaian metodologis.

## Database dan hosting

- SQLite dipakai untuk tes lokal agar setup awal sederhana.
- Untuk hosting, gunakan PostgreSQL. Aktifkan melalui environment variable `DB_ENGINE=postgresql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, dan `DB_PORT`. Set juga `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, serta `DJANGO_CSRF_TRUSTED_ORIGINS` sesuai domain hosting. Dependencies PostgreSQL dan WhiteNoise sudah tercantum di `requirements.txt`. File media perlu persistent storage atau object storage pada hosting.
- SQLite tidak menguji perilaku penguncian transaksi bersamaan seperti PostgreSQL. Uji konkurensi multi-loket sebelum dipakai operasional.
- Foto profil disimpan di folder `media/profiles/` selama tes lokal.

## Batasan prototipe yang perlu diuji

1. Jalankan dua akun petugas di browser berbeda dan uji pemanggilan hampir bersamaan.
2. Uji pergantian status loket saat ada tiket aktif.
3. Uji buka/tutup manual dan mode jadwal otomatis.
4. Uji NIM duplikat, nomor antrean harian, tiket Terlewat, dan pengunjung umum.
5. Uji scan QR dari HP menggunakan alamat IP laptop.
6. Sebelum hosting: set `DJANGO_SECRET_KEY` yang kuat, `DEBUG=0`, `ALLOWED_HOSTS`, HTTPS, database PostgreSQL, static/media storage, backup, dan konfigurasi keamanan production.

Ini prototipe pengujian lokal, belum disarankan langsung dipakai untuk layanan kampus produksi sebelum seluruh uji di atas selesai.

## Pembaruan versi 5 — Admin sebagai petugas layanan

- Dashboard Root/Admin sekarang menyatukan pengelolaan sistem dan operasional pelayanan.
- Admin/Root dapat memilih Loket 1–4 langsung dari dashboard, melihat nomor aktif dan daftar antrean menunggu, lalu melakukan pemanggilan, panggilan ulang, penyelesaian, atau penyelesaian sekaligus pemanggilan berikutnya.
- Setelah aksi pelayanan, Admin/Root kembali ke dashboard utama dengan loket yang sama tetap terpilih.
- Petugas biasa tetap hanya dapat mengelola loket yang ditugaskan kepadanya.
- Admin/Root dapat mengunggah foto profil langsung dari dashboard. Pengaturan nama dan password tetap tersedia melalui menu Profil Saya.
- Foto Admin yang sedang menangani antrean juga dapat ditampilkan pada Display TV karena tiket mencatat akun `handled_by`.


## Pembaruan fitur versi 6
- Admin/Root dapat melayani antrean dari dashboard Admin dengan memilih loket.
- Admin/Root dan Petugas memiliki pengaturan ON/OFF untuk menampilkan nama pada halaman publik dan Display TV.
- Admin dapat mengubah nama akun petugas melalui Manajemen Akun.
- Pencarian mahasiswa menggunakan NIM + nama; pencarian nama tidak membedakan huruf besar/kecil.
- Pencarian pengunjung umum cukup menggunakan nama; bila nama cocok dengan beberapa tiket, hasil yang cocok ditampilkan.
- Halaman Cek Tiket menampilkan riwayat tiket hingga 50 hasil terbaru.
- Footer mencantumkan kredit pengembang: Syalwanoor Novitania.

Jika memperbarui database dari versi sebelumnya, jalankan `python manage.py migrate` setelah mengganti source code. Jangan menghapus `db.sqlite3` jika ingin mempertahankan data lokal yang sudah ada. Backup database dan folder `media/` sebelum pembaruan.


## Pembaruan fitur versi 6
- Admin/Root dapat melayani antrean dari dashboard Admin dengan memilih loket.
- Admin/Root dan Petugas memiliki pengaturan ON/OFF untuk menampilkan nama pada halaman mahasiswa dan Display TV.
- Petugas dapat mengunggah foto dan mengubah nama profil sendiri; Admin dapat mengubah nama/foto akun petugas melalui Manajemen Akun.
- Sistem mengingat operator aktif pada tiap loket agar nama/foto yang dipilih tetap konsisten di Display TV setelah tiket selesai.
- Pencarian mahasiswa menggunakan NIM + nama; pencarian nama tidak membedakan huruf besar/kecil.
- Pencarian pengunjung umum cukup menggunakan nama; bila nama cocok dengan beberapa tiket, hasil yang cocok ditampilkan.
- Halaman Cek Tiket menampilkan riwayat tiket hingga 50 hasil terbaru.
- Footer mencantumkan kredit pengembang: Syalwanoor Novitania.

Jika memperbarui database dari versi sebelumnya, jalankan `python manage.py migrate` setelah mengganti source code. Jangan menghapus `db.sqlite3` jika ingin mempertahankan data lokal yang sudah ada. Backup database dan folder `media/` sebelum pembaruan.

## Pembaruan versi 9
- Dashboard Admin dan Petugas memperbarui daftar antrean menunggu otomatis setiap 3 detik tanpa perlu refresh manual.
- Pencarian tiket mahasiswa menggunakan NIM saja; semua riwayat dengan NIM tersebut ditampilkan meskipun nama pada catatan berbeda.
- Pencarian pengunjung umum tetap menggunakan nama saja.
- Pendaftaran mahasiswa dibatasi berdasarkan NIM aktif (Menunggu/Dipanggil), bukan kombinasi NIM dan nama. Jika NIM yang sama dicoba dengan nama berbeda, pendaftaran baru tetap ditolak.

Pengujian runtime Django dan uji beban tetap perlu dilakukan di komputer/server target sebelum digunakan untuk operasional kampus.
