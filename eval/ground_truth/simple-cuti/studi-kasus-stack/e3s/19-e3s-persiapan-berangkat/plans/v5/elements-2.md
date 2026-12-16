# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_preparation.up.sql

Buat migrasi skema tabel untuk persiapan pengalihan dan inventaris cuti panjang

Menambahkan kolom inventaris dan pengalihan surel pada tabel leave_requests untuk mendukung tugas LV-027 dan LV-028 jika cuti >= 5 hari. Kolom inventory_returned bertipe TEXT dengan batasan panjang maksimal 200 karakter, dan delegate_employee_id bertipe TEXT dengan referensi ke tabel employees. Ditambahkan juga CHECK constraint yang memastikan delegate_employee_id tidak sama dengan employee_id pemohon.

- Migrasi 000003_handover_preparation.up.sql berhasil dijalankan pada database PostgreSQL.
- Kolom inventory_returned menolak teks dengan panjang lebih dari 200 karakter.
- Kolom delegate_employee_id menolak nilai yang sama dengan employee_id pada baris yang sama.

```sql
ALTER TABLE leave_requests
    ADD COLUMN inventory_returned TEXT DEFAULT '' CHECK (char_length(inventory_returned) <= 200),
    ADD COLUMN delegate_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_delegate_not_requester CHECK (delegate_employee_id IS NULL OR delegate_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_handover_preparation.down.sql

Buat migrasi rollback untuk persiapan pengalihan dan inventaris

Menghapus kolom dan batasan yang ditambahkan pada migrasi 000003_handover_preparation.up.sql dari tabel leave_requests.

- Migrasi rollback 000003_handover_preparation.down.sql berhasil dijalankan dan mengembalikan struktur leave_requests ke kondisi migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_delegate_not_requester,
    DROP COLUMN IF EXISTS delegate_employee_id,
    DROP COLUMN IF EXISTS inventory_returned;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan pemindaian data leave_requests di PostgreSQL adapter

Perbarui konstanta selectRequest serta fungsi Create dan fungsi pemindaian baris di store.go untuk menyertakan inventory_returned dan delegate_employee_id saat menyimpan dan membaca entitas cuti.

- Fungsi Create menyimpan field inventory_returned dan delegate_employee_id.
- Kueri pembacaan mengembalikan inventory_returned dan delegate_employee_id yang sesuai tanpa error scan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.inventory_returned, COALESCE(r.delegate_employee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada INSERT di method Create:
// INSERT INTO leave_requests (..., inventory_returned, delegate_employee_id)
// VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''))
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas LeaveRequest dan validasi NewRequest untuk persiapan cuti

Tambahkan konstanta TraceReturnInventory = "LV-027" dan TraceDelegateEmail = "LV-028" serta error ErrPreparationRequired, ErrInventoryTooLong, dan ErrDelegateSelf. Tambahkan field InventoryReturned (string) dan DelegateEmployeeID (string) pada struct LeaveRequest. Perbarui NewRequest untuk menerima parameter inventoryReturned dan delegateEmployeeID. Tambahkan validasi: jika days >= 5 (GW-LV-BERANGKAT), minimal salah satu persiapan harus diisi (GW-LV-PERSIAPAN-SPLIT, jika keduanya kosong kembalikan ErrPreparationRequired). Validasi panjang inventoryReturned maksimal 200 karakter (LV-027, ErrInventoryTooLong). Validasi delegateEmployeeID jika diisi tidak boleh sama dengan employee.ID pemohon (LV-028, ErrDelegateSelf). Simpan nilai field tersebut ke struct LeaveRequest.

- Permintaan cuti < 5 hari dapat diajukan tanpa mengisi inventoryReturned atau delegateEmployeeID.
- Permintaan cuti >= 5 hari mengembalikan ErrPreparationRequired jika inventoryReturned dan delegateEmployeeID keduanya kosong.
- Pengisian inventoryReturned lebih dari 200 karakter menghasilkan ErrInventoryTooLong.
- Pengisian delegateEmployeeID yang sama dengan employee.ID pemohon menghasilkan ErrDelegateSelf.

```go
const (
	TraceReturnInventory = "LV-027"
	TraceDelegateEmail   = "LV-028"
)

