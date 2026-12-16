# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_preparation.up.sql

Buat migrasi skema tabel untuk persiapan cuti

Menambahkan kolom inventaris dan pengalihan surel pada permintaan cuti serta batasan integritasnya. LV-027 mencatat barang inventaris maksimal 200 karakter. LV-028 mencatat pengalihan surel ke karyawan lain (bukan pemohon).

- Kolom returned_items dan delegate_id berhasil ditambahkan ke leave_requests.
- Constraint check_returned_items_length menolak string dengan panjang lebih dari 200 karakter.
- Constraint check_delegate_not_self menolak nilai delegate_id yang sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN returned_items TEXT,
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_returned_items_length CHECK (returned_items IS NULL OR char_length(returned_items) <= 200),
    ADD CONSTRAINT check_delegate_not_self CHECK (delegate_id IS NULL OR delegate_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_handover_preparation.down.sql

Buat migrasi rollback untuk persiapan cuti

Menghapus kolom returned_items dan delegate_id beserta constraint terkait dari leave_requests.

- Migrasi down berhasil dieksekusi tanpa galat dan mengembalikan struktur leave_requests ke versi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_delegate_not_self,
    DROP CONSTRAINT IF EXISTS check_returned_items_length,
    DROP COLUMN IF EXISTS delegate_id,
    DROP COLUMN IF EXISTS returned_items;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest dan mapping domain LeaveRequest di PostgreSQL adapter

Perbarui konstanta selectRequest dan fungsi pemindaian baris query untuk menyertakan kolom returned_items dan delegate_id. Perbarui juga fungsi Create untuk menyertakan nilai returned_items dan delegate_id saat insert ke database.

- Query Create menyimpan nilai returned_items dan delegate_id secara benar.
- Query pencarian mengembalikan data returned_items dan delegate_id yang sesuai.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.returned_items, ''), COALESCE(r.delegate_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada store.Create:
`INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, returned_items, delegate_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, NULLIF($8, ''), NULLIF($9, ''))
RETURNING id::text`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain LeaveRequest dan NewRequest dengan validasi persiapan cuti

Tambahkan konstanta TraceReturnItems = "LV-027", TraceForwardEmail = "LV-028", MaxReturnedItemsLength = 200, serta error ErrPreparationRequired, ErrReturnedItemsTooLong, dan ErrDelegateSelf. Tambahkan field ReturnedItems dan DelegateID pada struct LeaveRequest. Pada fungsi NewRequest, tambahkan parameter returnedItems dan delegateID (atau struct parameter baru/ekstensi). Jika durasi cuti (days) >= 5, validasi bahwa minimal satu persiapan dilakukan (returnedItems tidak kosong atau delegateID tidak kosong). Jika returnedItems diisi, pastikan panjang karakter <= 200. Jika delegateID diisi, pastikan delegateID != employee.ID.

- LeaveRequest memiliki field ReturnedItems dan DelegateID.
- NewRequest menghasilkan ErrPreparationRequired jika days >= 5 dan kedua returnedItems serta delegateID kosong.
- NewRequest tidak menghasilkan ErrPreparationRequired jika days < 5 meskipun returnedItems dan delegateID kosong.
- NewRequest menghasilkan ErrReturnedItemsTooLong jika panjang returnedItems > 200 karakter.
- NewRequest menghasilkan ErrDelegateSelf jika delegateID sama dengan ID pemohon.
- Nilai TraceReturnItems bernilai 'LV-027' dan TraceForwardEmail bernilai 'LV-028'.

```go
var (
	ErrPreparationRequired   = errors.New("persiapan cuti wajib dipilih untuk cuti 5 hari atau lebih")
	ErrReturnedItemsTooLong   = errors.New("daftar inventaris melebihi batas 200 karakter")
	ErrDelegateSelf          = errors.New("surel tidak dapat dialihkan ke diri sendiri")
)

const (
	MaxReturnedItemsLength = 200
	TraceReturnItems       = "LV-027"
	TraceForwardEmail      = "LV-028"
)

// Pada LeaveRequest:
// ReturnedItems string
// DelegateID    string

func NewRequest(employee Employee, start, end time.Time, reason, returnedItems, delegateID string, now time.Time) (LeaveRequest, error) {
	// ... validasi dasar tanggal dan reason ...
	days := int(end.Sub(start).Hours()/24) + 1
	returnedItems = strings.TrimSpace(returnedItems)
	delegateID = strings.TrimSpace(delegateID)
	if days >= 5 && returnedItems == "" && delegateID == "" {
		return LeaveRequest{}, ErrPreparationRequired
	}
	if len([]rune(returnedItems)) > MaxReturnedItemsLength {
		return LeaveRequest{}, ErrReturnedItemsTooLong
	}
	if delegateID != "" && delegateID == employee.ID {
		return LeaveRequest{}, ErrDelegateSelf
	}
	// return LeaveRequest{..., ReturnedItems: returnedItems, DelegateID: delegateID}
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan fungsi Submit pada service application

Tambahkan field ReturnedItems string `json:"returned_items"` dan DelegateID string `json:"delegate_id"` ke struct SubmitInput. Perbarui pemanggilan domain.NewRequest di fungsi Submit untuk menyertakan in.ReturnedItems dan in.DelegateID.

- SubmitInput memiliki field ReturnedItems dan DelegateID yang sesuai dengan format payload JSON.
- Service.Submit mem-parsing dan meneruskan ReturnedItems dan DelegateID ke domain.NewRequest.
- Unit test application service yang memanggil Submit lulus dengan input baru.

```go
type SubmitInput struct {
	StartDate     string `json:"start_date"`
	EndDate       string `json:"end_date"`
	Reason        string `json:"reason"`
	ReturnedItems string `json:"returned_items"`
	DelegateID    string `json:"delegate_id"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.ReturnedItems, in.DelegateID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · fail

Tambahkan mapping error domain persiapan cuti ke HTTP problem response

Perbarui fungsi penanganan error fail() di handler.go untuk memetakan error domain baru (ErrPreparationRequired, ErrReturnedItemsTooLong, ErrDelegateSelf) ke HTTP status 400 Bad Request dengan kode error dan pesan yang sesuai.

- Saat Submit mengembalikan ErrPreparationRequired, endpoint POST /api/v1/leave-requests merespons dengan status 400 dan code PREPARATION_REQUIRED.
- Saat Submit mengembalikan ErrReturnedItemsTooLong, respons berstatus 400 dan code RETURNED_ITEMS_TOO_LONG.
- Saat Submit mengembalikan ErrDelegateSelf, respons berstatus 400 dan code DELEGATE_SELF.

```go
switch {
case errors.Is(err, domain.ErrPreparationRequired):
	respond(w, http.StatusBadRequest, problem{"PREPARATION_REQUIRED", "Persiapan cuti wajib dipilih untuk cuti 5 hari atau lebih."})
case errors.Is(err, domain.ErrReturnedItemsTooLong):
	respond(w, http.StatusBadRequest, problem{"RETURNED_ITEMS_TOO_LONG", "Daftar inventaris maksimal 200 karakter."})
case errors.Is(err, domain.ErrDelegateSelf):
	respond(w, http.StatusBadRequest, problem{"DELEGATE_SELF", "Surel tidak dapat dialihkan ke diri sendiri."})
// ... default error handling yang sudah ada ...
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui tipe data LeaveRequestInput dan LeaveRequest pada client API

Tambahkan field opsional returned_items?: string dan delegate_id?: string ke tipe LeaveRequestInput serta field returned_items dan delegate_id pada antarmuka LeaveRequest di frontend/lib/api.ts.

- LeaveRequestInput menerima returned_items dan delegate_id sebagai string opsional.
- LeaveRequest menyertakan returned_items dan delegate_id.
- submitLeaveRequest mengirimkan returned_items dan delegate_id dalam payload JSON jika disediakan.

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  returned_items?: string;
  delegate_id?: string;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
  returned_items?: string;
  delegate_id?: string;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveRequestForm

Perbarui komponen LeaveWorkspace untuk meneruskan prop `employees` ke `LeaveRequestForm` agar form pengajuan cuti dapat menampilkan daftar karyawan untuk pengalihan surel (LV-028).

- Komponen LeaveRequestForm menerima prop employees yang berisi daftar karyawan dari LeaveWorkspace.

```tsx
<LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan pemilihan persiapan cuti 5 hari atau lebih pada form pengajuan cuti

Perbarui LeaveRequestForm untuk menghitung durasi hari cuti inklusif (kedua ujung tanggal dihitung). Jika durasi >= 5 hari (GW-LV-BERANGKAT), tampilkan bagian persiapan cuti (GW-LV-PERSIAPAN-SPLIT / JOIN). Tambahkan field teks untuk pengembalian barang inventaris (LV-027, maxLength 200) dan pilihan dropdown karyawan delegasi (LV-028, mengecualikan actorId). Validasi sebelum submit bahwa minimal satu persiapan dipilih jika cuti >= 5 hari. Sertakan returned_items dan delegate_id pada payload submitLeaveRequest.

- Bagian persiapan cuti hanya muncul jika durasi cuti dihitung 5 hari atau lebih.
- Input inventaris membatasi teks maksimal 200 karakter.
- Dropdown pengalihan surel menampilkan karyawan selain pemohon (actorId).
- Pengajuan cuti >= 5 hari ditolak jika kedua persiapan kosong.
- Data returned_items dan delegate_id terkirim dalam payload API submitLeaveRequest.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees?: Employee[];
  onSubmitted: (created: LeaveRequest) => void;
}

// di dalam LeaveRequestForm:
const [returnedItems, setReturnedItems] = useState("");
const [delegateId, setDelegateId] = useState("");

const days = startDate && endDate && endDate >= startDate
  ? Math.floor((new Date(endDate).getTime() - new Date(startDate).getTime()) / 86400000) + 1
  : 0;

// dalam submit:
if (days >= 5 && !returnedItems.trim() && !delegateId) {
  setError("Pilih minimal satu persiapan cuti (kembalikan inventaris atau alihkan surel).");
  return;
}
const created = await submitLeaveRequest(actorId, {
  start_date: startDate,
  end_date: endDate,
  reason,
  returned_items: returnedItems.trim() || undefined,
  delegate_id: delegateId || undefined,
});
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tampilkan informasi persiapan cuti pada item review manajer

Perbarui ReviewItem pada LeaveReviewPanel untuk menampilkan informasi barang inventaris yang dikembalikan (returned_items) dan pengalihan surel (delegate_id atau nama delegasi) jika data tersebut ada pada LeaveRequest.

- Barang inventaris dan informasi delegasi surel tampil pada item review jika ada pada permintaan cuti.

```tsx
<div className="leave-review__details">
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p>{request.reason}</p>
  {request.returned_items && (
    <p className="leave-preparation"><strong>Inventaris:</strong> {request.returned_items}</p>
  )}
  {request.delegate_id && (
    <p className="leave-preparation"><strong>Alihkan surel ke:</strong> {request.delegate_id}</p>
  )}
</div>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk blok persiapan cuti

Tambahkan class CSS `.leave-preparation-section`, `.leave-preparation-hint`, dan `.leave-preparation` untuk memberi tata letak, padding, pembatas, dan gaya visual pada form persiapan cuti (LV-027 & LV-028) serta detail review.

- Elemen dengan class .leave-preparation-section terisolasi secara visual dengan background var(--color-page) dan border.
- Petunjuk persiapan cuti tampak jelas dengan ukuran font 0.8125rem.

```css
.leave-preparation-section {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-preparation-hint {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin: 0;
}

.leave-preparation {
  font-size: 0.875rem;
  margin-top: 4px;
  color: var(--color-ink);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui pemanggilan NewRequest dan tambahkan pengujian validasi persiapan cuti

Perbarui seluruh pemanggilan `NewRequest` di file tes domain agar menerima argumen tambahan `returnedItems` dan `delegateID`. Tambahkan kasus uji tabel pada `TestNewRequestRejectsBadInput` untuk: (1) cuti 5 hari atau lebih tanpa persiapan (`ErrPreparationRequired`), (2) pengembalian inventaris melebihi 200 karakter (`ErrReturnedItemsTooLong`), dan (3) delegasi surel ke ID pemohon sendiri (`ErrDelegateSelf`). Tambahkan juga pengujian unit positif untuk memastikan pengajuan cuti >= 5 hari berhasil saat salah satu atau kedua opsi persiapan diisi.

- `go test ./backend/internal/leave/domain/...` lolos tanpa kompilasi error.
- Kasus cuti < 5 hari tanpa persiapan tetap valid.
- Kasus cuti >= 5 hari tanpa returned_items dan delegate_id menghasilkan `ErrPreparationRequired`.
- Kasus returned_items > 200 karakter menghasilkan `ErrReturnedItemsTooLong`.
- Kasus delegate_id sama dengan pemohon menghasilkan `ErrDelegateSelf`.

```go
cases := []struct {
	name       string
	start, end time.Time
	reason     string
	returned   string
	delegate   string
	want       error
}{
	{"end before start", day(19), day(17), "x", "", "", ErrInvalidDates},
	{"5 days without prep", day(10), day(14), "x", "", "", ErrPreparationRequired},
	{"items too long", day(10), day(14), "x", strings.Repeat("a", 201), "", ErrReturnedItemsTooLong},
	{"delegate self", day(10), day(14), "x", "", rina.ID, ErrDelegateSelf},
}
for _, c := range cases {
	t.Run(c.name, func(t *testing.T) {
		if _, err := NewRequest(rina, c.start, c.end, c.reason, c.returned, c.delegate, now); !errors.Is(err, c.want) {
			t.Fatalf("want %v, got %v", c.want, err)
		}
	})
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui pemanggilan SubmitInput dan verifikasi penyimpanan field persiapan cuti

Perbarui variabel `input` dan tambahkan pengujian skenario pengajuan cuti 5 hari atau lebih pada service. Pastikan nilai `ReturnedItems` dan `DelegateID` diteruskan dan disimpan dengan benar pada `domain.LeaveRequest` yang dihasilkan.

- `go test ./backend/internal/leave/application/...` berhasil lolos.
- Submit dengan durasi 5 hari dan pengisian inventaris/delegasi berhasil tersimpan dan mengembalikan nilai yang sesuai.

```go
func TestSubmitStoresPreparationForLongLeave(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:     "2026-11-10",
		EndDate:       "2026-11-14",
		Reason:        "Liburan panjang",
		ReturnedItems: "Laptop Lenovo",
		DelegateID:    "e-dimas",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 5 || got.ReturnedItems != "Laptop Lenovo" || got.DelegateID != "e-dimas" {
		t.Fatalf("unexpected request fields: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Tambahkan pengujian penanganan error HTTP untuk validasi persiapan cuti

Tambahkan unit test `TestSubmitRejectsMissingPreparation` pada `handler_test.go` untuk memverifikasi bahwa pengajuan cuti >= 5 hari tanpa persiapan mengembalikan HTTP status 400 Bad Request dengan code `PREPARATION_REQUIRED`, inventaris terlalu panjang mengembalikan `RETURNED_ITEMS_TOO_LONG`, dan delegasi ke diri sendiri mengembalikan `DELEGATE_SELF`.

- `go test ./backend/internal/leave/adapter/http/...` berhasil lolos.
- Mengirim payload cuti 5 hari tanpa `returned_items` dan `delegate_id` menghasilkan status 400 dan code `PREPARATION_REQUIRED`.

```go
func TestSubmitRejectsMissingPreparation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-10","endDate":"2026-11-14","reason":"Libur panjang"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusBadRequest || body["code"] != "PREPARATION_REQUIRED" {
		t.Fatalf("want 400 PREPARATION_REQUIRED, got %d %v", code, body)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui pemanggilan NewRequest dan pengujian persistensi returned_items serta delegate_id

Perbarui pemanggilan `domain.NewRequest` di `TestCreateDecideAndTrace` agar menyertakan parameter `returnedItems` dan `delegateID`. Tambahkan pengujian integrasi database untuk memastikan `returned_items` dan `delegate_id` disimpan ke tabel `leave_requests` dan berhasil dibaca kembali oleh `store.Request`.

- `go test ./backend/internal/leave/adapter/postgres/...` lolos saat dijalankan dengan basis data pengujian.
- Data `returned_items` dan `delegate_id` tersimpan dan terbaca sesuai ekspektasi.

```go
	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Acara keluarga", "Laptop kantor", "e-dimas", now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil || created.ID == "" {
		t.Fatalf("create: %v %+v", err, created)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.ReturnedItems != "Laptop kantor" || loaded.DelegateID != "e-dimas" {
		t.Fatalf("load returned items / delegate: want 'Laptop kantor' and 'e-dimas', got %+v", loaded)
	}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Uji perilaku pemilihan persiapan cuti pada LeaveRequestForm

Tambahkan pengujian komponen `LeaveRequestForm` saat durasi pengajuan cuti 5 hari atau lebih: (1) pastikan input inventaris dan pilihan alihkan surel muncul, (2) pastikan submit dicegah dengan pesan peringatan jika durasi >= 5 hari dan tidak ada satupun persiapan yang diisi, dan (3) pastikan `submitLeaveRequest` dipanggil dengan menyertakan `returned_items` dan `delegate_id` yang dipilih.

- Vitest suite untuk `leave-request-form.test.tsx` lolos.
- Form menolak pengajuan jika hari >= 5 dan persiapan belum dipilih.
- Input persiapan dikirim dalam payload `submitLeaveRequest`.

```tsx
it("requires preparation when leave is 5 days or more", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  ];
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-10");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-14");
  await user.type(screen.getByLabelText("Alasan"), "Liburan");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu persiapan cuti");
  expect(submit).not.toHaveBeenCalled();

  await user.type(screen.getByLabelText(/inventaris/i), "Laptop kantor");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    returned_items: "Laptop kantor",
  }));
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Uji penayangan informasi persiapan cuti pada LeaveReviewPanel

