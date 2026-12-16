# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_preparation.up.sql

Buat migrasi skema untuk persiapan cuti (LV-027 dan LV-028)

Menambahkan kolom inventaris barang yang dikembalikan (returned_inventory) dan delegasi pengalihan surel (email_delegatee_id) pada tabel leave_requests beserta constraint validasinya. Kolom returned_inventory dibatasi maksimal 200 karakter. Kolom email_delegatee_id mengacu pada tabel employees dan tidak boleh sama dengan employee_id pemohon cuti.

- Kolom returned_inventory dan email_delegatee_id berhasil ditambahkan ke tabel leave_requests.
- Constraint menolak returned_inventory dengan panjang karakter > 200.
- Constraint menolak email_delegatee_id jika bernilai sama dengan employee_id pemohon cuti.

```sql
ALTER TABLE leave_requests
    ADD COLUMN returned_inventory TEXT CHECK (returned_inventory IS NULL OR char_length(returned_inventory) <= 200),
    ADD COLUMN email_delegatee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_email_delegatee_not_self CHECK (email_delegatee_id IS NULL OR email_delegatee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_handover_preparation.down.sql

Buat migrasi rollback untuk persiapan cuti

Menghapus constraint check_email_delegatee_not_self, foreign key email_delegatee_id, serta kolom returned_inventory dan email_delegatee_id dari tabel leave_requests.

- Migrasi down berhasil dieksekusi tanpa galat dan mengembalikan struktur tabel leave_requests ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_email_delegatee_not_self,
    DROP COLUMN IF EXISTS email_delegatee_id,
    DROP COLUMN IF EXISTS returned_inventory;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan fungsi penyimpanan permintaan cuti dengan kolom persiapan cuti

Memperbarui konstanta `selectRequest` dan fungsi `Create` (serta pemindaian data di Store) untuk membaca dan menulis kolom `returned_inventory` dan `email_delegatee_id` dari domain.LeaveRequest ke database PostgreSQL.

- Store.Create menyimpan returned_inventory dan email_delegatee_id ke database.
- Store membaca kembali returned_inventory dan email_delegatee_id pada selectRequest tanpa error scan nil/string.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.returned_inventory, ''), COALESCE(r.email_delegatee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create tx.QueryRow:
// INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, returned_inventory, email_delegatee_id)
// VALUES ($1, $2, $3, $4, $5, $6, $7, NULLIF($8, ''), NULLIF($9, '')) RETURNING id::text
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta trace, dan validasi persiapan cuti

Tambahkan konstanta TraceReturnInventory = "LV-027" dan TraceForwardEmail = "LV-028", error sentinel baru ErrPreparationRequired, ErrReturnedInventoryTooLong, dan ErrDelegateeSelf. Tambahkan field ReturnedInventory string dan EmailDelegateeID string pada struct LeaveRequest. Perbarui NewRequest (atau buat NewRequestWithPreparation) agar menerima returnedInventory dan emailDelegateeID: jika days >= 5, setidaknya salah satu dari returnedInventory atau emailDelegateeID harus diisi (GW-LV-PERSIAPAN-SPLIT / GW-LV-PERSIAPAN-JOIN); jika returnedInventory diisi, panjang karakter maksimal 200 rune; jika emailDelegateeID diisi, nilainya tidak boleh sama dengan ID karyawan pemohon.

- Pengajuan dengan durasi cuti >= 5 hari tanpa returnedInventory dan tanpa emailDelegateeID mengembalikan ErrPreparationRequired
- Pengajuan dengan returnedInventory > 200 karakter mengembalikan ErrReturnedInventoryTooLong
- Pengajuan dengan emailDelegateeID == employee.ID mengembalikan ErrDelegateeSelf
- Pengajuan dengan durasi cuti < 5 hari tetap dapat diproses meski kedua field persiapan kosong

```go
const (
	TraceSubmit          = "LV-001"
	TraceReturnInventory = "LV-027"
	TraceForwardEmail    = "LV-028"
	TraceApprove         = "LV-003"
	TraceReject          = "LV-004"
	MaxInventoryLength   = 200
)

