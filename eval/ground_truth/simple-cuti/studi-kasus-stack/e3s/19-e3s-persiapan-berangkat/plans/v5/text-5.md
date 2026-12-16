# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_preparation.up.sql

Buat migrasi skema untuk persiapan keberangkatan cuti panjang

Menambahkan kolom inventaris dan pengalihan surel pada tabel leave_requests untuk mendukung user task LV-027 ('Kembalikan barang inventaris') dan LV-028 ('Alihkan surel kantor'). Menambahkan batasan CHECK panjang returned_inventory maksimal 200 karakter, foreign key delegate_email_to ke tabel employees, serta memastikan karyawan tidak mengalihkan surel ke diri sendiri jika diisi.

- Kolom returned_inventory dan delegate_id berhasil ditambahkan ke tabel leave_requests.
- Kolom returned_inventory menolak string dengan panjang lebih dari 200 karakter.
- Kolom delegate_id menolak nilai yang sama dengan employee_id pemohon.

```sql
ALTER TABLE leave_requests
    ADD COLUMN returned_inventory TEXT NOT NULL DEFAULT '',
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_returned_inventory_len CHECK (char_length(returned_inventory) <= 200),
    ADD CONSTRAINT check_delegate_not_self CHECK (delegate_id IS NULL OR delegate_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_handover_preparation.down.sql

Buat migrasi rollback skema persiapan cuti

Menghapus kolom returned_inventory dan delegate_id dari tabel leave_requests saat migrasi di-rollback.

- Rollback migrasi 000003 berhasil menghapus constraint dan kolom yang telah ditambahkan tanpa error.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_delegate_not_self,
    DROP CONSTRAINT IF EXISTS check_returned_inventory_len,
    DROP COLUMN IF EXISTS delegate_id,
    DROP COLUMN IF EXISTS returned_inventory;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan pemindaian data leave_requests di PostgreSQL store

Perbarui konstanta selectRequest dan fungsi Create/Scan pada store.go untuk membaca dan menyimpan kolom returned_inventory dan delegate_id (menggunakan COALESCE untuk delegate_id jika null).

- selectRequest mengembalikan field returned_inventory dan delegate_id.
- Method Create menyimpan returned_inventory dan delegate_id dengan benar ke basis data.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.returned_inventory, COALESCE(r.delegate_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada store.Create update INSERT query:
// INSERT INTO leave_requests (..., returned_inventory, delegate_id)
// VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''))
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas LeaveRequest dan aturan validasi persiapan cuti

Tambahkan field ReturnedInventory dan DelegateID ke struct LeaveRequest. Buat konstanta MaxInventoryLength = 200, TraceReturnInventory = "LV-027", TraceDelegateEmail = "LV-028", serta sentinel errors: ErrPreparationRequired, ErrInventoryTooLong, dan ErrDelegateSelf. Perbarui NewRequest untuk menerima parameter persiapan cuti (returnedInventory dan delegateID). Jika cuti >= 5 hari, validasi bahwa minimal salah satu persiapan diisi (paling sedikit satu: ada_inventaris atau perlu_alih_surel). Jika inventaris diisi, panjang karakter maksimal 200. Jika pengalihan surel diisi, delegateID tidak boleh sama dengan employeeID.

- Pengajuan cuti < 5 hari tanpa returnedInventory dan delegateID tetap berhasil
- Pengajuan cuti >= 5 hari tanpa returnedInventory dan delegateID mengembalikan ErrPreparationRequired
- Pengajuan cuti dengan returnedInventory lebih dari 200 karakter mengembalikan ErrInventoryTooLong
- Pengajuan cuti dengan delegateID sama dengan ID pemohon mengembalikan ErrDelegateSelf

```go
const (
	MaxInventoryLength = 200
	TraceReturnInventory = "LV-027"
	TraceDelegateEmail   = "LV-028"
)

var (
	ErrPreparationRequired = errors.New("cuti 5 hari atau lebih memerlukan persiapan minimal satu")
	ErrInventoryTooLong    = errors.New("keterangan inventaris maksimal 200 karakter")
	ErrDelegateSelf        = errors.New("pengalihan surel tidak boleh ke diri sendiri")
)