Tambahkan pengujian pada `leave-review-panel.test.tsx` untuk memverifikasi bahwa detail barang inventaris yang dikembalikan (`returned_items`) dan penerima delegasi surel (`delegate_id`) ditampilkan pada item ulasan manajer bila tersedia.

- Vitest suite untuk `leave-review-panel.test.tsx` lolos.
- Teks barang inventaris dan penerima delegasi surel muncul dalam DOM pada panel ulasan manajer.

```tsx
it("displays leave preparation details if present", () => {
  const reqWithPrep: api.LeaveRequest = {
    ...base,
    days: 5,
    returned_items: "Monitor & Laptop",
    delegate_id: "e-dimas",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[reqWithPrep]} onDecided={vi.fn()} />);

  expect(screen.getByText(/Monitor & Laptop/)).toBeInTheDocument();
  expect(screen.getByText(/e-dimas/)).toBeInTheDocument();
});
```

## Risiko

- Apakah persiapan cuti (LV-027 dan LV-028) harus diisi saat pengajuan awal (Create) atau merupakan tahap terpisah setelah cuti disetujui/diajukan? Pada BPMN diletakkan sebelum join, diasumsikan sebagai bagian dari alur pengajuan.
- BPMN menyatakan 'Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu'. Apakah validasi jika cuti >= 5 hari maka salah satu/keduanya wajib diisi ditegakkan di database constraint atau di usecase level?
- Apakah delegate_id harus diverifikasi keberadaannya dan keaktifannya sebagai karyawan lain di database saat submit, atau cukup mengandalkan foreign key check di PostgreSQL?
- Apakah nama karyawan delegasi perlu ditampilkan alih-alih ID karyawan pada panel peninjauan cuti (ReviewItem)? Jika ya, ReviewItem memerlukan akses ke peta nama karyawan.
- Apakah nama karyawan delegasi (bukan hanya ID karyawan) perlu di-resolve di backend sebelum dikembalikan ke panel review manajer atau cukup ID saja dari leave_requests?
