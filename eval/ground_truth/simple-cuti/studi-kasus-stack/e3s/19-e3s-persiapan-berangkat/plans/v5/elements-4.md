# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_leave_preparation.up.sql

Tambah kolom persiapan cuti pada tabel leave_requests

Buat migrasi SQL up baru untuk menambahkan kolom returned_inventory (teks paling banyak 200 karakter, nullable) dan email_delegate_id (referensi ke tabel employees, nullable) pada tabel leave_requests. Berikan constraint CHECK bahwa email_delegate_id tidak boleh sama dengan employee_id jika diisi, dan constraint panjang returned_inventory maksimal 200 karakter.

- Kolom returned_inventory dan email_delegate_id berhasil ditambahkan ke tabel leave_requests saat migrasi dijalankan.
- Percobaan memasukkan returned_inventory lebih dari 200 karakter ditolak oleh CHECK constraint.
- Percobaan memasukkan email_delegate_id yang sama dengan employee_id ditolak oleh CHECK constraint.

```sql
ALTER TABLE leave_requests
    ADD COLUMN returned_inventory TEXT CHECK (returned_inventory IS NULL OR char_length(returned_inventory) <= 200),
    ADD COLUMN email_delegate_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_email_delegate_diff CHECK (email_delegate_id IS NULL OR email_delegate_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_leave_preparation.down.sql

Rollback kolom persiapan cuti dari tabel leave_requests

Buat migrasi SQL down baru untuk menghapus kolom returned_inventory dan email_delegate_id dari tabel leave_requests.

- Migrasi rollback berhasil mengeksekusi DROP CONSTRAINT dan DROP COLUMN tanpa error.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_email_delegate_diff,
    DROP COLUMN IF EXISTS email_delegate_id,
    DROP COLUMN IF EXISTS returned_inventory;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest dan metode scan/penyimpanan di Store Postgres

Perbarui query konstan selectRequest untuk membaca kolom COALESCE(r.returned_inventory, '') dan COALESCE(r.email_delegate_id, ''). Perbarui fungsi scan pembacaan domain.LeaveRequest agar memetakan kedua kolom baru tersebut. Pada fungsi Create, sertakan kolom returned_inventory dan email_delegate_id ke dalam INSERT INTO leave_requests.

- Query selectRequest berhasil membaca returned_inventory dan email_delegate_id tanpa error.
- Store.Create menyimpan nilai returned_inventory dan email_delegate_id ke database dan mencatat event terkait.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.returned_inventory, ''), COALESCE(r.email_delegate_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Create: sertakan r.ReturnedInventory dan r.EmailDelegateID
`INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, returned_inventory, email_delegate_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, NULLIF($8, ''), NULLIF($9, ''))
RETURNING id::text`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest dan validasi NewRequest untuk persiapan cuti

Tambahkan field ReturnedInventory string dan EmailDelegateID string pada struct LeaveRequest. Tambahkan konstanta TraceReturnInventory = "LV-027" dan TraceDelegateEmail = "LV-028". Definisikan error domain baru: ErrPreparationRequired (jika cuti >= 5 hari tapi tidak ada persiapan yang dipilih), ErrInventoryTooLong (jika inventaris > 200 karakter), dan ErrDelegateSelf (jika email_delegate_id sama dengan ID pemohon). Perbarui NewRequest untuk menerima parameter returnedInventory dan emailDelegateID. Jika durasi cuti (days) >= 5, pastikan salah satu atau kedua persiapan diisi (paling sedikit satu). Validasi returnedInventory maksimal 200 karakter jika diisi. Validasi emailDelegateID tidak boleh sama dengan employee.ID jika diisi.

- NewRequest menghasilkan ErrPreparationRequired jika days >= 5 dan kedua returnedInventory serta emailDelegateID kosong
- NewRequest berhasil dibuat jika days >= 5 dan salah satu atau keduanya diisi dengan valid
- NewRequest menghasilkan ErrInventoryTooLong jika returnedInventory melebihi 200 karakter
- NewRequest menghasilkan ErrDelegateSelf jika emailDelegateID sama dengan ID pemohon cuti
- NewRequest untuk days < 5 dapat diajukan tanpa mengisi persiapan

```go
var (
	ErrPreparationRequired = errors.New("preparation_required")
	ErrInventoryTooLong    = errors.New("inventory_too_long")
	ErrDelegateSelf        = errors.New("delegate_self")
)