type LeaveRequest struct {
	// ... existing fields ...
	ReturnedInventory string    `json:"returnedInventory,omitempty"`
	DelegateID        string    `json:"delegateId,omitempty"`
}

// Pada NewRequest(employee Employee, start, end time.Time, reason, returnedInventory, delegateID string, now time.Time):
// days := int(end.Sub(start).Hours()/24) + 1
// if days >= 5 {
//     if strings.TrimSpace(returnedInventory) == "" && strings.TrimSpace(delegateID) == "" {
//         return LeaveRequest{}, ErrPreparationRequired
//     }
// }
// if len([]rune(returnedInventory)) > MaxInventoryLength { return LeaveRequest{}, ErrInventoryTooLong }
// if delegateID != "" && delegateID == employee.ID { return LeaveRequest{}, ErrDelegateSelf }
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan metode Submit untuk memproses persiapan cuti

Tambahkan field ReturnedInventory string dan DelegateID string pada struct SubmitInput. Jika DelegateID diisi, validasi bahwa delegateID terdaftar di sistem melalui s.actor(ctx, in.DelegateID). Lewatkan returnedInventory dan delegateID ke domain.NewRequest saat membuat pengajuan.

- SubmitInput menerima field returnedInventory dan delegateId
- Jika delegateId diisi tetapi karyawan pengganti tidak ditemukan di database, Submit mengembalikan error
- Domain NewRequest dipanggil dengan nilai returnedInventory dan delegateId yang benar

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	ReturnedInventory string `json:"returnedInventory"`
	DelegateID        string `json:"delegateId"`
}

// Pada Service.Submit:
// if in.DelegateID != "" {
//     if _, err := s.actor(ctx, in.DelegateID); err != nil {
//         return domain.LeaveRequest{}, err
//     }
// }
// req, err := domain.NewRequest(actor, start, end, in.Reason, in.ReturnedInventory, in.DelegateID, s.Now())
// if err != nil { return domain.LeaveRequest{}, err }
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan domain error persiapan cuti ke HTTP status dan problem response

Perbarui fungsi pemetaan error fail pada HTTP handler agar menangani domain.ErrPreparationRequired, domain.ErrInventoryTooLong, dan domain.ErrDelegateSelf menjadi respons HTTP 400 Bad Request dengan kode error yang jelas ("PREPARATION_REQUIRED", "INVENTORY_TOO_LONG", "DELEGATE_SELF").

- Request dengan ErrPreparationRequired merespons status 400 dan kode PREPARATION_REQUIRED
- Request dengan ErrInventoryTooLong merespons status 400 dan kode INVENTORY_TOO_LONG
- Request dengan ErrDelegateSelf merespons status 400 dan kode DELEGATE_SELF

```go
switch {
case errors.Is(err, domain.ErrPreparationRequired):
	respond(w, http.StatusBadRequest, problem{"PREPARATION_REQUIRED", "Cuti 5 hari atau lebih memerlukan persiapan minimal satu."})
case errors.Is(err, domain.ErrInventoryTooLong):
	respond(w, http.StatusBadRequest, problem{"INVENTORY_TOO_LONG", "Keterangan inventaris maksimal 200 karakter."})
case errors.Is(err, domain.ErrDelegateSelf):
	respond(w, http.StatusBadRequest, problem{"DELEGATE_SELF", "Pengalihan surel tidak boleh ke diri sendiri."})
// ... default error handling ...
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui interface LeaveRequest dan LeaveRequestInput di client frontend API

Tambahkan field returnedInventory?: string dan delegateId?: string ke antarmuka tipe TypeScript LeaveRequestInput serta field returnedInventory: string dan delegateId?: string ke LeaveRequest pada frontend/lib/api.ts.

- Tipe LeaveRequestInput mengizinkan properti opsional returnedInventory dan delegateId
- Fungsi submitLeaveRequest dapat mengirimkan returnedInventory dan delegateId dalam payload JSON

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  returnedInventory?: string;
  delegateId?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  reviewerId?: string;
  reviewNote?: string;
  returnedInventory: string;
  delegateId?: string;
  createdAt: string;
  decidedAt?: string;
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-preparation

Tambahkan gaya visual untuk bagian persiapan cuti panjang

Menambahkan styling CSS pada leave.css untuk membungkus komponen persiapan cuti panjang (.leave-preparation) termasuk opsi checkbox (.leave-checkbox), input teks inventaris (.leave-inventory-input), dan pilihan delegasi surel (.leave-delegate-select). Mengikuti variabel CSS warna tema dan spacing yang ada.

- Class .leave-preparation dan .leave-checkbox tersedia dan terdefinisi di leave.css
- Layout checklist dan field persiapan cuti panjang tampil serasi dengan form yang ada

```css
.leave-preparation {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-preparation__title {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--color-ink);
  margin: 0;
}

