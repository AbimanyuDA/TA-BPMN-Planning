# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_preparation.up.sql

Buat migrasi skema tabel untuk persiapan cuti (handover)

Menambahkan kolom atau tabel baru untuk menampung persiapan cuti jika durasi cuti >= 5 hari: pengembalian barang inventaris (maksimal 200 karakter) dan pengalihan surel kantor (ke karyawan lain yang valid). Menambahkan kolom `returned_inventory` (VARCHAR(200)/TEXT dengan constraint char_length <= 200) dan `forward_email_to` (TEXT REFERENCES employees(id)) pada tabel `leave_requests`, serta memperbarui constraint status bila diperlukan atau memvalidasi foreign key pengalihan surel.

- Migrasi 000003_handover_preparation.up.sql dapat dieksekusi tanpa galat pada database PostgreSQL.
- Kolom returned_inventory menolak string dengan panjang lebih dari 200 karakter.
- Constraint chk_forward_email_not_self mencegah karyawan mengalihkan email ke dirinya sendiri.

```sql
ALTER TABLE leave_requests
    ADD COLUMN returned_inventory TEXT CHECK (returned_inventory IS NULL OR char_length(returned_inventory) <= 200),
    ADD COLUMN forward_email_to TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_forward_email_not_self CHECK (forward_email_to IS NULL OR forward_email_to <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_handover_preparation.down.sql

Buat rollback skema migrasi persiapan cuti

Menghapus kolom `returned_inventory`, `forward_email_to`, serta constraint terkait dari tabel `leave_requests` saat migrasi di-rollback.

- Migrasi 000003_handover_preparation.down.sql dapat dieksekusi untuk mengembalikan skema leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_forward_email_not_self,
    DROP COLUMN IF EXISTS forward_email_to,
    DROP COLUMN IF EXISTS returned_inventory;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan mapper database di Postgres Store

Memperbarui kueri SQL `selectRequest` dan pemindaian (scan) baris hasil kueri pada `backend/internal/leave/adapter/postgres/store.go` untuk membaca kolom baru `returned_inventory` dan `forward_email_to` ke dalam struct domain `LeaveRequest`.

- Fungsi pembacaan permintaan cuti mengembalikan nilai returned_inventory dan forward_email_to yang sesuai dari database.
- Pemanggilan selectRequest tidak menyebabkan error scanning column mismatch.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.returned_inventory, ''), COALESCE(r.forward_email_to, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// saat scanning row:
// &req.ReturnedInventory, &req.ForwardEmailTo
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain model, error, trace, dan validasi persiapan cuti

Tambahkan konstanta Trace (TraceReturnInventory = 'LV-027', TraceForwardEmail = 'LV-028') dan error domain untuk persiapan cuti (ErrHandoverRequired, ErrHandoverNotAllowed, ErrInventoryTooLong, ErrInvalidForwardEmail). Tambahkan field ReturnedInventory dan ForwardEmailTo ke struct LeaveRequest. Perbarui NewRequest (atau fungsi validasi terkait) agar menerima persiapan cuti jika durasi cuti >= 5 hari: wajib memilih minimal satu persiapan (inventaris atau alih surel), inventaris maksimal 200 karakter, dan surel tidak boleh dialihkan ke diri sendiri. Jika durasi cuti < 5 hari, persiapan cuti tidak boleh diisi.

- LeaveRequest memiliki field ReturnedInventory dan ForwardEmailTo
- Pengajuan cuti >= 5 hari menolak input jika kedua persiapan kosong dengan ErrHandoverRequired
- Pengajuan cuti < 5 hari menolak input jika ada persiapan terisi dengan ErrHandoverNotAllowed
- Deskripsi inventaris > 200 karakter ditolak dengan ErrInventoryTooLong
- Pengalihan surel ke ID pemohon sendiri ditolak dengan ErrInvalidForwardEmail

```go
var (
	ErrHandoverRequired   = errors.New("persiapan cuti wajib dipilih untuk cuti 5 hari atau lebih")
	ErrHandoverNotAllowed = errors.New("persiapan cuti hanya untuk cuti 5 hari atau lebih")
	ErrInventoryTooLong   = errors.New("barang inventaris melebihi 200 karakter")
	ErrInvalidForwardEmail = errors.New("pengalihan surel tidak valid")
)

