# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_preparation.up.sql

Buat migrasi skema tabel persiapan serah terima cuti

Menambahkan kolom atau tabel baru untuk menyimpan data persiapan sebelum cuti 5 hari atau lebih (LV-027 dan LV-028). Sesuai BPMN, karyawan yang cuti >= 5 hari wajib memilih minimal satu persiapan: pengembalian barang inventaris (teks maksimal 200 karakter) dan/atau pengalihan surel kantor (ke karyawan lain selain pemohon). Menambahkan kolom `returned_items` (TEXT CHECK (char_length(returned_items) <= 200)) dan `forward_email_to` (TEXT REFERENCES employees(id)) ke tabel `leave_requests`, serta batasan bahwa `forward_email_to` tidak boleh sama dengan `employee_id`.

- Migrasi 000003_handover_preparation.up.sql berhasil dieksekusi pada database PostgreSQL.
- Kolom returned_items menolak string dengan panjang lebih dari 200 karakter.
- Constraint check_forward_not_self menolak nilai forward_email_to yang bernilai sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN returned_items TEXT CHECK (returned_items IS NULL OR char_length(returned_items) <= 200),
    ADD COLUMN forward_email_to TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_forward_not_self CHECK (forward_email_to IS NULL OR forward_email_to <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_handover_preparation.down.sql

Buat rollback migrasi untuk kolom persiapan serah terima

Menghapus kolom `returned_items` dan `forward_email_to` serta batasan `check_forward_not_self` dari tabel `leave_requests` pada skrip migrasi down.

- Migrasi 000003_handover_preparation.down.sql dapat dieksekusi tanpa eror setelah up diterapkan.
- Kolom returned_items dan forward_email_to terhapus dari tabel leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_forward_not_self,
    DROP COLUMN IF EXISTS forward_email_to,
    DROP COLUMN IF EXISTS returned_items;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui kueri insert dan select pada adapter Store PostgreSQL

Perbarui `selectRequest` dan fungsi `Create` pada `Store` PostgreSQL untuk membaca dan menyimpan kolom `returned_items` dan `forward_email_to` (menggunakan NULL / string kosong sesuai representasi domain LeaveRequest).

- Query Create menyimpan returned_items dan forward_email_to ke PostgreSQL.
- Kueri selectRequest mengembalikan data returned_items dan forward_email_to dengan aman tanpa error parsing NULL.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.returned_items, ''), COALESCE(r.forward_email_to, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, returned_items, forward_email_to)
VALUES ($1, $2, $3, $4, $5, $6, $7, NULLIF($8, ''), NULLIF($9, ''))
RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas LeaveRequest dan validasi persiapan serah terima pada NewRequest

Tambahkan konstanta TraceReturnItems = "LV-027" dan TraceForwardEmail = "LV-028" serta error domain baru: ErrHandoverRequired (jika cuti >= 5 hari tapi tidak ada persiapan), ErrReturnedItemsTooLong (jika inventaris > 200 karakter), dan ErrForwardToSelf (jika surel dialihkan ke diri sendiri). Tambahkan field `ReturnedItems string` dan `ForwardEmailTo string` pada struct `LeaveRequest`. Perbarui fungsi `NewRequest` untuk menerima parameter persiapan `returnedItems string, forwardEmailTo string` atau tambahkan validasi: jika `days >= 5`, minimal salah satu dari `returnedItems` (setelah di-trim tidak kosong) atau `forwardEmailTo` (tidak kosong) harus diisi. Validasi pula bahwa `len([]rune(returnedItems)) <= 200` dan jika `forwardEmailTo != ""`, `forwardEmailTo != employee.ID`. Jika `days < 5`, pastikan field persiapan di-reset atau validasi agar tidak melanggar aturan.

- Pengajuan cuti dengan durasi >= 5 hari tanpa returnedItems dan tanpa forwardEmailTo mengembalikan ErrHandoverRequired
- Pengajuan cuti dengan returnedItems > 200 karakter mengembalikan ErrReturnedItemsTooLong
- Pengajuan cuti dengan forwardEmailTo yang sama dengan ID pemohon mengembalikan ErrForwardToSelf
- Pengajuan cuti < 5 hari tanpa persiapan berhasil dibuat
- Pengajuan cuti >= 5 hari dengan salah satu atau kedua persiapan berhasil dibuat