.leave-checkbox {
  display: flex !important;
  flex-direction: row;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.leave-checkbox input[type="checkbox"] {
  width: auto;
  cursor: pointer;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti untuk mendukung input persiapan cuti 5 hari atau lebih

Perbarui LeaveRequestForm untuk menerima prop employees (daftar karyawan untuk tujuan pengalihan surel). Hitung durasi hari dari rentang startDate dan endDate (inklusif kedua ujung). Jika durasi >= 5 hari, tampilkan opsi persiapan keberangkatan cuti (LV-027 pengembalian inventaris dan LV-028 pengalihan surel). Validasi di sisi klien bahwa jika durasi >= 5 hari, minimal satu persiapan dipilih; inventaris maksimal 200 karakter; dan pengalihan surel tidak boleh ke actorId sendiri. Teruskan returnedInventory dan delegateId ke fungsi submitLeaveRequest.

- Jika durasi cuti >= 5 hari, opsi persiapan keberangkatan (inventaris dan delegasi surel) muncul di form
- Jika durasi cuti >= 5 hari dan tidak ada persiapan yang dipilih, form menampilkan pesan validasi error
- Inventaris dibatasi maksimal 200 karakter
- Daftar delegasi surel tidak memperbolehkan pemohon memilih dirinya sendiri
- Data returnedInventory dan delegateId dikirimkan saat pengajuan cuti dibuat

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
}

// Di dalam LeaveRequestForm:
const [hasInventory, setHasInventory] = useState(false);
const [inventory, setInventory] = useState("");
const [hasDelegate, setHasDelegate] = useState(false);
const [delegateId, setDelegateId] = useState("");

const days = startDate && endDate && endDate >= startDate
  ? Math.floor((new Date(endDate).getTime() - new Date(startDate).getTime()) / 86400000) + 1
  : 0;

// Validasi saat submit:
if (days >= 5) {
  if (!hasInventory && !hasDelegate) {
    setError("Cuti 5 hari atau lebih memerlukan persiapan minimal satu.");
    return;
  }
  if (hasInventory && inventory.trim().length > 200) {
    setError("Keterangan inventaris maksimal 200 karakter.");
    return;
  }
  if (hasDelegate && (!delegateId || delegateId === actorId)) {
    setError("Pilih karyawan lain untuk pengalihan surel.");
    return;
  }
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason,
  returnedInventory: hasInventory ? inventory : "",
  delegateId: hasDelegate ? delegateId : undefined,
});
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirimkan daftar karyawan ke form pengajuan cuti

Perbarui pemanggilan LeaveRequestForm di dalam LeaveWorkspace dengan mengoperasikan prop employees={employees} sehingga form dapat merender pilihan karyawan untuk pengalihan surel.

- LeaveWorkspace melewatkan properti employees ke LeaveRequestForm tanpa error tipe TypeScript

```tsx
// Pada LeaveWorkspace render section karyawan:
<LeaveRequestForm
  actorId={actorId}
  employees={employees}
  onSubmitted={() => reload()}
/>
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi persiapan cuti panjang pada tabel daftar cuti

Perbarui tabel LeaveList untuk menambahkan informasi atau kolom persiapan jika pengajuan memiliki returnedInventory atau delegateId, sehingga karyawan dapat melihat rincian inventaris yang dikembalikan atau surel yang dialihkan.

- Kolom persiapan pada tabel menampilkan keterangan pengembalian inventaris dan/atau id karyawan delegasi jika diisi, atau strip ('—') jika kosong

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Persiapan</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
// ... di dalam map tbody:
<td className="leave-muted">
  {r.returnedInventory && <div>Inv: {r.returnedInventory}</div>}
  {r.delegateId && <div>Surel: {r.delegateId}</div>}
  {!r.returnedInventory && !r.delegateId && "—"}
</td>
```