const (
	TraceReturnInventory = "LV-027"
	TraceForwardEmail    = "LV-028"
)

type LeaveRequest struct {
	// ... existing fields ...
	ReturnedInventory string
	ForwardEmailTo    string
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan use case Service.Submit untuk persiapan cuti

Tambahkan field ReturnedInventory dan ForwardEmailTo ke SubmitInput. Pada method Submit, validasi tanggal untuk menghitung jumlah hari, panggil domain logic untuk validasi aturan persiapan cuti (LV-027 dan LV-028 jika >= 5 hari), dan pastikan jika ForwardEmailTo diisi, penerima alih surel adalah karyawan yang terdaftar dan bukan pemohon. Teruskan data persiapan cuti ke domain model sebelum disimpan ke Store.

- SubmitInput mendukung field returned_inventory dan forward_email_to
- Submit berhasil memvalidasi keberadaan karyawan target alih surel
- Store.Create menerima entity LeaveRequest dengan field persiapan cuti yang sesuai

```go
type SubmitInput struct {
	StartDate         string `json:"start_date"`
	EndDate           string `json:"end_date"`
	Reason            string `json:"reason"`
	ReturnedInventory string `json:"returned_inventory,omitempty"`
	ForwardEmailTo    string `json:"forward_email_to,omitempty"`
}

// Di dalam Service.Submit:
if in.ForwardEmailTo != "" {
	if in.ForwardEmailTo == actor.ID {
		return domain.LeaveRequest{}, domain.ErrInvalidForwardEmail
	}
	if _, err := s.Store.Employee(ctx, in.ForwardEmailTo); err != nil {
		return domain.LeaveRequest{}, domain.ErrInvalidForwardEmail
	}
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Petakan error domain baru persiapan cuti ke respons HTTP problem

Perbarui pemetaan error pada fungsi penanganan error (fail) di adapter HTTP untuk memetakan ErrHandoverRequired, ErrHandoverNotAllowed, ErrInventoryTooLong, dan ErrInvalidForwardEmail ke status HTTP 400 Bad Request atau 422 Unprocessable Entity dengan kode error standar (misalnya 'HANDOVER_REQUIRED', 'INVENTORY_TOO_LONG', 'INVALID_FORWARD_EMAIL').

- Pengiriman submit dengan persiapan tidak valid mengembalikan respons JSON problem dengan kode yang sesuai dan HTTP 400

```go
case errors.Is(err, domain.ErrHandoverRequired):
	respond(w, http.StatusBadRequest, problem{"HANDOVER_REQUIRED", "Cuti 5 hari atau lebih wajib memilih minimal satu persiapan cuti."})
case errors.Is(err, domain.ErrHandoverNotAllowed):
	respond(w, http.StatusBadRequest, problem{"HANDOVER_NOT_ALLOWED", "Persiapan cuti hanya berlaku untuk cuti 5 hari atau lebih."})
case errors.Is(err, domain.ErrInventoryTooLong):
	respond(w, http.StatusBadRequest, problem{"INVENTORY_TOO_LONG", "Barang inventaris maksimal 200 karakter."})
case errors.Is(err, domain.ErrInvalidForwardEmail):
	respond(w, http.StatusBadRequest, problem{"INVALID_FORWARD_EMAIL", "Karyawan pengalihan surel tidak valid."})

```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe LeaveRequest, LeaveRequestInput, dan helper API frontend

Perbarui antarmuka TypeScript LeaveRequest dan LeaveRequestInput di frontend/lib/api.ts untuk menyertakan properti opsional returned_inventory?: string dan forward_email_to?: string. Pastikan submitLeaveRequest mengirimkan payload yang mencakup field baru ini.

- Tipe LeaveRequestInput dan LeaveRequest memiliki field returned_inventory dan forward_email_to
- Fungsi submitLeaveRequest dapat mengirimkan input dengan field persiapan cuti tanpa error tipe TypeScript

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  returned_inventory?: string;
  forward_email_to?: string;
}

export interface LeaveRequest {
  // ... existing fields ...
  returned_inventory?: string;
  forward_email_to?: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke komponen formulir pengajuan cuti

Perbarui pemanggilan `<LeaveRequestForm />` di `LeaveWorkspace` agar menerima prop `employees` yang sudah dimuat dari API, sehingga formulir dapat menyajikan daftar karyawan tujuan pengalihan surel (LV-028).

- Komponen LeaveRequestForm menerima prop daftar karyawan (employees)
- Daftar karyawan tidak kosong ketika dimuat dan diteruskan dengan benar ke formulir

```tsx
// frontend/features/leave/leave-workspace.tsx
// Di dalam return LeaveWorkspace saat merender LeaveRequestForm:
<LeaveRequestForm
  actorId={actorId}
  employees={employees}
  onSubmitted={() => reload()}
/>
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input persiapan cuti untuk durasi cuti 5 hari atau lebih

Perbarui `LeaveRequestFormProps` untuk menerima `employees: Employee[]`. Hitung durasi cuti inklusif kedua ujung tanggal (start_date dan end_date). Jika durasi cuti >= 5 hari (GW-LV-BERANGKAT), tampilkan bagian persiapan cuti dengan dua pilihan (GW-LV-PERSIAPAN-SPLIT): pengembalian barang inventaris (LV-027, textarea maks 200 karakter) dan pengalihan surel kantor (LV-028, dropdown pilihan karyawan kecuali pemohon). Validasi pada submit bahwa jika cuti >= 5 hari, pemohon wajib memilih dan mengisi minimal salah satu opsi persiapan cuti. Kirim `returned_inventory` dan `forward_email_to` pada `submitLeaveRequest`.

- Bagian persiapan cuti hanya muncul jika durasi cuti >= 5 hari
- Form menolak submit jika cuti >= 5 hari namun tidak ada satupun persiapan cuti yang dipilih
- Textarea inventaris dibatasi maksimal 200 karakter
- Pilihan karyawan alih surel mengecualikan pemohon cuti (actorId)
- Payload submitLeaveRequest menyertakan returned_inventory dan forward_email_to sesuai pilihan

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees?: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
}