const MaxInventoryLength = 200

type LeaveRequest struct {
	// existing fields...
	ReturnedInventory string    `json:"returned_inventory,omitempty"`
	EmailDelegateID   string    `json:"email_delegate_id,omitempty"`
}

func NewRequest(employee Employee, start, end time.Time, reason string, returnedInventory, emailDelegateID string, now time.Time) (LeaveRequest, error) {
	// ... existing role, date, reason validation ...
	returnedInventory = strings.TrimSpace(returnedInventory)
	emailDelegateID = strings.TrimSpace(emailDelegateID)
	if len([]rune(returnedInventory)) > MaxInventoryLength {
		return LeaveRequest{}, ErrInventoryTooLong
	}
	if emailDelegateID != "" && emailDelegateID == employee.ID {
		return LeaveRequest{}, ErrDelegateSelf
	}
	if days >= 5 && returnedInventory == "" && emailDelegateID == "" {
		return LeaveRequest{}, ErrPreparationRequired
	}
	return LeaveRequest{
		// ...
		ReturnedInventory: returnedInventory,
		EmailDelegateID:   emailDelegateID,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitInput

Perbarui SubmitInput dan implementasi Service.Submit untuk input persiapan cuti

Tambahkan field ReturnedInventory string dan EmailDelegateID string ke dalam struct SubmitInput. Pada method Submit, operkan in.ReturnedInventory dan in.EmailDelegateID ke fungsi domain.NewRequest. Jika emailDelegateID diisi, validasi keberadaan karyawan tersebut melalui s.Store (atau s.actor) guna memastikan delegasi valid sebelum NewRequest/Create disimpan.

- Service.Submit memproses returned_inventory dan email_delegate_id dari SubmitInput
- Service.Submit memvalidasi keberadaan delegate jika email_delegate_id disediakan
- LeaveRequest yang tersimpan mencakup returned_inventory dan email_delegate_id

```go
type SubmitInput struct {
	StartDate         string `json:"start_date"`
	EndDate           string `json:"end_date"`
	Reason            string `json:"reason"`
	ReturnedInventory string `json:"returned_inventory"`
	EmailDelegateID   string `json:"email_delegate_id"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.EmailDelegateID != "" {
		if _, err := s.actor(ctx, in.EmailDelegateID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.ReturnedInventory, in.EmailDelegateID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Perbarui penanganan error pada HTTP handler untuk kesalahan persiapan cuti

Perbarui pemetaan error pada fungsi fail(w, r, err) di package http agar memetakan error domain ErrPreparationRequired, ErrInventoryTooLong, dan ErrDelegateSelf ke HTTP status 400 Bad Request dengan kode dan pesan kesalahan yang sesuai dalam bahasa Indonesia.

- Request dengan ErrPreparationRequired mengembalikan response 400 Bad Request dengan code PREPARATION_REQUIRED
- Request dengan ErrInventoryTooLong mengembalikan response 400 Bad Request dengan code INVENTORY_TOO_LONG
- Request dengan ErrDelegateSelf mengembalikan response 400 Bad Request dengan code DELEGATE_SELF

```go
switch {
case errors.Is(err, domain.ErrPreparationRequired):
	respond(w, http.StatusBadRequest, problem{"PREPARATION_REQUIRED", "Cuti 5 hari atau lebih memerlukan persiapan (inventaris atau delegasi surel)."})
case errors.Is(err, domain.ErrInventoryTooLong):
	respond(w, http.StatusBadRequest, problem{"INVENTORY_TOO_LONG", "Daftar barang inventaris maksimal 200 karakter."})
case errors.Is(err, domain.ErrDelegateSelf):
	respond(w, http.StatusBadRequest, problem{"DELEGATE_SELF", "Surel tidak dapat dialihkan ke diri sendiri."})
// existing cases...
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequestInput dan LeaveRequest pada client API frontend

Tambahkan field opsional returned_inventory?: string dan email_delegate_id?: string ke antarmuka LeaveRequestInput dan tipe LeaveRequest pada frontend/lib/api.ts.

- LeaveRequestInput menerima field returned_inventory dan email_delegate_id
- LeaveRequest menyertakan field returned_inventory dan email_delegate_id
- Fungsi submitLeaveRequest dapat mengirimkan kedua field tersebut tanpa error kompilasi TypeScript

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  returned_inventory?: string;
  email_delegate_id?: string;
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
  returned_inventory?: string;
  email_delegate_id?: string;
  // ...
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambah input persiapan cuti untuk durasi cuti 5 hari atau lebih

Perbarui komponen LeaveRequestForm agar menerima prop daftar karyawan (employees: Employee[]) dan menghitung jumlah hari pengajuan cuti secara inklusif (kedua ujung tanggal dihitung: (end - start) / 86400000 + 1). Jika durasi cuti >= 5 hari (GW-LV-BERANGKAT), tampilkan bagian persiapan cuti (GW-LV-PERSIAPAN-SPLIT) dengan dua opsi: pengembalian barang inventaris (LV-027, input teks maksimal 200 karakter) dan pengalihan surel kantor (LV-028, dropdown pilihan karyawan lain selain pemohon). Validasi pada sisi klien sebelum pengiriman: jika durasi >= 5 hari, pemohon wajib mengisi minimal salah satu dari kedua persiapan tersebut. Sertakan field returned_inventory dan email_delegate_id saat memanggil submitLeaveRequest.

- Ketika rentang tanggal pengajuan cuti berdurasi < 5 hari, bagian input persiapan cuti tidak muncul atau bersifat opsional.
- Ketika rentang tanggal cuti berdurasi >= 5 hari, formulir menampilkan opsi pengembalian barang inventaris dan pengalihan surel.
- Jika durasi cuti >= 5 hari dan tidak ada satupun persiapan yang diisi, pengiriman ditolak dengan pesan peringatan persiapan cuti.
- Karyawan pemohon tidak dapat memilih dirinya sendiri pada dropdown pilihan pengalihan surel.
- Input teks inventaris dibatasi maksimal 200 karakter.

```tsx
interface Props { actorId: string; employees: Employee[]; onSubmitted: (req: LeaveRequest) => void; }
// ...
const days = startDate && endDate && endDate >= startDate
  ? Math.floor((new Date(endDate).getTime() - new Date(startDate).getTime()) / 86400000) + 1 : 0;
const [returnedInventory, setReturnedInventory] = useState("");
const [emailDelegateId, setEmailDelegateId] = useState("");
// pada submit:
if (days >= 5 && !returnedInventory.trim() && !emailDelegateId) {
  setError("Cuti 5 hari atau lebih memerlukan persiapan (inventaris atau delegasi surel).");
  return;
}
const created = await submitLeaveRequest(actorId, {
  start_date: startDate, end_date: endDate, reason,
  returned_inventory: returnedInventory.trim() || undefined,
  email_delegate_id: emailDelegateId || undefined,
});
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm

Perbarui pemanggilan komponen LeaveRequestForm di dalam LeaveWorkspace dengan meneruskan daftar employees yang sudah dimuat melalui state lokal, sehingga LeaveRequestForm dapat menampilkan daftar calon delegasi surel (bukan pemohon).

- Komponen LeaveRequestForm menerima prop employees dari LeaveWorkspace tanpa error TypeScript.
- Data karyawan yang dimuat dari backend tersedia untuk pilihan pengalihan surel di formulir.

```tsx
<LeaveRequestForm
  actorId={actorId}
  employees={employees}
  onSubmitted={(req) => {
    setRequests((prev) => [req, ...prev]);
  }}
/>
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan rincian persiapan cuti pada tabel riwayat permohonan cuti

Perbarui LeaveList untuk menampilkan kolom atau rincian baru terkait persiapan cuti (inventaris yang dikembalikan dan/atau delegasi surel kantor) jika data tersebut tersedia pada objek LeaveRequest.

- Tabel daftar cuti menampilkan informasi inventaris dan/atau email delegasi bila terisi.
- Jika tidak ada data persiapan cuti, kolom persiapan menampilkan tanda hubung (—).

```tsx
<th scope="col">Persiapan</th>
// ... di dalam tbody map:
<td className="leave-muted">
  {r.returned_inventory && <div>Inventaris: {r.returned_inventory}</div>}
  {r.email_delegate_id && <div>Delegasi: {r.email_delegate_id}</div>}
  {!r.returned_inventory && !r.email_delegate_id && "—"}
</td>
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi persiapan cuti pada panel peninjauan permohonan

Perbarui komponen ReviewItem pada LeaveReviewPanel agar menampilkan informasi persiapan cuti (barang inventaris yang dikembalikan dan/atau pegawai penerima alihan surel) jika permintaan cuti memiliki data persiapan.

- Panel review manajer memunculkan detail barang inventaris dan delegasi surel jika pemohon mengisinya.
- Permohonan cuti tanpa persiapan tidak menampilkan blok persiapan.

```tsx
<p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
<p>{request.reason}</p>
{(request.returned_inventory || request.email_delegate_id) && (
  <div className="leave-preparation-info">
    {request.returned_inventory && <p><strong>Inventaris:</strong> {request.returned_inventory}</p>}
    {request.email_delegate_id && <p><strong>Alihkan surel ke:</strong> {request.email_delegate_id}</p>}
  </div>
)}
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambah tata letak dan gaya untuk form persiapan cuti dan badge/info persiapan

Tambahkan aturan CSS untuk kelas .leave-form__preparation, .leave-form__field, dan .leave-preparation-info untuk memberi styling pada bagian pemilihan persiapan cuti di formulir dan tampilan informasi persiapan pada kartu peninjauan.

- Blok .leave-form__preparation tersaji dengan margin, border, dan padding yang selaras dengan tema UI.
- Tampilan .leave-preparation-info pada kartu peninjauan terlihat jelas dan proporsional.

```css
.leave-form__preparation {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px dashed var(--color-line);
}

.leave-form__preparation-title {
  font-size: 0.875rem;
  font-weight: 600;
  margin: 0;
  color: var(--color-ink);
}

.leave-preparation-info {
  margin-top: 8px;
  padding: 8px 10px;
  background: var(--color-page);
  border-radius: 6px;
  font-size: 0.875rem;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test NewRequest untuk validasi persiapan cuti

Sesuaikan pemanggilan NewRequest pada unit test domain yang sudah ada dengan menambahkan argumen returnedInventory dan emailDelegateID. Tambahkan subtest untuk memvalidasi: (1) cuti 5 hari atau lebih tanpa persiapan mengembalikan ErrPreparationRequired, (2) barang inventaris melebihi 200 karakter mengembalikan ErrInventoryTooLong, (3) delegasi surel ke ID sendiri mengembalikan ErrDelegateSelf, dan (4) cuti 5 hari atau lebih berhasil dibuat jika menyertakan salah satu atau kedua persiapan cuti.

- Pengujian domain NewRequest berhasil menguji penolakan ErrPreparationRequired ketika days >= 5 tanpa inventaris dan tanpa email delegasi.
- Pengujian memastikan penolakan ErrInventoryTooLong saat teks inventaris melebihi 200 karakter.
- Pengujian memastikan penolakan ErrDelegateSelf saat emailDelegateID sama dengan employee.ID.
- Pengujian sukses saat cuti < 5 hari tanpa persiapan, serta saat cuti >= 5 hari dengan inventaris atau delegasi surel yang valid.
- Seluruh pengujian domain di leave_request_test.go lulus (pass).

```go
func TestNewRequestPreparationRules(t *testing.T) {
	// Cuti >= 5 hari tanpa persiapan harus gagal
	_, err := NewRequest(rina, day(1), day(5), "Libur", "", "", now)
	if !errors.Is(err, ErrPreparationRequired) {
		t.Fatalf("want ErrPreparationRequired, got %v", err)
	}
	// Inventaris > 200 karakter harus gagal
	longInv := strings.Repeat("a", MaxInventoryLength+1)
	_, err = NewRequest(rina, day(1), day(5), "Libur", longInv, "", now)
	if !errors.Is(err, ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}
	// Delegasi surel ke diri sendiri harus gagal
	_, err = NewRequest(rina, day(1), day(5), "Libur", "", rina.ID, now)
	if !errors.Is(err, ErrDelegateSelf) {
		t.Fatalf("want ErrDelegateSelf, got %v", err)
	}
	// Cuti >= 5 hari dengan salah satu atau kedua persiapan harus berhasil
	req, err := NewRequest(rina, day(1), day(5), "Libur", "Laptop", "e-dimas", now)
	if err != nil || req.ReturnedInventory != "Laptop" || req.EmailDelegateID != "e-dimas" {
		t.Fatalf("unexpected request: %v %+v", err, req)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test Service.Submit untuk input persiapan cuti dan validasi delegasi

Perbarui test suite Service.Submit agar menyertakan uji alur pengajuan cuti dengan persiapan (returned_inventory dan email_delegate_id). Tambahkan pengujian bahwa Submit memvalidasi eksistensi email_delegate_id melalui store/actor (mengembalikan domain.ErrNotFound jika pegawai delegasi tidak terdaftar) dan menyimpan nilai persiapan cuti ke dalam store.

- Pengujian memastikan Submit berhasil memproses cuti 5 hari dengan returned_inventory dan email_delegate_id yang valid.
- Pengujian memastikan Submit menolak pengajuan dengan email_delegate_id karyawan yang tidak ditemukan dengan domain.ErrNotFound.
- Pengujian memastikan error persiapan domain (seperti ErrPreparationRequired) diteruskan oleh service ke pemanggil.
- Seluruh pengujian pada service_test.go lulus (pass).

```go
func TestSubmitWithPreparation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	in := SubmitInput{
		StartDate:         "2026-11-16",
		EndDate:           "2026-11-20", // 5 hari
		Reason:            "Libur panjang",
		ReturnedInventory: "Laptop Dell",
		EmailDelegateID:   "e-dimas",
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 5 || got.ReturnedInventory != "Laptop Dell" || got.EmailDelegateID != "e-dimas" {
		t.Fatalf("unexpected request: %+v", got)
	}
	// Cek delegasi ke pegawai yang tidak ada
	in.EmailDelegateID = "e-tidak-ada"
	_, err = svc.Submit(context.Background(), "e-rina", in)
	if !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambah HTTP test untuk pengajuan cuti dengan persiapan dan error mapping

Perbarui handler_test.go untuk menguji endpoint POST /api/v1/leave-requests dengan data persiapan cuti (durasi 5 hari atau lebih). Tambahkan kasus uji HTTP untuk memverifikasi bahwa kegagalan validasi persiapan cuti (PREPARATION_REQUIRED, INVENTORY_TOO_LONG, DELEGATE_SELF) mengembalikan status 400 Bad Request dengan payload JSON problem yang sesuai.

- Pengujian HTTP memastikan respons 400 Bad Request dengan code 'PREPARATION_REQUIRED' ketika cuti >= 5 hari diajukan tanpa persiapan.
- Pengujian HTTP memastikan respons 400 Bad Request dengan code 'DELEGATE_SELF' ketika delegasi diisi ID pemohon.
- Pengujian HTTP memastikan pengajuan cuti >= 5 hari dengan persiapan valid mengembalikan 201 Created dan data persiapan tersimpan.
- Seluruh handler_test.go lulus (pass).

```go
func TestSubmitPreparationValidationErrors(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Cuti 5 hari tanpa persiapan
	noPrep := `{"startDate":"2026-11-16","endDate":"2026-11-20","reason":"Cuti 5 hari"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", noPrep)
	if code != http.StatusBadRequest || body["code"] != "PREPARATION_REQUIRED" {
		t.Fatalf("want PREPARATION_REQUIRED 400, got %d %v", code, body)
	}
	// Delegasi surel ke diri sendiri
	selfDel := `{"startDate":"2026-11-16","endDate":"2026-11-20","reason":"Cuti","email_delegate_id":"e-rina"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", selfDel)
	if code != http.StatusBadRequest || body["code"] != "DELEGATE_SELF" {
		t.Fatalf("want DELEGATE_SELF 400, got %d %v", code, body)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integration test Store Postgres untuk persistensi kolom persiapan cuti

Perbarui pemanggilan domain.NewRequest pada TestCreateDecideAndTrace untuk menyertakan argumen returnedInventory dan emailDelegateID. Tambahkan pengujian integrasi bahwa Store Postgres dapat menyimpan (INSERT) dan membaca kembali (SELECT) nilai returned_inventory dan email_delegate_id.

- Store.Create berhasil menyimpan record dengan returned_inventory dan email_delegate_id.
- Store.Request berhasil memuat data returned_inventory dan email_delegate_id secara akurat dari database.
- Constraint database check_email_delegate_diff dan batas panjang inventaris diverifikasi bekerja di Postgres.
- Pengujian store_test.go lulus tanpa error.

```go
func TestStorePersistsPreparation(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	dimas, _ := store.Employee(ctx, "e-dimas")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 16, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC), "Libur", "Laptop ThinkPad", dimas.ID, now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("create: %v", err)
	}
	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.ReturnedInventory != "Laptop ThinkPad" || loaded.EmailDelegateID != dimas.ID {
		t.Fatalf("unexpected loaded: %v %+v", err, loaded)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe("LeaveRequestForm")

Perbarui test formulir permohonan cuti untuk logika persiapan cuti >= 5 hari

Perbarui LeaveRequestForm test agar menyediakan prop `employees` contoh. Tambahkan pengujian bahwa: (1) pada cuti < 5 hari, bagian persiapan cuti tidak muncul atau tidak wajib, (2) pada pemilihan tanggal dengan durasi >= 5 hari, bagian persiapan muncul, (3) jika durasi >= 5 hari disubmit tanpa mengisi inventaris atau memilih delegasi surel, submit dibatalkan dan alert kesalahan persiapan ditampilkan, dan (4) jika salah satu atau kedua persiapan diisi, submitLeaveRequest dipanggil dengan payload returned_inventory dan/atau email_delegate_id.

- Pengujian memverifikasi bagian persiapan cuti ditampilkan dan diwajibkan (minimal satu opsi) saat durasi tanggal pengajuan >= 5 hari.
- Pengujian memverifikasi bahwa pengajuan cuti < 5 hari tetap dapat diserahkan tanpa persiapan.
- Pengujian memverifikasi bahwa submitLeaveRequest menerima returned_inventory dan email_delegate_id saat form disubmit.
- Seluruh test pada leave-request-form.test.tsx lulus (pass).

```tsx
const sampleEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

it("requires preparation when leave is 5 days or more", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={sampleEmployees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  // 16 s/d 20 Nov = 5 hari
  await user.type(screen.getByLabelText("Mulai"), "2026-11-16");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-20");
  await user.type(screen.getByLabelText("Alasan"), "Libur");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent(
    "Cuti 5 hari atau lebih memerlukan persiapan (inventaris atau delegasi surel)."
  );
  expect(submit).not.toHaveBeenCalled();

  await user.type(screen.getByLabelText(/inventaris/i), "Kunci kantor");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    returned_inventory: "Kunci kantor",
  }));
});
```

## Risiko

- Apakah persiapan cuti (pengembalian inventaris / pengalihan surel) harus diisi saat pembuatan permohonan awal cuti atau melalui pembaruan parsial setelah permohonan dibuat?
- Apakah karyawan dapat mengubah delegasi surel atau daftar inventaris setelah permohonan diajukan tetapi sebelum disetujui?
- BPMN tidak menjelaskan apakah tugas persiapan cuti (LV-027 dan LV-028) harus dibuat sebagai entitas tugas tersendiri dengan siklus penyelesaian terpisah atau langsung dipenuhi sekaligus pada form pengajuan (LV-001). Rencana ini mengimplementasikannya sebagai bagian dari pengajuan saat cuti >= 5 hari.
- Apakah nama karyawan penerima delegasi surel perlu ditampilkan menggantikan ID karyawan di UI jika backend hanya mengembalikan email_delegate_id?
- Apakah durasi cuti 5 hari atau lebih menghitung hari libur/akhir pekan secara khusus atau murni selisih kalender inklusif sesuai ketentuan BPMN 'Lama cuti dihitung dengan kedua ujung'?
- Apakah durasi cuti 5 hari dihitung hanya pada hari kerja kantor (working days) atau hari kalender biasa? Implementasi saat ini mengacu pada kedua ujung tanggal kalender inklusif sesuai catatan BPMN.