## S12 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan rincian persiapan keberangkatan cuti pada panel tinjauan atasan

Perbarui ReviewItem di leave-review-panel.tsx agar menampilkan informasi persiapan pengembalian inventaris (returnedInventory) dan pengalihan surel (delegateId) jika tersedia, sehingga atasan (manager) dapat memeriksa persiapan sebelum menyetujui atau menolak permohonan.

- ReviewItem menampilkan rincian inventaris yang dikembalikan jika request.returnedInventory tidak kosong
- ReviewItem menampilkan karyawan yang didelegasikan jika request.delegateId ada

```tsx
<div className="leave-review__details">
  <p className="leave-review__who">
    {request.employeeName} · {request.days} hari
  </p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {(request.returnedInventory || request.delegateId) && (
    <div className="leave-review__prep leave-muted">
      {request.returnedInventory && <p>Inventaris: {request.returnedInventory}</p>}
      {request.delegateId && <p>Alihkan surel ke: {request.delegateId}</p>}
    </div>
  )}
</div>
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain LeaveRequest untuk memvalidasi aturan persiapan cuti

Perbarui pemanggilan domain.NewRequest pada unit test domain yang ada agar menyertakan parameter returnedInventory dan delegateID. Tambahkan skenario pengujian baru untuk memverifikasi aturan cuti 5 hari atau lebih: validasi kegagalan jika cuti >= 5 hari tanpa persiapan (ErrPreparationRequired), inventaris melebihi 200 karakter (ErrInventoryTooLong), serta pengalihan surel ke diri sendiri (ErrDelegateSelf). Verifikasi pula bahwa cuti >= 5 hari berhasil dibuat bila minimal salah satu persiapan diisi dengan valid.

- Tes lama tetap lulus dengan parameter baru returnedInventory dan delegateID
- Tes memverifikasi ErrPreparationRequired muncul ketika lama cuti >= 5 hari dan kedua persiapan kosong
- Tes memverifikasi ErrDelegateSelf muncul ketika delegateID sama dengan employee.ID
- Tes memverifikasi ErrInventoryTooLong muncul jika inventaris lebih dari 200 karakter
- Tes memverifikasi NewRequest berhasil saat persiapan valid diisi pada durasi >= 5 hari

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", "", "", now)
	if err != nil || got.Days != 3 {
		t.Fatalf("unexpected: %v %+v", err, got)
	}
}

func TestNewRequestPreparationRules(t *testing.T) {
	// Cuti 5 hari tanpa persiapan -> ErrPreparationRequired
	_, err := NewRequest(rina, day(1), day(5), "Libur", "", "", now)
	if !errors.Is(err, ErrPreparationRequired) {
		t.Fatalf("want ErrPreparationRequired, got %v", err)
	}
	// Cuti 5 hari delegasi ke diri sendiri -> ErrDelegateSelf
	_, err = NewRequest(rina, day(1), day(5), "Libur", "", rina.ID, now)
	if !errors.Is(err, ErrDelegateSelf) {
		t.Fatalf("want ErrDelegateSelf, got %v", err)
	}
	// Cuti 5 hari inventaris > 200 karakter -> ErrInventoryTooLong
	_, err = NewRequest(rina, day(1), day(5), "Libur", strings.Repeat("a", MaxInventoryLength+1), "", now)
	if !errors.Is(err, ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}
	// Cuti 5 hari dengan inventaris valid -> sukses
	got, err := NewRequest(rina, day(1), day(5), "Libur", "Laptop kantor", "", now)
	if err != nil || got.ReturnedInventory != "Laptop kantor" {
		t.Fatalf("unexpected success error: %v %+v", err, got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test application Service untuk persiapan cuti

Perbarui input pengujian pada service_test.go untuk mencakup pengujian pengajuan cuti dengan persiapan keberangkatan (returnedInventory dan delegateID). Tambahkan test case yang memverifikasi bahwa Service.Submit memvalidasi keberadaan delegateID di store (mengembalikan ErrNotFound jika delegateID tidak ada) dan memastikan data persiapan tersimpan dengan benar pada domain.LeaveRequest.

- Tes berhasil mengajukan cuti 5 hari dengan returnedInventory dan delegateID yang valid
- Tes memverifikasi pengajuan ditolak dengan domain.ErrNotFound jika delegateID tidak terdaftar di sistem
- Tes bawaan TestSubmitStoresTheRequestWithItsTrace dan TestSubmitRejectsBadDates tetap lulus

```go
func TestSubmitWithPreparation(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:         "2026-11-17",
		EndDate:           "2026-11-21", // 5 hari
		Reason:            "Liburan panjang",
		ReturnedInventory: "Laptop Lenovo",
		DelegateID:        "e-dimas",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.ReturnedInventory != "Laptop Lenovo" || got.DelegateID != "e-dimas" {
		t.Fatalf("unexpected preparation data: %+v", got)
	}

	// Test delegate tidak ditemukan
	inBadDelegate := in
	inBadDelegate.DelegateID = "e-unknown"
	_, err = service(store).Submit(context.Background(), "e-rina", inBadDelegate)
	if !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound for unknown delegate, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambahkan pengujian handler HTTP untuk validasi persiapan cuti

Tambahkan unit test pada HTTP handler untuk memverifikasi penanganan error persiapan cuti. Pastikan handler merespons HTTP 400 Bad Request dengan kode error yang sesuai ("PREPARATION_REQUIRED", "INVENTORY_TOO_LONG", "DELEGATE_SELF") saat input pengajuan cuti melanggar ketentuan persiapan cuti panjang.

- call POST /api/v1/leave-requests dengan durasi >= 5 hari tanpa persiapan menghasilkan HTTP 400 dan kode PREPARATION_REQUIRED
- call POST /api/v1/leave-requests dengan delegateId sama dengan pemohon menghasilkan HTTP 400 dan kode DELEGATE_SELF
- TestSubmitThenApprove yang sudah ada tetap berjalan dengan sukses

```go
func TestSubmitRejectsInvalidPreparation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Cuti 5 hari tanpa persiapan -> PREPARATION_REQUIRED
	longLeaveNoPrep := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Libur"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longLeaveNoPrep)
	if code != http.StatusBadRequest || body["code"] != "PREPARATION_REQUIRED" {
		t.Fatalf("want 400 PREPARATION_REQUIRED, got %d %v", code, body)
	}

	// Delegasi ke diri sendiri -> DELEGATE_SELF
	selfDelegate := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Libur","delegateId":"e-rina"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", selfDelegate)
	if code != http.StatusBadRequest || body["code"] != "DELEGATE_SELF" {
		t.Fatalf("want 400 DELEGATE_SELF, got %d %v", code, body)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integration test PostgreSQL store untuk field returned_inventory dan delegate_id

Perbarui pemanggilan domain.NewRequest di store_test.go untuk menyertakan parameter returned_inventory dan delegate_id. Verifikasi bahwa saat request dibuat dan dimuat kembali dari PostgreSQL, nilai returned_inventory dan delegate_id tersimpan dan terbaca sesuai dengan yang diajukan.

- store.Create menyimpan field returned_inventory dan delegate_id ke database
- store.Request memuat kembali field ReturnedInventory dan DelegateID dengan benar
- Constraint check_returned_inventory_len dan check_delegate_not_self tervalidasi

```go
func TestCreateDecideAndTrace(t *testing.T) {
	// ... setup ...
	req, err := domain.NewRequest(
		rina,
		time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		time.Date(2026, 11, 21, 0, 0, 0, 0, time.UTC), // 5 hari
		"Acara keluarga",
		"Laptop ThinkPad",
		"e-dimas",
		now,
	)
	if err != nil {
		t.Fatalf("new request: %v", err)
	}
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil || created.ID == "" {
		t.Fatalf("create: %v %+v", err, created)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.ReturnedInventory != "Laptop ThinkPad" || loaded.DelegateID != "e-dimas" {
		t.Fatalf("load preparation: %v %+v", err, loaded)
	}
	// ... lanjut pengujian keputusan seperti biasa ...
}
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe("LeaveRequestForm")

Perbarui komponen test LeaveRequestForm untuk opsi persiapan cuti panjang

Perbarui render LeaveRequestForm dengan menambahkan prop employees yang dibutuhkan. Tambahkan skenario pengujian: (1) untuk cuti < 5 hari opsi persiapan tidak muncul atau tidak wajib; (2) untuk cuti >= 5 hari form mewajibkan minimal satu opsi persiapan dipilih jika disubmit; (3) jika opsi inventaris dipilih dan diisi, data diteruskan ke submitLeaveRequest; (4) jika delegasi surel dipilih ke diri sendiri, form menampilkan pesan error.

- Tes lama yang memanggil LeaveRequestForm diperbarui dengan prop employees
- Tes memverifikasi peringatan muncul jika pengajuan cuti >= 5 hari disubmit tanpa memilih persiapan
- Tes memverifikasi submitLeaveRequest menerima returnedInventory atau delegateId yang dipilih saat form disubmit

```tsx
const mockEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
];

it("requires preparation for leave of 5 days or more", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-21"); // 5 hari
  await user.type(screen.getByLabelText("Alasan"), "Libur panjang");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Cuti 5 hari atau lebih memerlukan persiapan minimal satu.");
  expect(submit).not.toHaveBeenCalled();
});

it("submits preparation details when filled for 5 days leave", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-21");
  await user.type(screen.getByLabelText("Alasan"), "Libur panjang");
  await user.click(screen.getByLabelText("Kembalikan barang inventaris"));
  await user.type(screen.getByPlaceholderText("Nama barang inventaris"), "Laptop kantor");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", {
    startDate: "2026-11-17",
    endDate: "2026-11-21",
    reason: "Libur panjang",
    returnedInventory: "Laptop kantor",
    delegateId: undefined,
  });
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · describe("LeaveReviewPanel")

Perbarui unit test LeaveReviewPanel untuk menampilkan rincian persiapan cuti

Perbarui LeaveReviewPanel test untuk memastikan bahwa jika pengajuan cuti memiliki returnedInventory atau delegateId, teks inventaris yang dikembalikan atau surel yang dialihkan ditampilkan pada panel tinjauan bagi atasan.

- Tes memverifikasi teks inventaris ditampilkan pada panel tinjauan jika returnedInventory diisi
- Tes memverifikasi teks pengalihan surel ditampilkan jika delegateId diisi
- Semua pengujian LeaveReviewPanel yang ada tetap lulus

```tsx
it("displays preparation details when present", () => {
  const reqWithPrep: api.LeaveRequest = {
    ...base,
    days: 5,
    returnedInventory: "Monitor Dell",
    delegateId: "e-dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithPrep]} onDecided={vi.fn()} />);

  expect(screen.getByText(/Inventaris: Monitor Dell/)).toBeInTheDocument();
  expect(screen.getByText(/Alihkan surel ke: e-dimas/)).toBeInTheDocument();
});
```

## Risiko

- BPMN tidak menjelaskan apakah pengisian persiapan inventaris (LV-027) dan pengalihan surel (LV-028) dilakukan saat pengajuan awal atau setelah cuti disetujui (sebelum keberangkatan). Dalam skema ini kolom dibuat fleksibel pada leave_requests dengan nilai default string kosong / NULL.
- Apakah atasan dapat mengubah atau menolak persiapan cuti (LV-027 dan LV-028) secara terpisah, atau persetujuan atasan tetap mencakup seluruh pengajuan sekaligus?
- Apakah karyawan pengganti yang menerima delegasi surel (delegateId) perlu memberikan konfirmasi persetujuan terlebih dahulu dalam proses cuti?
- Apakah nama karyawan delegasi surel perlu di-lookup dari daftar karyawan agar yang tampil adalah nama lengkap dan bukan hanya delegateId?
- Format tampilan nama karyawan pengganti (delegateId) pada panel tinjauan saat ini menggunakan ID karyawan, apakah perlu menampilkan nama lengkap karyawan pengganti?