```go
var (
	ErrHandoverRequired    = errors.New("persiapan serah terima wajib diisi untuk cuti 5 hari atau lebih")
	ErrReturnedItemsTooLong = errors.New("barang inventaris melebihi 200 karakter")
	ErrForwardToSelf        = errors.New("pengalihan surel tidak boleh ke diri sendiri")
)

const (
	TraceReturnItems = "LV-027"
	TraceForwardEmail = "LV-028"
)

// Pada struct LeaveRequest tambahkan field ReturnedItems dan ForwardEmailTo
type LeaveRequest struct {
	// ... existing fields ...
	ReturnedItems  string
	ForwardEmailTo string
}

// Pada NewRequest:
func NewRequest(employee Employee, start, end time.Time, reason string, returnedItems, forwardEmailTo string, now time.Time) (LeaveRequest, error) {
	// ... existing validation ...
	returnedItems = strings.TrimSpace(returnedItems)
	forwardEmailTo = strings.TrimSpace(forwardEmailTo)
	if days >= 5 {
		if returnedItems == "" && forwardEmailTo == "" {
			return LeaveRequest{}, ErrHandoverRequired
		}
	}
	if len([]rune(returnedItems)) > 200 {
		return LeaveRequest{}, ErrReturnedItemsTooLong
	}
	if forwardEmailTo != "" && forwardEmailTo == employee.ID {
		return LeaveRequest{}, ErrForwardToSelf
	}
	// return LeaveRequest dengan ReturnedItems dan ForwardEmailTo
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk persiapan serah terima

Perbarui struct `SubmitInput` dengan menambahkan field `ReturnedItems string `json:"returned_items"`` dan `ForwardEmailTo string `json:"forward_email_to"``. Pada fungsi `Service.Submit`, operkan kedua field tersebut saat memanggil `domain.NewRequest`. Jika pengalihan surel diisi (`in.ForwardEmailTo != ""`), lakukan verifikasi bahwa karyawan target pengalihan surel terdaftar di sistem dengan memanggil `s.Store.Employee(ctx, in.ForwardEmailTo)` atau pengecekan yang setara sebelum menyimpan pengajuan.

- `SubmitInput` memiliki field `ReturnedItems` dan `ForwardEmailTo`
- `Service.Submit` berhasil memproses pengajuan cuti berdurasi >= 5 hari bila data serah terima valid
- `Service.Submit` mengembalikan error dari domain jika validasi serah terima gagal

```go
type SubmitInput struct {
	StartDate      string `json:"start_date"`
	EndDate        string `json:"end_date"`
	Reason         string `json:"reason"`
	ReturnedItems  string `json:"returned_items,omitempty"`
	ForwardEmailTo string `json:"forward_email_to,omitempty"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.ReturnedItems, in.ForwardEmailTo, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Perbarui pemetaan error HTTP handler untuk error validasi serah terima

Perbarui fungsi helper `fail` pada adapter HTTP untuk memetakan error domain baru (`domain.ErrHandoverRequired`, `domain.ErrReturnedItemsTooLong`, `domain.ErrForwardToSelf`) ke status `http.StatusBadRequest` (400) dengan kode problem yang sesuai, misalnya `HANDOVER_REQUIRED`, `RETURNED_ITEMS_TOO_LONG`, dan `FORWARD_TO_SELF`.

- Endpoint POST /api/v1/leave-requests merespon HTTP 400 dengan code HANDOVER_REQUIRED saat cuti >= 5 hari tanpa persiapan
- Endpoint merespon HTTP 400 dengan code RETURNED_ITEMS_TOO_LONG saat returned_items > 200 karakter
- Endpoint merespon HTTP 400 dengan code FORWARD_TO_SELF saat forward_email_to sama dengan pemohon

```go
// Pada fungsi fail(w, r, err):
switch {
case errors.Is(err, domain.ErrHandoverRequired):
	respond(w, http.StatusBadRequest, problem{"HANDOVER_REQUIRED", "Persiapan serah terima wajib dipilih untuk cuti 5 hari atau lebih."})
case errors.Is(err, domain.ErrReturnedItemsTooLong):
	respond(w, http.StatusBadRequest, problem{"RETURNED_ITEMS_TOO_LONG", "Barang inventaris tidak boleh melebihi 200 karakter."})
case errors.Is(err, domain.ErrForwardToSelf):
	respond(w, http.StatusBadRequest, problem{"FORWARD_TO_SELF", "Pengalihan surel tidak boleh ke pemohon sendiri."})
default:
	// existing error handling...
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequestInput dan tipe LeaveRequest pada klien API frontend

Tambahkan properti opsional `returned_items?: string` dan `forward_email_to?: string` pada antarmuka tipe TypeScript `LeaveRequestInput` dan `LeaveRequest` di `frontend/lib/api.ts` agar pemanggil `submitLeaveRequest` dan pembaca respons API dapat mengirim serta menerima data persiapan serah terima inventaris dan pengalihan surel.

- `LeaveRequestInput` menyertakan `returned_items` dan `forward_email_to` sebagai string opsional
- `LeaveRequest` menyertakan field `returned_items` dan `forward_email_to`
- TypeScript build dan lint pada frontend berhasil tanpa error kompilasi tipe

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  returned_items?: string;
  forward_email_to?: string;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: string;
  returned_items?: string;
  forward_email_to?: string;
  // ... other existing fields ...
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirimkan daftar karyawan ke komponen form dan review panel

Perbarui pemanggilan komponen LeaveRequestForm dan LeaveReviewPanel di dalam LeaveWorkspace dengan mengoperkan prop employees (daftar karyawan yang sudah dimuat). Hal ini diperlukan agar form pengajuan dapat menampilkan daftar rekan kerja untuk pengalihan surel (LV-028) dan menyaring pemohon sendiri.

- Komponen LeaveRequestForm menerima prop employees dari LeaveWorkspace
- Komponen LeaveReviewPanel menerima prop employees untuk resolusi nama pengalihan surel jika diperlukan

```tsx
// Di dalam LeaveWorkspace:
<div className="leave-grid">
  <div>
    <LeaveRequestForm
      actorId={actorId}
      employees={employees}
      onSubmitted={reload}
    />
  </div>
  <div>
    {manager && (
      <LeaveReviewPanel
        actorId={actorId}
        requests={requests}
        employees={employees}
        onDecided={reload}
      />
    )}
    <LeaveList
      title="Semua permintaan"
      requests={requests}
      showEmployee={manager}
    />
  </div>
</div>
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input persiapan serah terima inventaris dan pengalihan surel untuk cuti 5 hari atau lebih

Hitung jumlah hari cuti secara inklusif di kedua ujung tanggal (GW-LV-BERANGKAT). Jika hari cuti >= 5 hari, tampilkan bagian formulir persiapan cuti (GW-LV-PERSIAPAN-SPLIT): input teks barang inventaris yang dikembalikan (LV-027, maksimal 200 karakter) dan dropdown pengalihan surel kantor (LV-028, pilihan karyawan selain actorId). Lakukan validasi sebelum submit: jika cuti >= 5 hari, pemohon wajib mengisi minimal salah satu dari kedua persiapan tersebut. Kirimkan returned_items dan forward_email_to saat memanggil submitLeaveRequest.

- Bagian persiapan serah terima hanya tampil atau aktif jika durasi cuti terhitung >= 5 hari
- Form menolak pengajuan jika cuti >= 5 hari tetapi barang inventaris dan pengalihan surel sama-sama kosong
- Input teks barang inventaris memiliki atribut maxLength 200 karakter
- Daftar dropdown karyawan untuk pengalihan surel tidak memuat pemohon (actorId) sendiri
- Field returned_items dan forward_email_to dikirimkan ke fungsi submitLeaveRequest

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees?: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
}

// Hitung hari inklusif
const start = new Date(startDate);
const end = new Date(endDate);
const days = !isNaN(start.getTime()) && !isNaN(end.getTime()) && end >= start
  ? Math.round((end.getTime() - start.getTime()) / (1000 * 60 * 60 * 24)) + 1
  : 0;
const isLongLeave = days >= 5;

// Pada validasi submit:
if (isLongLeave && !returnedItems.trim() && !forwardEmailTo) {
  setError("Cuti 5 hari atau lebih wajib memilih minimal satu persiapan (inventaris atau pengalihan surel).");
  return;
}
const payload: LeaveRequestInput = {
  start_date: startDate,
  end_date: endDate,
  reason,
  ...(isLongLeave && returnedItems.trim() ? { returned_items: returnedItems.trim() } : {}),
  ...(isLongLeave && forwardEmailTo ? { forward_email_to: forwardEmailTo } : {}),
};
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi serah terima inventaris dan pengalihan surel pada kartu review manajer

Perbarui tampilan rincian pengajuan pada ReviewItem di leave-review-panel.tsx. Jika request memiliki returned_items atau forward_email_to, tampilkan blok informasi serah terima (barang yang dikembalikan dan/atau tujuan pengalihan surel kantor).

- Rincian barang inventaris ditampilkan jika request.returned_items terisi
- Rincian pengalihan surel ditampilkan jika request.forward_email_to terisi
- Blok serah terima tidak dirender jika kedua field kosong

```tsx
// Pada tampilan ReviewItem setelah deskripsi rincian cuti:
{(request.returned_items || request.forward_email_to) && (
  <div className="leave-review__handover">
    {request.returned_items && (
      <p className="leave-muted">
        <strong>Inventaris:</strong> {request.returned_items}
      </p>
    )}
    {request.forward_email_to && (
      <p className="leave-muted">
        <strong>Alihkan surel ke:</strong> {request.forward_email_to}
      </p>
    )}
  </div>
)}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi serah terima pada daftar riwayat pengajuan cuti

Perbarui komponen LeaveList agar kolom tabel atau baris deskripsi menampilkan informasi inventaris yang dikembalikan dan/atau pengalihan surel kantor jika pengajuan memiliki data persiapan serah terima.

- Kolom tabel menampilkan ringkasan persiapan inventaris/surel jika data tersedia pada objek permintaan cuti
- Tampilan tabel tetap rapi jika pengajuan tidak memiliki data serah terima

```tsx
// Pada rendering baris tabel LeaveList di bawah keterangan atau catatan:
<td className="leave-muted">
  <div>{r.reviewNote || "—"}</div>
  {(r.returned_items || r.forward_email_to) && (
    <small className="leave-handover-meta">
      {r.returned_items ? `Inventaris: ${r.returned_items}` : ""}
      {r.returned_items && r.forward_email_to ? " · " : ""}
      {r.forward_email_to ? `Surel: ${r.forward_email_to}` : ""}
    </small>
  )}
</td>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk formulir persiapan serah terima dan info meta serah terima

Tambahkan aturan CSS baru di frontend/features/leave/leave.css untuk styling container persiapan serah terima (`.leave-form__handover`), helper teks counter karakter 200 batas inventaris, dan metadata serah terima (`.leave-review__handover`, `.leave-handover-meta`).

- Class .leave-form__handover memberikan batas visual yang jelas untuk bagian persiapan serah terima
- Class .leave-review__handover dan .leave-handover-meta terdefinisi dan tidak menimbulkan benturan style

```css
.leave-form__handover {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: rgba(0, 0, 0, 0.015);
}

.leave-form__char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}

.leave-review__handover {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--color-line);
  font-size: 0.875rem;
}