var (
	ErrPreparationRequired = errors.New("preparation_required")
	ErrInventoryTooLong    = errors.New("inventory_too_long")
	ErrDelegateSelf        = errors.New("delegate_self")
)

// Pada struct LeaveRequest tambahkan:
// InventoryReturned  string
// DelegateEmployeeID string

func NewRequest(employee Employee, start, end time.Time, reason string, inventoryReturned, delegateEmployeeID string, now time.Time) (LeaveRequest, error) {
	// ... validasi dasar yang sudah ada (role, dates, days, reason) ...
	inventoryReturned = strings.TrimSpace(inventoryReturned)
	delegateEmployeeID = strings.TrimSpace(delegateEmployeeID)
	if days >= 5 {
		if inventoryReturned == "" && delegateEmployeeID == "" {
			return LeaveRequest{}, ErrPreparationRequired
		}
	}
	if len([]rune(inventoryReturned)) > 200 {
		return LeaveRequest{}, ErrInventoryTooLong
	}
	if delegateEmployeeID != "" && delegateEmployeeID == employee.ID {
		return LeaveRequest{}, ErrDelegateSelf
	}
	return LeaveRequest{
		EmployeeID:         employee.ID,
		EmployeeName:       employee.Name,
		StartDate:          start,
		EndDate:            end,
		Days:               days,
		Reason:             reason,
		InventoryReturned:  inventoryReturned,
		DelegateEmployeeID: delegateEmployeeID,
		Status:             StatusSubmitted,
		CreatedAt:          now,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasi Service.Submit untuk input persiapan

Perbarui struct SubmitInput agar mencakup field InventoryReturned string `json:"inventory_returned"` dan DelegateEmployeeID string `json:"delegate_employee_id"`. Pada method Submit, teruskan field tersebut ke pemanggilan domain.NewRequest.

- SubmitInput dapat menerima inventory_returned dan delegate_employee_id.
- Service.Submit memanggil domain.NewRequest dengan field inventoryReturned dan delegateEmployeeID.
- Error domain dari NewRequest dikembalikan secara langsung oleh Service.Submit.

```go
type SubmitInput struct {
	StartDate          string `json:"start_date"`
	EndDate            string `json:"end_date"`
	Reason             string `json:"reason"`
	InventoryReturned  string `json:"inventory_returned"`
	DelegateEmployeeID string `json:"delegate_employee_id"`
}

// Pada Submit(ctx context.Context, actorID string, in SubmitInput):
req, err := domain.NewRequest(actor, start, end, in.Reason, in.InventoryReturned, in.DelegateEmployeeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan error persiapan cuti ke HTTP problem response pada handler

Tambahkan penanganan error domain baru di fungsi fail() pada handler.go: ErrPreparationRequired dipetakan ke 422 Unprocessable Entity atau 400 Bad Request dengan kode "PREPARATION_REQUIRED", ErrInventoryTooLong dipetakan ke status 400 Bad Request dengan kode "INVENTORY_TOO_LONG", dan ErrDelegateSelf dipetakan ke 400 Bad Request dengan kode "DELEGATE_SELF".

- HTTP POST /api/v1/leave-requests dengan durasi >= 5 hari tanpa persiapan menghasilkan response HTTP 422 dengan kode error PREPARATION_REQUIRED.
- HTTP POST /api/v1/leave-requests dengan inventory_returned > 200 karakter menghasilkan response HTTP 400 dengan kode error INVENTORY_TOO_LONG.
- HTTP POST /api/v1/leave-requests dengan delegate_employee_id sama dengan ID aktor pemohon menghasilkan HTTP 400 dengan kode error DELEGATE_SELF.

```go
switch {
case errors.Is(err, domain.ErrPreparationRequired):
	respond(w, http.StatusUnprocessableEntity, problem{"PREPARATION_REQUIRED", "Cuti 5 hari atau lebih memerlukan persiapan (kembalikan barang inventaris atau alihkan surel)."})
case errors.Is(err, domain.ErrInventoryTooLong):
	respond(w, http.StatusBadRequest, problem{"INVENTORY_TOO_LONG", "Barang inventaris maksimal 200 karakter."})
case errors.Is(err, domain.ErrDelegateSelf):
	respond(w, http.StatusBadRequest, problem{"DELEGATE_SELF", "Surel tidak dapat dialihkan ke diri sendiri."})
// ... default error handling yang sudah ada
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui interface LeaveRequest dan LeaveRequestInput pada klien TypeScript

Tambahkan field opsional inventory_returned?: string dan delegate_employee_id?: string ke antarmuka LeaveRequestInput dan tipe LeaveRequest di frontend/lib/api.ts agar klien dapat mengirim dan membaca data persiapan cuti.

- LeaveRequestInput mencakup inventory_returned dan delegate_employee_id secara opsional.
- LeaveRequest mencakup field inventory_returned dan delegate_employee_id.
- Fungsi submitLeaveRequest dapat mengirimkan kedua field tersebut tanpa error kompilasi TypeScript.

```typescript
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  inventory_returned?: string;
  delegate_employee_id?: string;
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
  reviewer_id: string;
  review_note: string;
  created_at: string;
  decided_at?: string;
  inventory_returned: string;
  delegate_employee_id: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan persiapan cuti panjang

Perbarui komponen LeaveRequestForm agar menerima prop employees (daftar seluruh karyawan untuk pilihan delegasi). Hitung durasi hari secara inklusif (kedua ujung tanggal dihitung: Math.floor((endDate - startDate) / 86400000) + 1) berdasarkan startDate dan endDate yang dipilih. Jika durasi cuti >= 5 hari (GW-LV-BERANGKAT), tampilkan bagian persiapan cuti (GW-LV-PERSIAPAN-SPLIT) yang mencakup input inventaris yang dikembalikan (LV-027, maksimal 200 karakter) dan dropdown pengalihan surel (LV-028, pilihan karyawan selain actorId). Validasi pada sisi klien bahwa jika durasi cuti >= 5 hari, pemohon wajib mengisi salah satu atau kedua persiapan cuti sebelum mengirimkan form. Sertakan inventory_returned dan delegate_employee_id pada payload submitLeaveRequest.

- Bagian persiapan cuti hanya muncul jika selisih tanggal mulai dan selesai (inklusif) berjumlah 5 hari atau lebih.
- Input barang inventaris membatasi teks maksimal 200 karakter.
- Dropdown pengalihan surel mengecualikan pemohon cuti (actorId).
- Form menolak pengiriman jika durasi >= 5 hari dan kedua persiapan kosong.
- Nilai inventory_returned dan delegate_employee_id terkirim ke submitLeaveRequest.

```tsx
export function LeaveRequestForm({ actorId, employees, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [inventory, setInventory] = useState("");
  const [delegateId, setDelegateId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const diffDays = startDate && endDate && endDate >= startDate
    ? Math.floor((new Date(endDate).getTime() - new Date(startDate).getTime()) / (24 * 3600 * 1000)) + 1
    : 0;
  const isLongLeave = diffDays >= 5;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (isLongLeave && !inventory.trim() && !delegateId) {
      setError("Cuti 5 hari atau lebih wajib memilih minimal satu persiapan (inventaris atau alihkan surel).");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        start_date: startDate,
        end_date: endDate,
        reason,
        inventory_returned: isLongLeave ? inventory.trim() : undefined,
        delegate_employee_id: isLongLeave ? delegateId || undefined : undefined,
      });
      setStartDate("");
      setEndDate("");
      setReason("");
      setInventory("");
      setDelegateId("");
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm di LeaveWorkspace

Perbarui pemanggilan komponen LeaveRequestForm di dalam LeaveWorkspace agar meneruskan properti employees yang sudah dimuat melalui listEmployees().

- Komponen LeaveRequestForm menerima prop employees dari state employees di LeaveWorkspace tanpa error kompilasi TypeScript.

```tsx
<LeaveRequestForm
  actorId={actorId}
  employees={employees}
  onSubmitted={(req) => {
    setRequests((prev) => [req, ...prev]);
  }}
/>
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi persiapan cuti pada panel peninjauan cuti

Perbarui komponen ReviewItem untuk menampilkan informasi persiapan cuti jika permintaan memiliki data inventory_returned atau delegate_employee_id. Tampilkan daftar inventaris yang dikembalikan serta nama/ID karyawan yang didelegasikan bila cuti panjang (>= 5 hari).

- Detail inventaris dan/atau delegasi surel ditampilkan pada item ulasan jika data tersebut ada.
- Jika pemohon tidak menyertakan persiapan (cuti < 5 hari), bagian persiapan tidak dirender.

```tsx
<p className="leave-review__who">
  {request.employeeName} · {request.days} hari
</p>
<p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
<p>{request.reason}</p>
{(request.inventory_returned || request.delegate_employee_id) && (
  <div className="leave-preparation-details">
    {request.inventory_returned && (
      <p className="leave-muted">Inventaris: {request.inventory_returned}</p>
    )}
    {request.delegate_employee_id && (
      <p className="leave-muted">Delegasi surel: {request.delegate_employee_id}</p>
    )}
  </div>
)}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi persiapan cuti pada tabel riwayat cuti

Perbarui komponen LeaveList pada tabel permintaan cuti untuk menampilkan detail persiapan cuti (LV-027 dan LV-028) jika tersedia, misalnya di bawah catatan atau kolom status.

- Baris riwayat cuti menampilkan catatan persiapan inventaris/delegasi bila diisi pada pengajuan.

```tsx
<td className="leave-muted">
  {r.reviewNote || "—"}
  {(r.inventory_returned || r.delegate_employee_id) && (
    <div className="leave-prep-badge">
      {r.inventory_returned && <small>📦 {r.inventory_returned}</small>}
      {r.delegate_employee_id && <small>✉️ {r.delegate_employee_id}</small>}
    </div>
  )}
</td>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk field persiapan cuti dan badge persiapan

Tambahkan class CSS `.leave-preparation`, `.leave-preparation__hint`, `.leave-preparation-details`, dan `.leave-prep-badge` pada file leave.css untuk menata tampilan form persiapan cuti (LV-027 dan LV-028), peninjauan cuti, serta badge pada tabel riwayat.

- Bagian form persiapan cuti tampil rapi dengan border terputus (dashed) dan latar belakang kontras halus.
- Badge persiapan pada tabel riwayat dan panel peninjauan tampil selaras dengan font dan warna aplikasi.

```css
.leave-preparation {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-page);
}

.leave-preparation__hint {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin: 0;
}

.leave-preparation-details {
  margin-top: 8px;
  padding: 6px 10px;
  background: var(--color-page);
  border-radius: 4px;
  font-size: 0.875rem;
}

.leave-prep-badge {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 4px;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain LeaveRequest untuk validasi persiapan cuti panjang

Perbarui pemanggilan NewRequest pada pengujian yang ada dengan menyertakan argumen baru (inventoryReturned, delegateEmployeeID). Tambahkan kasus uji baru untuk memeriksa durasi cuti >= 5 hari: kegagalan jika persiapan kosong (ErrPreparationRequired), inventaris melebihi 200 karakter (ErrInventoryTooLong), delegasi ke diri sendiri (ErrDelegateSelf), serta keberhasilan jika minimal satu persiapan diisi.

- Semua panggilan NewRequest di domain/leave_request_test.go disesuaikan dengan parameter inventoryReturned dan delegateEmployeeID
- Pengujian memastikan cuti >= 5 hari tanpa persiapan menghasilkan ErrPreparationRequired
- Pengujian memastikan cuti >= 5 hari dengan inventory > 200 karakter menghasilkan ErrInventoryTooLong
- Pengujian memastikan delegasi surel ke ID pemohon sendiri menghasilkan ErrDelegateSelf
- Pengujian memastikan cuti >= 5 hari berhasil dibuat jika salah satu atau kedua persiapan diisi dengan benar

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", "", "", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusSubmitted || got.Reason != "Acara keluarga" || got.EmployeeID != rina.ID {
		t.Fatalf("unexpected request: %+v", got)
	}
}

func TestNewRequestPreparationRules(t *testing.T) {
	// Cuti >= 5 hari tanpa persiapan harus gagal ErrPreparationRequired
	_, err := NewRequest(rina, day(17), day(21), "Cuti panjang", "", "", now)
	if !errors.Is(err, ErrPreparationRequired) {
		t.Fatalf("want ErrPreparationRequired, got %v", err)
	}
	// Inventaris > 200 karakter harus gagal ErrInventoryTooLong
	_, err = NewRequest(rina, day(17), day(21), "Cuti panjang", strings.Repeat("a", 201), "", now)
	if !errors.Is(err, ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}
	// Delegasi ke diri sendiri harus gagal ErrDelegateSelf
	_, err = NewRequest(rina, day(17), day(21), "Cuti panjang", "", rina.ID, now)
	if !errors.Is(err, ErrDelegateSelf) {
		t.Fatalf("want ErrDelegateSelf, got %v", err)
	}
	// Valid jika minimal satu diisi
	got, err := NewRequest(rina, day(17), day(21), "Cuti panjang", "Laptop kantor", "", now)
	if err != nil || got.InventoryReturned != "Laptop kantor" {
		t.Fatalf("unexpected: %v, %+v", err, got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test application service untuk payload persiapan cuti

Perbarui pengujian Submit pada service_test.go untuk menguji pengiriman field InventoryReturned dan DelegateEmployeeID pada SubmitInput, serta memastikan field tersebut tersimpan pada hasil kembalian dan repositori.

- Pengujian SubmitInput dengan durasi 5 hari dan persiapan terisi sukses diproses oleh Service.Submit
- Data inventory_returned dan delegate_employee_id tersimpan pada struct LeaveRequest yang dikembalikan

```go
func TestSubmitStoresPreparationForLongLeave(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:          "2026-11-17",
		EndDate:            "2026-11-21", // 5 hari
		Reason:             "Cuti tahunan",
		InventoryReturned:  "Laptop & Access Card",
		DelegateEmployeeID: "e-dimas",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.InventoryReturned != "Laptop & Access Card" || got.DelegateEmployeeID != "e-dimas" {
		t.Fatalf("unexpected preparation saved: %+v", got)
	}
	if got.Days != 5 {
		t.Fatalf("want 5 days, got %d", got.Days)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitRejectsMissingPreparationForLongLeave

Tambahkan unit test HTTP handler untuk respon error validasi persiapan cuti

Tambahkan pengujian handler HTTP untuk skenario pengajuan cuti >= 5 hari: verifikasi bahwa ketika persiapan kosong respon HTTP mengembalikan status 422 dengan kode PREPARATION_REQUIRED, ketika inventaris melebihi 200 karakter mengembalikan 400 INVENTORY_TOO_LONG, dan ketika surel didelegasikan ke diri sendiri mengembalikan 400 DELEGATE_SELF.

- Panggilan POST /api/v1/leave-requests dengan durasi >= 5 hari tanpa persiapan menghasilkan 422 dan kode error PREPARATION_REQUIRED
- Panggilan POST dengan delegasi ke diri sendiri menghasilkan 400 dan kode error DELEGATE_SELF

```go
func TestSubmitRejectsMissingPreparationForLongLeave(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Cuti 5 hari tanpa inventaris atau delegasi
	longPayload := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Cuti panjang"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longPayload)
	if code != http.StatusUnprocessableEntity || body["code"] != "PREPARATION_REQUIRED" {
		t.Fatalf("want 422 PREPARATION_REQUIRED, got %d %v", code, body)
	}

	// Cuti 5 hari delegasi ke diri sendiri
	selfPayload := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Cuti panjang","delegate_employee_id":"e-rina"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", selfPayload)
	if code != http.StatusBadRequest || body["code"] != "DELEGATE_SELF" {
		t.Fatalf("want 400 DELEGATE_SELF, got %d %v", code, body)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integration test PostgreSQL store untuk persistensi kolom persiapan

Perbarui pemanggilan NewRequest di TestCreateDecideAndTrace untuk menyertakan argumen baru serta verifikasi bahwa kolom inventory_returned dan delegate_employee_id tersimpan dan terbaca kembali dari database PostgreSQL.

- Pengujian menyimpan entitas cuti dengan inventory_returned dan delegate_employee_id ke PostgreSQL
- Store.Request memuat kembali field inventory_returned dan delegate_employee_id dengan nilai yang sesuai dari database

```go
func TestCreateDecideAndTrace(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 21, 0, 0, 0, 0, time.UTC), "Cuti panjang", "Laptop", "e-dimas", now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil || created.ID == "" {
		t.Fatalf("create: %v %+v", err, created)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.InventoryReturned != "Laptop" || loaded.DelegateEmployeeID != "e-dimas" {
		t.Fatalf("load preparation: %v %+v", err, loaded)
	}
    // ... sisa pengujian berlanjut
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe("LeaveRequestForm")

Perbarui unit test LeaveRequestForm untuk perilaku persiapan cuti panjang

Perbarui unit test LeaveRequestForm agar menyediakan prop employees. Tambahkan test case ketika durasi cuti >= 5 hari: input persiapan inventaris dan pilihan delegasi surel muncul, submit ditolak oleh validasi form jika tidak ada satu pun persiapan yang diisi, dan submit berhasil memanggil submitLeaveRequest dengan inventory_returned atau delegate_employee_id jika diisi.

- LeaveRequestForm menerima prop employees tanpa kesalahan tipe
- Form menampilkan pesan validasi peringatan jika durasi >= 5 hari dan kedua input persiapan kosong
- Form memanggil submitLeaveRequest dengan payload inventory_returned dan/atau delegate_employee_id ketika durasi >= 5 hari dan persiapan diisi

```tsx
const sampleEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

it("requires preparation when leave is 5 days or more", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={sampleEmployees} onSubmitted={vi.fn()} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-21"); // 5 hari
  await user.type(screen.getByLabelText("Alasan"), "Liburan panjang");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent(
    "Cuti 5 hari atau lebih wajib memilih minimal satu persiapan (inventaris atau alihkan surel)."
  );
  expect(submit).not.toHaveBeenCalled();

  // Isi inventaris
  await user.type(screen.getByLabelText(/inventaris/i), "Laptop kantor");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    inventory_returned: "Laptop kantor",
  }));
});
```

## Risiko

- Apakah persiapan pengalihan surel (LV-028) dan pengembalian barang (LV-027) wajib diisi saat pengajuan awal (Create) ketika cuti >= 5 hari atau diserahkan sebagai tugas terpisah/status tersendiri setelah pengajuan dibuat?
- Apakah ada validasi tambahan di database untuk memastikan jika cuti >= 5 hari, salah satu dari inventaris atau pengalihan surel wajib terisi (inclusive gateway split)?
- Apakah delegate_employee_id harus diverifikasi keberadaannya sebagai karyawan aktif di layer domain/application sebelum penyimpanan, atau cukup mengandalkan foreign key constraint di basis data?
- Apakah nama karyawan delegasi perlu ditampilkan secara lengkap (resolusi ID ke nama) pada daftar riwayat cuti atau cukup ID karyawan jika daftar employees tidak dipass ke LeaveList?
- Apakah pengalihan surel (LV-028) memerlukan integrasi sistem surel otomatis atau persetujuan terpisah dari karyawan yang dipilih sebagai delegasi? (Saat ini hanya disimpan sebagai data pengajuan cuti).