// Hitung hari inklusif
const diffDays = startDate && endDate && endDate >= startDate
  ? Math.floor((new Date(endDate).getTime() - new Date(startDate).getTime()) / 86400000) + 1
  : 0;
const isLongLeave = diffDays >= 5;

// State persiapan cuti
const [hasInventory, setHasInventory] = useState(false);
const [inventory, setInventory] = useState("");
const [hasEmailForward, setHasEmailForward] = useState(false);
const [forwardTo, setForwardTo] = useState("");

// Validasi saat submit
if (isLongLeave) {
  if (!hasInventory && !hasEmailForward) {
    setError("Pilih minimal satu persiapan cuti (inventaris atau alih surel).");
    return;
  }
  if (hasInventory && inventory.trim() === "") {
    setError("Tuliskan barang inventaris yang dikembalikan.");
    return;
  }
  if (hasEmailForward && !forwardTo) {
    setError("Pilih karyawan penerima pengalihan surel.");
    return;
  }
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi persiapan cuti pada tabel daftar permintaan

Perbarui tabel `LeaveList` untuk menampilkan kolom baru 'Persiapan' (atau di dalam rincian permintaan). Tampilkan detail barang inventaris yang dikembalikan (LV-027) dan/atau surel kantor yang dialihkan (LV-028) jika tersedia pada objek `LeaveRequest`.

- Kolom persiapan muncul di tabel daftar permintaan cuti
- Jika pengajuan memiliki returned_inventory atau forward_email_to, teks ditampilkan dengan jelas
- Jika tidak ada persiapan cuti, ditampilkan tanda strip ('—')

```tsx
// frontend/features/leave/leave-list.tsx
// Tambahkan kolom di header tabel:
<th scope="col">Persiapan</th>

// Di baris body tabel:
<td>
  {r.returned_inventory || r.forward_email_to ? (
    <div className="leave-handover-summary">
      {r.returned_inventory && <div>Inventaris: {r.returned_inventory}</div>}
      {r.forward_email_to && <div>Alih surel: {r.forward_email_to}</div>}
    </div>
  ) : (
    <span className="leave-muted">—</span>
  )}
</td>
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi persiapan cuti pada kartu peninjauan manajer

Perbarui komponen `ReviewItem` pada `LeaveReviewPanel` agar manajer dapat melihat detail pengembalian inventaris dan/atau pengalihan surel saat meninjau permintaan cuti (LV-002) yang berdurasi 5 hari atau lebih.

- Permintaan yang memiliki returned_inventory atau forward_email_to menampilkan rincian tersebut pada panel review atasan
- Permintaan tanpa persiapan cuti tidak menampilkan blok persiapan cuti kosong

```tsx
// frontend/features/leave/leave-review-panel.tsx di dalam ReviewItem:
<p>{request.reason}</p>
{(request.returned_inventory || request.forward_email_to) && (
  <div className="leave-review__handover">
    <p className="leave-eyebrow">Persiapan cuti:</p>
    {request.returned_inventory && <p>Inventaris: {request.returned_inventory}</p>}
    {request.forward_email_to && <p>Alih surel ke: {request.forward_email_to}</p>}
  </div>
)}
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tata letak untuk bagian persiapan cuti dan ringkasan handover

Tambahkan aturan CSS baru di `frontend/features/leave/leave.css` untuk elemen persiapan cuti pada formulir (`.leave-handover-group`, `.leave-handover-item`, `.leave-char-count`), ringkasan di tabel (`.leave-handover-summary`), dan panel review (`.leave-review__handover`).

- CSS termuat tanpa konflik dan menerapkan gaya border, gap, dan font-size sesuai variabel desain
- Elemen form checkbox dan textarea persiapan cuti tertata rapi

```css
.leave-handover-group {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: 6px;
  background: var(--color-page);
}

.leave-handover-item {
  display: grid;
  gap: 6px;
}

.leave-checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  font-weight: 600;
}

.leave-review__handover {
  margin-top: 8px;
  padding: 8px;
  background: var(--color-page);
  border-radius: 4px;
  font-size: 0.875rem;
}

.leave-handover-summary {
  font-size: 0.8125rem;
  line-height: 1.4;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test domain untuk aturan persiapan cuti

Tambahkan skenario pengujian di `backend/internal/leave/domain/leave_request_test.go` untuk memvalidasi persyaratan persiapan cuti: pengajuan cuti 5 hari atau lebih tanpa persiapan memicu `ErrHandoverRequired`, pengajuan cuti kurang dari 5 hari dengan persiapan memicu `ErrHandoverNotAllowed`, pengembalian inventaris lebih dari 200 karakter memicu `ErrInventoryTooLong`, dan pengalihan surel ke diri sendiri memicu `ErrInvalidForwardEmail`. Pastikan juga pembuatan permintaan cuti >= 5 hari berhasil ketika inventaris dan/atau alih surel diisi dengan benar.

- Pengujian memverifikasi penolakan pengajuan cuti >= 5 hari tanpa persiapan cuti dengan ErrHandoverRequired.
- Pengujian memverifikasi penolakan persiapan cuti pada cuti < 5 hari dengan ErrHandoverNotAllowed.
- Pengujian memverifikasi penolakan teks inventaris yang melebihi 200 karakter dengan ErrInventoryTooLong.
- Pengujian memverifikasi pengajuan cuti >= 5 hari dengan salah satu atau kedua opsi persiapan berhasil dibuat.

```go
func TestNewRequestHandoverValidation(t *testing.T) {
	// Cuti 5 hari tanpa persiapan -> ErrHandoverRequired
	_, err := NewRequestWithHandover(rina, day(1), day(5), "Liburan", "", "", now)
	if !errors.Is(err, ErrHandoverRequired) {
		t.Fatalf("want ErrHandoverRequired, got %v", err)
	}

	// Cuti < 5 hari dengan persiapan -> ErrHandoverNotAllowed
	_, err = NewRequestWithHandover(rina, day(1), day(3), "Liburan", "Laptop", "", now)
	if !errors.Is(err, ErrHandoverNotAllowed) {
		t.Fatalf("want ErrHandoverNotAllowed, got %v", err)
	}

	// Inventaris > 200 karakter -> ErrInventoryTooLong
	_, err = NewRequestWithHandover(rina, day(1), day(5), "Liburan", strings.Repeat("a", 201), "", now)
	if !errors.Is(err, ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Uji service pengajuan cuti dengan persiapan handover dan validasi surel

Perbarui dan tambahkan unit test di `backend/internal/leave/application/service_test.go` untuk menguji use case pengajuan cuti (`Service.Submit`) dengan input persiapan cuti. Uji bahwa cuti berdurasi >= 5 hari berhasil disimpan beserta field `ReturnedInventory` dan `ForwardEmailTo`, penolakan pengalihan surel jika ditujukan ke pemohon sendiri (`ErrInvalidForwardEmail`), serta penolakan jika karyawan tujuan tidak terdaftar di store.

- Submit cuti berdurasi >= 5 hari dengan `ForwardEmailTo` sama dengan ID pemohon ditolak dengan error `ErrInvalidForwardEmail`.
- Submit cuti berdurasi >= 5 hari dengan `ForwardEmailTo` ke karyawan yang valid dan/atau `ReturnedInventory` tersimpan dengan benar di store.
- Request yang disimpan memiliki atribut ReturnedInventory dan ForwardEmailTo yang sesuai.

```go
func TestSubmitWithHandoverSuccessAndValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Cuti 5 hari dialihkan ke diri sendiri -> ErrInvalidForwardEmail
	_, err := svc.Submit(ctx, "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "Cuti panjang",
		ForwardEmailTo: "e-rina",
	})
	if !errors.Is(err, domain.ErrInvalidForwardEmail) {
		t.Fatalf("want ErrInvalidForwardEmail, got %v", err)
	}

	// Cuti 5 hari dialihkan ke e-dimas dan ada inventaris -> Sukses
	got, err := svc.Submit(ctx, "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "Cuti panjang",
		ReturnedInventory: "Laptop", ForwardEmailTo: "e-dimas",
	})
	if err != nil || got.ReturnedInventory != "Laptop" || got.ForwardEmailTo != "e-dimas" {
		t.Fatalf("submit handover failed: %v %+v", err, got)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Uji endpoint HTTP pengajuan cuti berdurasi 5 hari atau lebih dan error handling

Perbarui `backend/internal/leave/adapter/http/handler_test.go` untuk menguji pengiriman payload dengan `returned_inventory` dan `forward_email_to` pada `POST /api/v1/leave-requests`. Uji respons 400 Bad Request ketika cuti >= 5 hari tidak menyertakan persiapan cuti (`HANDOVER_REQUIRED`) atau inventaris melebihi 200 karakter (`INVENTORY_TOO_LONG`), serta pastikan pengajuan valid menghasilkan status 201 Created dengan data persiapan cuti yang sesuai.

- Request cuti 5 hari tanpa persiapan mengembalikan HTTP status 400 dengan error code `HANDOVER_REQUIRED`.
- Request cuti 5 hari dengan data persiapan yang valid mengembalikan HTTP status 201 Created dan menyertakan field persiapan cuti.

```go
func TestSubmitWithHandoverHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Cuti 5 hari tanpa persiapan -> 400 Bad Request HANDOVER_REQUIRED
	bodyLong := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Libur panjang"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyLong)
	if code != http.StatusBadRequest || res["code"] != "HANDOVER_REQUIRED" {
		t.Fatalf("expected 400 HANDOVER_REQUIRED, got %d %v", code, res)
	}

	// Cuti 5 hari dengan inventaris -> 201 Created
	bodyValid := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Libur panjang","returnedInventory":"Laptop kantor"}`
	code, res = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyValid)
	if code != http.StatusCreated {
		t.Fatalf("expected 201, got %d %v", code, res)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk input persiapan cuti

Perbarui `frontend/features/leave/leave-request-form.test.tsx` untuk menyertakan prop `employees`. Tambahkan pengujian bahwa ketika rentang tanggal 5 hari atau lebih dipilih: elemen persiapan cuti (checkbox/input inventaris dan dropdown alih surel) muncul, pengajuan tanpa memilih persiapan dicegah dengan menampilkan pesan kesalahan, dan pengajuan dengan inventaris atau alih surel memanggil `submitLeaveRequest` dengan atribut `returned_inventory` dan/atau `forward_email_to`.

- Form menampilkan opsi persiapan cuti jika selisih tanggal >= 5 hari inklusif.
- Form menampilkan pesan validasi dan memblokir submit jika cuti >= 5 hari tanpa memilih persiapan.
- Payload `submitLeaveRequest` menyertakan `returned_inventory` dan/atau `forward_email_to` saat form berhasil disubmit.

```tsx
it("requires preparation for leave of 5 days or more", async () => {
  const employees = [{ id: "e-dimas", name: "Dimas", role: "EMPLOYEE" }];
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);

  await fill("2026-11-17", "2026-11-21", "Libur panjang");

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu persiapan cuti");
  expect(submit).not.toHaveBeenCalled();

  const user = userEvent.setup();
  await user.click(screen.getByLabelText(/Kembalikan barang inventaris/i));
  await user.type(screen.getByLabelText(/Barang yang dikembalikan/i), "Laptop ThinkPad");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    startDate: "2026-11-17",
    endDate: "2026-11-21",
    returned_inventory: "Laptop ThinkPad",
  }));
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk menampilkan informasi persiapan cuti

Perbarui `frontend/features/leave/leave-review-panel.test.tsx` untuk memverifikasi bahwa kartu peninjauan permintaan cuti menampilkan rincian barang inventaris yang dikembalikan dan/atau pengalihan surel jika data tersebut ada pada objek permintaan cuti.

- Panel peninjauan me-render informasi inventaris jika `returned_inventory` terisi.
- Panel peninjauan me-render informasi alih surel jika `forward_email_to` terisi.

```tsx
it("renders preparation handover details when present", () => {
  const requestWithHandover: api.LeaveRequest = {
    ...base,
    days: 5,
    returned_inventory: "Laptop dan ID card",
    forward_email_to: "Dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[requestWithHandover]} onDecided={vi.fn()} />);

  expect(screen.getByText(/Inventaris: Laptop dan ID card/)).toBeInTheDocument();
  expect(screen.getByText(/Alih surel ke: Dimas/)).toBeInTheDocument();
});
```

## Risiko

- BPMN menyebutkan bahwa karyawan memilih persiapan yang perlu ia lakukan (paling sedikit satu) ketika cuti >= 5 hari, namun belum ada aturan eksplisit apakah persiapan ini diisi saat pengajuan awal (LV-001) atau sebagai task terpisah pasca persetujuan manajer. Di DB diasumsikan tersimpan di baris permintaan cuti yang sama.
- BPMN tidak menjelaskan apakah tugas LV-027 dan LV-028 dapat dilakukan secara terpisah setelah persetujuan atasan atau wajib diisi di awal saat pengajuan cuti (LV-001); implementasi saat ini mengasumsikan input dimasukkan saat pengajuan formulir cuti atau validasi dilakukan bersamaan sesuai alur gateway.
- Apakah nama karyawan tujuan pengalihan surel perlu ditampilkan lengkap bukan hanya ID pada tabel permintaan cuti dan panel peninjauan?
- Jika field employees pada backend leavetest belum lengkap untuk pengujian alih surel, perlu memastikan inisialisasi ID karyawan penerima selalu sinkron di mock/test double.
- BPMN mendefinisikan batas maksimal 200 karakter untuk inventaris, namun tidak mendefinisikan apakah karyawan boleh memilih kedua opsi persiapan secara bersamaan atau hanya salah satu (inclusive split memungkinkan keduanya).