.leave-handover-meta {
  display: block;
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  margin-top: 2px;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain NewRequest untuk validasi persiapan serah terima inventaris dan email

Perbarui pemanggilan `domain.NewRequest` di `TestNewRequestCountsDaysInclusive`, `TestNewRequestRejectsBadInput`, dan `TestOnlyEmployeesSubmit` agar menyertakan argumen baru `returnedItems` dan `forwardEmailTo`. Tambahkan test case spesifik pada tabel `TestNewRequestRejectsBadInput` untuk: (1) cuti >= 5 hari tanpa serah terima mengembalikan `ErrHandoverRequired`, (2) barang inventaris melebihi 200 karakter mengembalikan `ErrReturnedItemsTooLong`, (3) pengalihan surel ke diri sendiri mengembalikan `ErrForwardToSelf`, dan (4) cuti >= 5 hari dengan minimal satu persiapan (hanya inventaris, hanya forward email, atau keduanya) berhasil dibuat.

- Semua pemanggilan NewRequest pada leave_request_test.go terkompilasi dengan benar dengan argumen tambahan.
- Pengujian memastikan cuti >= 5 hari tanpa serah terima mengembalikan ErrHandoverRequired.
- Pengujian memastikan inventaris > 200 karakter menghasilkan ErrReturnedItemsTooLong.
- Pengujian memastikan forward_email_to == employee.ID menghasilkan ErrForwardToSelf.
- `go test ./backend/internal/leave/domain/...` lulus tanpa error.

```go
func TestNewRequestHandoverValidation(t *testing.T) {
	longStart, longEnd := day(17), day(21) // 5 hari inklusif
	cases := []struct {
		name       string
		items, fwd string
		want       error
	}{
		{"missing both when >= 5 days", "", "", ErrHandoverRequired},
		{"returned items too long", strings.Repeat("a", 201), "", ErrReturnedItemsTooLong},
		{"forward email to self", "", rina.ID, ErrForwardToSelf},
		{"valid with items only", "Laptop", "", nil},
		{"valid with forward only", "", "e-dimas", nil},
		{"valid with both", "Laptop", "e-dimas", nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequest(rina, longStart, longEnd, "Cuti panjang", c.items, c.fwd, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test Service.Submit untuk verifikasi penyimpanan persiapan serah terima

Perbarui pemanggilan `service.Submit` pada `service_test.go` untuk memverifikasi bahwa `ReturnedItems` dan `ForwardEmailTo` diteruskan dengan benar ke domain dan tersimpan dalam entity hasil. Tambahkan test case yang menguji pengajuan cuti >= 5 hari dengan data serah terima tersimpan sukses, serta pengujian bahwa error domain serah terima (seperti `domain.ErrHandoverRequired` atau `domain.ErrForwardToSelf`) diteruskan oleh `Service.Submit`.

- TestSubmitStoresTheRequestWithItsTrace tetap berjalan sukses.
- TestSubmitWithHandoverPreparation memverifikasi field ReturnedItems dan ForwardEmailTo tersimpan dengan tepat pada LeaveRequest.
- `go test ./backend/internal/leave/application/...` lulus pengujian.

```go
func TestSubmitWithHandoverPreparation(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:      "2026-11-17",
		EndDate:        "2026-11-21", // 5 hari
		Reason:         "Liburan",
		ReturnedItems:  "Laptop kantor",
		ForwardEmailTo: "e-dimas",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.ReturnedItems != "Laptop kantor" || got.ForwardEmailTo != "e-dimas" {
		t.Fatalf("unexpected handover data: %+v", got)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambahkan pengujian HTTP handler untuk validasi dan pengiriman serah terima

Perbarui `handler_test.go` untuk menguji pengiriman data `returned_items` dan `forward_email_to` pada endpoint `POST /api/v1/leave-requests`. Tambahkan pengujian yang memverifikasi mapping status HTTP 400 Bad Request ketika `domain.ErrHandoverRequired`, `domain.ErrReturnedItemsTooLong`, atau `domain.ErrForwardToSelf` terjadi.

- Pengujian handler menghasilkan HTTP 400 dengan code 'HANDOVER_REQUIRED' jika cuti >= 5 hari tanpa serah terima.
- Pengujian pengajuan valid dengan serah terima menghasilkan HTTP 201 Created.
- `go test ./backend/internal/leave/adapter/http/...` lulus pengujian.

```go
func TestSubmitHandoverValidationHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Cuti 5 hari tanpa handover
	bodyLong := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Cuti panjang"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyLong)
	if code != http.StatusBadRequest || body["code"] != "HANDOVER_REQUIRED" {
		t.Fatalf("want 400 HANDOVER_REQUIRED, got %d %v", code, body)
	}

	// Cuti 5 hari dengan handover valid
	bodyValid := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Cuti panjang","returned_items":"Laptop","forward_email_to":"e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyValid)
	if code != http.StatusCreated {
		t.Fatalf("want 201 Created, got %d %v", code, body)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui unit test integrasi Store Postgres untuk persistensi kolom serah terima

Perbarui pemanggilan `domain.NewRequest` di `TestCreateDecideAndTrace` agar menyertakan parameter `returnedItems` dan `forwardEmailTo`. Tambahkan asersi bahwa saat pengajuan cuti disimpan dan dimuat ulang (`store.Request`), nilai `ReturnedItems` dan `ForwardEmailTo` tersimpan dan terbaca sesuai data yang dimasukkan.

- Penyimpanan dan pembacaan LeaveRequest dengan data serah terima mengembalikan nilai `ReturnedItems` dan `ForwardEmailTo` yang persis sama.
- `go test ./backend/internal/leave/adapter/postgres/...` lulus pengujian integrasi database.

```go
req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 21, 0, 0, 0, 0, time.UTC), "Acara keluarga", "Kunci loker & monitor", "e-dimas", now)
created, err := store.Create(ctx, req, domain.TraceSubmit)
if err != nil || created.ID == "" {
	t.Fatalf("create: %v %+v", err, created)
}

loaded, err := store.Request(ctx, created.ID)
if err != nil || loaded.ReturnedItems != "Kunci loker & monitor" || loaded.ForwardEmailTo != "e-dimas" {
	t.Fatalf("load handover mismatch: %v %+v", err, loaded)
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · fill

Perbarui pengujian frontend LeaveRequestForm untuk input persiapan cuti 5 hari atau lebih

Perbarui suite pengujian `LeaveRequestForm` di `leave-request-form.test.tsx`: (1) Berikan prop mock `employees` ke komponen `LeaveRequestForm`. (2) Uji bahwa untuk rentang tanggal >= 5 hari (misal 17 s.d. 21 Nov = 5 hari), input pengembalian inventaris (LV-027) dan pilihan pengalihan surel (LV-028) muncul di layar. (3) Uji validasi form bahwa submit ditolak tanpa memanggil API jika cuti >= 5 hari tetapi kedua persiapan kosong. (4) Uji submit berhasil dengan memanggil `submitLeaveRequest` beserta `returned_items` dan `forward_email_to` saat diisi.

- Test memverifikasi kontrol inventaris dan pengalihan surel muncul saat rentang tanggal >= 5 hari.
- Test memvalidasi munculnya pesan alert dan tidak ada panggilan API jika kedua persiapan kosong pada cuti panjang.
- Test memverifikasi submitLeaveRequest menerima payload `returned_items` atau `forward_email_to` saat diisi.
- Semua pengujian `leave-request-form.test.tsx` lulus pada Vitest.

```tsx
it("requires handover preparation when leave is 5 days or more", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  const mockEmployees = [{ id: "e-rina", name: "Rina", role: "EMPLOYEE" }, { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" }];
  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={vi.fn()} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-21");
  await user.type(screen.getByLabelText("Alasan"), "Cuti panjang");

  expect(screen.getByLabelText(/inventaris/i)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent(/minimal satu persiapan/i);
  expect(submit).not.toHaveBeenCalled();

  await user.type(screen.getByLabelText(/inventaris/i), "Laptop kantor");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({ returned_items: "Laptop kantor" }));
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk memverifikasi tampilan data serah terima

Tambahkan pengujian pada `leave-review-panel.test.tsx` untuk memastikan rincian pengembalian barang inventaris (`returned_items`) dan tujuan pengalihan surel (`forward_email_to`) ditampilkan pada kartu review manajer jika data tersebut ada pada request cuti.

- Komponen merender teks 'Laptop & token' dan 'e-dimas' saat properti returned_items dan forward_email_to terisi.
- Pengujian Vitest pada `leave-review-panel.test.tsx` berhasil dieksekusi tanpa error.

```tsx
it("displays handover preparation details if present", () => {
  const reqWithHandover: api.LeaveRequest = {
    ...base,
    days: 5,
    returned_items: "Laptop & token",
    forward_email_to: "e-dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithHandover]} onDecided={vi.fn()} />);

  expect(screen.getByText(/Laptop & token/)).toBeInTheDocument();
  expect(screen.getByText(/e-dimas/)).toBeInTheDocument();
});
```

## Risiko

- Apakah persiapan cuti (LV-027 dan LV-028) diisi pada saat pengajuan awal (Create) atau merupakan tahap/status tersendiri setelah pengajuan sebelum disetujui? Implementasi saat ini mengasumsikan kolom tersimpan pada leave_requests.
- Apakah persiapan pengembalian inventaris dan pengalihan surel diperlakukan sebagai langkah terpisah pasca-pengajuan atau dilakukan bersamaan saat form pengajuan awal disubmit oleh karyawan.
- Apakah verifikasi pengembalian inventaris fisik memerlukan konfirmasi penerimaan oleh bagian logistik/inventaris di kemudian hari (belum dimodelkan di BPMN).
- Apakah perhitungan durasi cuti 5 hari atau lebih memperhitungkan hari libur/akhir pekan atau murni selisih kalender inklusif kedua ujung tanggal? UI saat ini menghitung murni kalender kedua ujung tanggal sesuai catatan BPMN.
- Apakah durasi cuti 5 hari memperhitungkan hari libur / hari kerja (working days) atau kalender murni? BPMN hanya menyebut 'dihitung dengan kedua ujung, sama seperti pengajuan', sehingga pengujian mengasumsikan perhitungan hari inklusif kalender murni.
- Apakah pengalihan surel (LV-028) harus diverifikasi bahwa email tujuan aktif atau memiliki role tertentu selain bukan pemohon sendiri? Saat ini validasi hanya memastikan karyawan target terdaftar dan bukan diri sendiri.