var (
	ErrPreparationRequired      = errors.New("leave preparation is required for 5 days or more")
	ErrReturnedInventoryTooLong = errors.New("returned inventory exceeds 200 characters")
	ErrDelegateeSelf            = errors.New("cannot delegate email to oneself")
)

type LeaveRequest struct {
	// existing fields...
	ReturnedInventory string    `json:"returnedInventory,omitempty"`
	EmailDelegateeID  string    `json:"emailDelegateeId,omitempty"`
}

// di NewRequest:
if days >= 5 {
	returnedInventory = strings.TrimSpace(returnedInventory)
	emailDelegateeID = strings.TrimSpace(emailDelegateeID)
	if returnedInventory == "" && emailDelegateeID == "" {
		return LeaveRequest{}, ErrPreparationRequired
	}
	if len([]rune(returnedInventory)) > MaxInventoryLength {
		return LeaveRequest{}, ErrReturnedInventoryTooLong
	}
	if emailDelegateeID != "" && emailDelegateeID == employee.ID {
		return LeaveRequest{}, ErrDelegateeSelf
	}
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitInput

Perbarui SubmitInput dan metode Submit untuk meneruskan field persiapan cuti

Tambahkan field ReturnedInventory string `json:"returnedInventory"` dan EmailDelegateeID string `json:"emailDelegateeId"` pada struct SubmitInput. Jika emailDelegateeID diisi, validasi keberadaan delegatee melalui store.EmployeeByID atau store.Employees untuk memastikan delegatee valid. Teruskan parameter returnedInventory dan emailDelegateeID ke pembuatan domain.NewRequest dan simpan melalui store.

- SubmitInput menerima field returnedInventory dan emailDelegateeId
- Submit berhasil menyimpan LeaveRequest beserta data persiapan cuti saat validasi domain terpenuhi
- Error domain dari NewRequest diteruskan dengan benar ke pemanggil

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	ReturnedInventory string `json:"returnedInventory"`
	EmailDelegateeID  string `json:"emailDelegateeId"`
}

// di Submit:
req, err := domain.NewRequest(actor, start, end, in.Reason, in.ReturnedInventory, in.EmailDelegateeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Petakan domain error persiapan cuti ke HTTP response di API handler

Perbarui fungsi `fail` pada handler.go untuk memetakan error domain ErrPreparationRequired, ErrReturnedInventoryTooLong, dan ErrDelegateeSelf menjadi HTTP 400 Bad Request dengan kode kesalahan problem yang sesuai ('PREPARATION_REQUIRED', 'INVENTORY_TOO_LONG', 'INVALID_DELEGATEE') dan pesan berbahasa Indonesia yang jelas.

- Request dengan cuti >= 5 hari tanpa persiapan menghasilkan response HTTP 400 PREPARATION_REQUIRED
- Request dengan pengembalian inventaris > 200 karakter menghasilkan response HTTP 400 INVENTORY_TOO_LONG
- Request dengan delegasi ke diri sendiri menghasilkan response HTTP 400 INVALID_DELEGATEE

```go
switch {
case errors.Is(err, domain.ErrPreparationRequired):
	respond(w, http.StatusBadRequest, problem{"PREPARATION_REQUIRED", "Cuti 5 hari atau lebih memerlukan setidaknya satu persiapan: inventaris atau delegasi surel."})
case errors.Is(err, domain.ErrReturnedInventoryTooLong):
	respond(w, http.StatusBadRequest, problem{"INVENTORY_TOO_LONG", "Daftar barang inventaris maksimal 200 karakter."})
case errors.Is(err, domain.ErrDelegateeSelf):
	respond(w, http.StatusBadRequest, problem{"INVALID_DELEGATEE", "Pengalihan surel tidak boleh ditujukan ke diri sendiri."})
// existing cases...
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui antarmuka TypeScript LeaveRequestInput dan LeaveRequest pada klien API

Tambahkan properti opsional returnedInventory?: string dan emailDelegateeId?: string pada type LeaveRequestInput dan LeaveRequest di frontend/lib/api.ts sehingga klien frontend dapat mengirimkan dan menerima data persiapan cuti.

- LeaveRequestInput mendukung properti returnedInventory dan emailDelegateeId
- LeaveRequest mencakup returnedInventory dan emailDelegateeId bertipe string opsional
- submitLeaveRequest mengirimkan kedua field tersebut dalam payload POST /api/v1/leave-requests

```typescript
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  returnedInventory?: string;
  emailDelegateeId?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  returnedInventory?: string;
  emailDelegateeId?: string;
  createdAt: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm

Perbarui pemanggilan komponen LeaveRequestForm di dalam LeaveWorkspace agar meneruskan properti `employees={employees}`. Properti ini diperlukan agar formulir dapat menampilkan pilihan delegasi surel (LV-028) kepada rekan kerja selain pemohon (actorId).

- LeaveRequestForm menerima prop employees dari state yang ada di LeaveWorkspace.
- Komponen tidak memicu type error TypeScript saat dikompilasi.

```tsx
          {!manager && (
            <LeaveRequestForm
              actorId={actorId}
              employees={employees}
              onSubmitted={(created) => {
                setRequests((prev) => [created, ...prev]);
              }}
            />
          )}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan kolom persiapan cuti 5 hari atau lebih pada form pengajuan

Perbarui komponen LeaveRequestForm untuk menerima `employees: Employee[]` pada `LeaveRequestFormProps`. Hitung durasi cuti secara inklusif (kedua ujung) ketika tanggal mulai dan selesai dipilih. Jika durasi cuti >= 5 hari (GW-LV-BERANGKAT), tampilkan bagian persiapan cuti dengan dua pilihan: pengembalian barang inventaris (LV-027, textarea maksimal 200 karakter) dan pengalihan surel kantor (LV-028, dropdown pilihan rekan kerja tidak termasuk actorId). Validasi sebelum pengiriman bahwa setidaknya salah satu persiapan diisi (GW-LV-PERSIAPAN-SPLIT / GW-LV-PERSIAPAN-JOIN) jika durasi >= 5 hari. Teruskan nilai returnedInventory dan emailDelegateeId ke submitLeaveRequest.

- Jika durasi cuti dihitung >= 5 hari, bagian input persiapan cuti ditampilkan di form.
- Input inventaris membatasi panjang teks maksimal 200 karakter.
- Dropdown delegasi surel menampilkan daftar karyawan kecuali pemohon yang sedang aktif.
- Pengiriman form ditolak di sisi klien dengan pesan peringatan jika durasi >= 5 hari tetapi kedua opsi persiapan kosong.
- Jika durasi < 5 hari, pengajuan berhasil tanpa mewajibkan persiapan.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
}

// di dalam LeaveRequestForm:
const [inventory, setInventory] = useState("");
const [delegateeId, setDelegateeId] = useState("");

const days = useMemo(() => {
  if (!startDate || !endDate || endDate < startDate) return 0;
  const s = new Date(startDate);
  const e = new Date(endDate);
  return Math.round((e.getTime() - s.getTime()) / (1000 * 60 * 60 * 24)) + 1;
}, [startDate, endDate]);

// saat submit:
if (days >= 5 && !inventory.trim() && !delegateeId) {
  setError("Cuti 5 hari atau lebih memerlukan setidaknya satu persiapan: inventaris atau delegasi surel.");
  return;
}
// panggil submitLeaveRequest(actorId, { startDate, endDate, reason, returnedInventory: inventory.trim() || undefined, emailDelegateeId: delegateeId || undefined })
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi persiapan cuti pada tabel daftar pengajuan cuti

Perbarui tabel LeaveList untuk menambahkan kolom atau rincian 'Persiapan' jika pengajuan memiliki returnedInventory atau emailDelegateeId. Tampilkan barang inventaris yang dikembalikan atau status pengalihan surel di bawah informasi atau dalam kolom terpisah sehingga karyawan dan manajer dapat melihat detail persiapan cuti.

- Tabel daftar cuti menampilkan informasi barang inventaris dan/atau pengalihan surel jika ada.
- Jika pengajuan tidak memiliki data persiapan cuti, kolom menampilkan tanda strip (—).

```tsx
                    <th scope="col">Hari</th>
                    <th scope="col">Persiapan</th>
                    <th scope="col">Status</th>
// ...
                    <td>{r.days}</td>
                    <td className="leave-muted leave-table__prep">
                      {r.returnedInventory && <div>Inventaris: {r.returnedInventory}</div>}
                      {r.emailDelegateeId && <div>Alih surel: aktif</div>}
                      {!r.returnedInventory && !r.emailDelegateeId && "—"}
                    </td>
                    <td>
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan detail persiapan cuti pada kartu peninjauan manajer

Perbarui komponen ReviewItem pada LeaveReviewPanel agar menampilkan informasi persiapan cuti (LV-027 dan LV-028) yang diisi oleh pemohon jika permintaan cuti berdurasi 5 hari atau lebih atau memiliki returnedInventory / emailDelegateeId.

- Manajer melihat informasi inventaris dan alih surel pada kartu permintaan yang sedang ditinjau jika data tersebut ada.
- Jika permintaan tidak mencakup persiapan cuti, tampilan tinjauan tetap rapi tanpa blok kosong.

```tsx
          <div>
            <p className="leave-review__who">
              {request.employeeName} · {request.days} hari
            </p>
            <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
            <p>{request.reason}</p>
            {(request.returnedInventory || request.emailDelegateeId) && (
              <div className="leave-review__prep">
                {request.returnedInventory && <p><strong>Inventaris:</strong> {request.returnedInventory}</p>}
                {request.emailDelegateeId && <p><strong>Alih surel:</strong> {request.emailDelegateeId}</p>}
              </div>
            )}
          </div>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan gaya CSS untuk form persiapan cuti dan badge persiapan

Tambahkan kelas gaya CSS `.leave-prep-box`, `.leave-prep-field`, `.leave-table__prep`, dan `.leave-review__prep` ke frontend/features/leave/leave.css untuk menata tampilan form persiapan (border pemisah, padding, spasi antar field inventaris dan delegasi) serta keterbacaan data persiapan pada tabel dan kartu peninjauan.

- Elemen dengan class `.leave-prep-box` memiliki background, padding, dan border yang sesuai variabel tema CSS.
- Tampilan form persiapan di perangkat mobile dan desktop tertata rapi tanpa meluap (overflow).

```css
.leave-prep-box {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-prep-box h3 {
  margin: 0;
  font-size: 0.9375rem;
  color: var(--color-ink);
}

.leave-table__prep {
  font-size: 0.8125rem;
  line-height: 1.4;
}

.leave-review__prep {
  margin-top: 8px;
  font-size: 0.875rem;
  padding: 8px;
  background: var(--color-page);
  border-radius: 6px;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain NewRequest dengan skenario validasi persiapan cuti

Perbarui pemanggilan fungsi NewRequest pada file test agar menyertakan argumen returnedInventory dan emailDelegateeID sesuai signature baru di domain.LeaveRequest. Tambahkan test case tabel pengujian untuk aturan persiapan cuti berdurasi >= 5 hari: (1) cuti >= 5 hari tanpa persiapan mengembalikan ErrPreparationRequired, (2) barang inventaris melebihi 200 karakter mengembalikan ErrReturnedInventoryTooLong, (3) delegasi surel ke ID pemohon sendiri mengembalikan ErrDelegateeSelf, dan (4) pengajuan cuti >= 5 hari berhasil jika salah satu atau kedua persiapan diisi dengan valid.

- `go test ./backend/internal/leave/domain/...` berjalan sukses tanpa error kompilasi signature NewRequest.
- Kasus cuti 5 hari atau lebih tanpa pengisian inventaris maupun delegasi surel menghasilkan `ErrPreparationRequired`.
- Kasus inventaris > 200 karakter menghasilkan `ErrReturnedInventoryTooLong`.
- Kasus delegasi surel ke ID sendiri menghasilkan `ErrDelegateeSelf`.

```go
func TestNewRequestPreparationRules(t *testing.T) {
	longInventory := strings.Repeat("a", 201)
	cases := []struct {
		name        string
		start, end  time.Time
		inventory   string
		delegateeID string
		want        error
	}{
		{"5 days without prep", day(1), day(5), "", "", ErrPreparationRequired},
		{"inventory too long", day(1), day(5), longInventory, "", ErrReturnedInventoryTooLong},
		{"delegatee is self", day(1), day(5), "", rina.ID, ErrDelegateeSelf},
		{"valid with inventory", day(1), day(5), "Laptop kantor", "", nil},
		{"valid with delegatee", day(1), day(5), "", "e-dimas", nil},
		{"under 5 days without prep", day(1), day(4), "", "", nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequest(rina, c.start, c.end, "Alasan cuti", c.inventory, c.delegateeID, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Uji pengajuan cuti berdurasi panjang dengan data persiapan pada application service

Perbarui suite pengujian service untuk menguji skenario pengajuan cuti 5 hari atau lebih melalui service.Submit. Tambahkan pengujian yang memverifikasi bahwa pengajuan cuti >= 5 hari berhasil menyimpan field ReturnedInventory dan EmailDelegateeID ke dalam store, serta menolak jika delegasi surel merujuk ke pemohon sendiri atau persiapan tidak diisi.

- `go test ./backend/internal/leave/application/...` berjalan sukses.
- Pengajuan cuti 5 hari dengan inventaris dan emailDelegateeID tersimpan dengan nilai yang sesuai pada domain.LeaveRequest.
- Pengajuan cuti 5 hari tanpa inventaris dan delegatee ditolak dengan `ErrPreparationRequired`.

```go
func TestSubmitWithPreparation(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:         "2026-11-17",
		EndDate:           "2026-11-21", // 5 days inclusive
		Reason:            "Liburan panjang",
		ReturnedInventory: "Laptop Lenovo",
		EmailDelegateeID:  "e-dimas",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 5 || got.ReturnedInventory != "Laptop Lenovo" || got.EmailDelegateeID != "e-dimas" {
		t.Fatalf("unexpected stored prep data: %+v", got)
	}

	// Test rejection when >= 5 days without prep
	inNoPrep := in
	inNoPrep.ReturnedInventory = ""
	inNoPrep.EmailDelegateeID = ""
	if _, err := service(store).Submit(context.Background(), "e-rina", inNoPrep); !errors.Is(err, domain.ErrPreparationRequired) {
		t.Fatalf("want ErrPreparationRequired, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambahkan pengujian HTTP handler untuk validasi dan error mapping persiapan cuti

Tambahkan test function baru di handler_test.go untuk memvalidasi respon HTTP 400 Bad Request saat request cuti 5 hari dikirim tanpa persiapan (kode PREPARATION_REQUIRED), saat inventaris lebih dari 200 karakter (kode INVENTORY_TOO_LONG), dan saat delegatee adalah diri sendiri (kode INVALID_DELEGATEE). Verifikasi pula bahwa request POST yang valid dengan durasi >= 5 hari menghasilkan HTTP 201 Created dengan data inventaris dan delegasi yang sesuai.

- `go test ./backend/internal/leave/adapter/http/...` lulus pengujian.
- Pengiriman POST request cuti >= 5 hari tanpa persiapan menghasilkan status 400 dan code `PREPARATION_REQUIRED`.
- Pengiriman POST request dengan emailDelegateeId sama dengan aktor menghasilkan status 400 dan code `INVALID_DELEGATEE`.
- Pengiriman POST request cuti >= 5 hari dengan data persiapan valid mengembalikan HTTP 201.

```go
func TestSubmitPreparationValidations(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// 5 days (Nov 17 - Nov 21) without preparation
	bodyNoPrep := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Libur"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyNoPrep)
	if code != http.StatusBadRequest || body["code"] != "PREPARATION_REQUIRED" {
		t.Fatalf("want PREPARATION_REQUIRED, got %d %v", code, body)
	}

	// Delegatee self
	bodySelf := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Libur","emailDelegateeId":"e-rina"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodySelf)
	if code != http.StatusBadRequest || body["code"] != "INVALID_DELEGATEE" {
		t.Fatalf("want INVALID_DELEGATEE, got %d %v", code, body)
	}

	// Valid 5 days with preparation
	bodyValid := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Libur","returnedInventory":"Laptop","emailDelegateeId":"e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyValid)
	if code != http.StatusCreated {
		t.Fatalf("want 201 Created, got %d %v", code, body)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk memverifikasi input dan validasi persiapan cuti

Perbarui pemanggilan render LeaveRequestForm dengan menyertakan mock `employees`. Tambahkan pengujian yang memverifikasi bahwa: (1) bagian persiapan cuti muncul ketika rentang tanggal >= 5 hari, (2) formulir menolak pengajuan jika cuti >= 5 hari dan kedua input persiapan kosong, (3) daftar pilihan pengalihan surel tidak menyertakan actorId pemohon, dan (4) submitLeaveRequest dipanggil dengan data returnedInventory dan emailDelegateeId ketika diisi.

- `pnpm test frontend/features/leave/leave-request-form.test.tsx` berhasil dieksekusi tanpa error.
- Input persiapan cuti hanya muncul ketika rentang tanggal menghasilkan 5 hari atau lebih.
- Formulir menampilkan pesan error dan memblokir pengiriman jika cuti >= 5 hari tanpa persiapan.
- Pilihan rekan kerja untuk pengalihan surel tidak memuat pemohon (actorId).

```tsx
const mockEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
];

it("shows preparation fields when duration is 5 days or more and validates input", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  // 5 days: 2026-11-17 to 2026-11-21
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-21");
  await user.type(screen.getByLabelText("Alasan"), "Liburan panjang");

  // Prep box should be visible
  expect(screen.getByLabelText(/inventaris/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/alih surel/i)).toBeInTheDocument();

  // Attempt submit without prep
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent(/memerlukan setidaknya satu persiapan/i);
  expect(submit).not.toHaveBeenCalled();

  // Fill inventory and submit
  await user.type(screen.getByLabelText(/inventaris/i), "Laptop kantor");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    returnedInventory: "Laptop kantor",
  }));
});
```

## Risiko

- BPMN menyatakan bahwa karyawan memilih persiapan paling sedikit satu jika cuti >= 5 hari, namun belum ada aturan apakah validasi kombinasi 'minimal satu persiapan' harus dipaksakan di level CHECK constraint database atau sepenuhnya ditangani di layer usecase/domain.
- Apakah persiapan cuti (pengembalian inventaris / alih surel) diperbolehkan jika cuti kurang dari 5 hari, ataukah harus dilarang/dikosongkan secara ketat oleh sistem?
- Jika zona waktu peramban pengguna berbeda dengan backend (UTC), kalkulasi durasi hari inklusif di sisi klien berpotensi selisih 1 hari pada batas tanggal tengah malam jika tidak disinkronkan.
- Apakah durasi cuti 5 hari atau lebih memperhitungkan hari libur/akhir pekan atau hanya selisih tanggal kalender secara inklusif (saat ini sistem menggunakan selisih kalender inklusif sesuai catatan BPMN).
