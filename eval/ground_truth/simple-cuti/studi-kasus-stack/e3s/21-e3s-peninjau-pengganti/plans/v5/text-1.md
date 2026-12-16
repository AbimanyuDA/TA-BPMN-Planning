# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_delegate_reviewers.up.sql

Migrasi skema database untuk mendukung peninjau pengganti dan peran HRD

Menambahkan peran 'hr' ke tabel employees, menambahkan kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, atasan_pengganti_id pada leave_requests, serta membuat tabel delegate_reviews untuk menampung ulasan dari peninjau yang dipilih (LV-032 dan LV-033) beserta penolakan/persetujuan mereka.

- Migrasi 000003_delegate_reviewers.up.sql dapat dijalankan tanpa error di PostgreSQL.
- Role 'hr' dapat disimpan di tabel employees.
- Leave request dapat menyimpan flag delegate dan tabel delegate_reviews dapat merekam keputusan multi-peninjau.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN is_manager_unavailable BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN delegate_manager_id TEXT REFERENCES employees(id),
    ADD COLUMN require_delegate_manager BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN require_hr BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE delegate_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('manager', 'hr')),
    reviewer_id TEXT REFERENCES employees(id),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    review_note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ,
    UNIQUE(request_id, reviewer_role)
);
```

## S2 [db] CREATE backend/migrations/000003_delegate_reviewers.down.sql

Migrasi rollback untuk skema peninjau pengganti

Menghapus tabel delegate_reviews, kolom delegasi pada leave_requests, dan mengembalikan batasan peran employee ke 'employee' dan 'manager'.

- Migrasi 000003_delegate_reviewers.down.sql berhasil membatalkan perubahan migrasi up tanpa sisa objek yang rusak.

```sql
DROP TABLE IF EXISTS delegate_reviews;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS require_hr,
    DROP COLUMN IF EXISTS require_delegate_manager,
    DROP COLUMN IF EXISTS delegate_manager_id,
    DROP COLUMN IF EXISTS is_manager_unavailable;
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui Store.Create dan query baca untuk mendukung alur peninjau pengganti

Memperbarui Store.Create pada backend/internal/leave/adapter/postgres/store.go untuk menyimpan status peninjau pengganti (is_manager_unavailable, require_delegate_manager, require_hr, delegate_manager_id) serta membuat entri baris di tabel delegate_reviews dalam transaksi yang sama jika atasan berhalangan.

- Store.Create berhasil memasukkan rekaman leave_requests beserta data delegate_reviews bila atasan berhalangan.
- Transaksi di-rollback jika salah satu query gagal dieksekusi.

```go
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at,
    is_manager_unavailable, delegate_manager_id, require_delegate_manager, require_hr)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
    req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
    req.IsManagerUnavailable, req.DelegateManagerID, req.RequireDelegateManager, req.RequireHR,
).Scan(&created.ID); err != nil {
    return err
}
if req.IsManagerUnavailable {
    if req.RequireDelegateManager {
        if _, err := tx.Exec(ctx, `INSERT INTO delegate_reviews (request_id, reviewer_role, reviewer_id) VALUES ($1, 'manager', $2)`, created.ID, req.DelegateManagerID); err != nil { return err }
    }
    if req.RequireHR {
        if _, err := tx.Exec(ctx, `INSERT INTO delegate_reviews (request_id, reviewer_role) VALUES ($1, 'hr')`, created.ID); err != nil { return err }
    }
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain model dan validasi pengajuan cuti dengan opsi peninjau pengganti

Tambahkan peran RoleHR ('hr') dan perbarui struktur LeaveRequest serta fungsi NewRequest untuk menerima dan memvalidasi konfigurasi atasan berhalangan (isManagerUnavailable, delegateManagerID, requireDelegateManager, requireHR). Validasi aturan BPMN: jika atasan berhalangan, minimal salah satu dari requireDelegateManager atau requireHR harus bernilai true. Jika requireDelegateManager dipilih, delegateManagerID tidak boleh kosong dan tidak boleh sama dengan id karyawan pengaju.

- NewRequest menolak jika isUnavailable=true tetapi reqDelegate dan reqHR bernilai false dengan ErrReviewerRequired.
- NewRequest menolak jika reqDelegate=true namun delegateID kosong atau sama dengan ID pengaju.
- RoleHR ('hr') terdefinisi sebagai nilai Role yang sah di domain.

```go
const RoleHR Role = "hr"

var (
	ErrReviewerRequired = errors.New("at least one delegate reviewer must be selected")
	ErrInvalidDelegate  = errors.New("invalid delegate manager")
)

func NewRequest(employee Employee, start, end time.Time, reason string, isUnavailable bool, delegateID string, reqDelegate, reqHR bool, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrTooLong
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	if isUnavailable {
		if !reqDelegate && !reqHR {
			return LeaveRequest{}, ErrReviewerRequired
		}
		if reqDelegate && (delegateID == "" || delegateID == employee.ID) {
			return LeaveRequest{}, ErrInvalidDelegate
		}
	}
	return LeaveRequest{
		EmployeeID:             employee.ID,
		EmployeeName:           employee.Name,
		StartDate:              start,
		EndDate:                end,
		Days:                   days,
		Reason:                 reason,
		Status:                 StatusSubmitted,
		CreatedAt:              now,
		IsManagerUnavailable:   isUnavailable,
		DelegateManagerID:      delegateID,
		RequireDelegateManager: reqDelegate,
		RequireHR:              reqHR,
	}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui Service.Submit dan Service.Review untuk mengakomodasi alur peninjau pengganti

Perbarui SubmitInput pada backend/internal/leave/application/service.go agar menerima field IsManagerUnavailable, DelegateManagerID, RequireDelegateManager, dan RequireHR, lalu teruskan ke domain.NewRequest. Perbarui Service.Review untuk memvalidasi hak akses peninjau pengganti (LV-032 dan LV-033): jika permintaan memiliki peninjau delegasi, izinkan atasan pengganti atau peran HRD untuk meninjau, serta terapkan aturan NOTE-GW-LV-DECISION bahwa penolakan langsung menolak permintaan sedangkan persetujuan membutuhkan semua peninjau yang dipilih menyetujui.

- Submit berhasil menyimpan data pengajuan dengan status peninjau pengganti yang dipilih.
- Review menolak aktor yang bukan atasan pengganti yang ditunjuk atau bukan HRD ketika is_manager_unavailable bernilai true.
- Keputusan akhir menjadi APPROVED jika semua peninjau yang diwajibkan menyetujui, atau REJECTED jika salah satu menolak.

```go
type SubmitInput struct {
	StartDate              string `json:"start_date"`
	EndDate                string `json:"end_date"`
	Reason                 string `json:"reason"`
	IsManagerUnavailable   bool   `json:"is_manager_unavailable"`
	DelegateManagerID      string `json:"delegate_manager_id"`
	RequireDelegateManager bool   `json:"require_delegate_manager"`
	RequireHR              bool   `json:"require_hr"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.IsManagerUnavailable, in.DelegateManagerID, in.RequireDelegateManager, in.RequireHR, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Perbarui handler HTTP submit dan review untuk meneruskan parameter peninjau pengganti

Perbarui decoding JSON pada handler submit di backend/internal/leave/adapter/http/handler.go agar mengurai input peninjau pengganti dari payload pengajuan. Pastikan penanganan error mengembalikan status HTTP 400 Bad Request jika aturan delegasi gagal divalidasi.

- Request POST /leave-requests dengan field is_manager_unavailable, delegate_manager_id, require_delegate_manager, dan require_hr didecode dengan benar ke application.SubmitInput.
- Response mengembalikan HTTP 201 Created dengan entri leave request yang baru jika valid.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	created, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]any{"data": created})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui tipe data LeaveRequestInput dan client API frontend

Perbarui interface LeaveRequestInput pada frontend/lib/api.ts untuk menyertakan is_manager_unavailable?: boolean, delegate_manager_id?: string, require_delegate_manager?: boolean, dan require_hr?: boolean. Pastikan submitLeaveRequest mengirimkan nilai field-field tersebut ke endpoint backend.

- Tipe LeaveRequestInput mendukung properti peninjau pengganti.
- submitLeaveRequest mengirimkan payload JSON lengkap ke POST /leave-requests.

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  is_manager_unavailable?: boolean;
  delegate_manager_id?: string;
  require_delegate_manager?: boolean;
  require_hr?: boolean;
}

/** LV-001 Ajukan permintaan cuti (dengan opsi peninjau pengganti) */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-form__checkbox

Tambahkan aturan CSS untuk opsi peninjau pengganti pada formulir pengajuan cuti

Menambahkan style kelas helper untuk checkbox peninjau pengganti (.leave-form__checkbox, .leave-form__delegates) agar checkbox dan label inline tertata rapi sesuai desain form dan token CSS yang ada.

- Checkbox peninjau pengganti memiliki layout fleksibel sejajar dengan teks labelnya
- Kontainer opsi delegasi memiliki batas visual terpisah yang rapi di dalam formulir pengajuan

```css
.leave-form__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.leave-form__checkbox input[type="checkbox"] {
  width: auto;
  margin: 0;
}

.leave-form__delegates {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti dengan opsi atasan berhalangan dan peninjau pengganti

Menambahkan state isManagerUnavailable, delegateManagerId, requireDelegateManager, dan requireHR ke komponen LeaveRequestForm. Menerima properti managers: Employee[] untuk menampilkan pilihan atasan pengganti. Mengimplementasikan validasi klien sesuai aturan BPMN (NOTE-GW-LV-HALANGAN, NOTE-GW-LV-WAKIL-SPLIT, NOTE-LV-032): jika atasan berhalangan, minimal salah satu dari requireDelegateManager atau requireHR harus dicentang; jika atasan pengganti dipilih, atasan pengganti wajib dipilih dan tidak boleh diri sendiri. Mengirim payload ke submitLeaveRequest.

- Saat kotak atasan berhalangan dicentang, opsi pilihan atasan pengganti dan HRD muncul
- Formulir menolak pengiriman bila atasan berhalangan dicentang tetapi tidak ada peninjau yang dipilih
- Formulir menolak pengiriman jika opsi atasan pengganti dipilih namun tidak ada manager yang dipilih
- Data terkirim dengan benar ke fungsi submitLeaveRequest

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  managers: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, managers, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [isUnavailable, setIsUnavailable] = useState(false);
  const [reqDelegate, setReqDelegate] = useState(false);
  const [reqHR, setReqHR] = useState(false);
  const [delegateId, setDelegateId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (isUnavailable) {
      if (!reqDelegate && !reqHR) {
        setError("Pilih minimal satu peninjau pengganti (atasan pengganti atau HRD).");
        return;
      }
      if (reqDelegate && !delegateId) {
        setError("Pilih atasan pengganti.");
        return;
      }
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        start_date: startDate,
        end_date: endDate,
        reason,
        is_manager_unavailable: isUnavailable,
        delegate_manager_id: reqDelegate ? delegateId : undefined,
        require_delegate_manager: reqDelegate,
        require_hr: reqHR,
      });
      setStartDate("");
      setEndDate("");
      setReason("");
      setIsUnavailable(false);
      setReqDelegate(false);
      setReqHR(false);
      setDelegateId("");
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
  // ...
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Sesuaikan peran workspace untuk mendukung peninjau HRD dan meneruskan daftar manajer

Memperbarui LeaveWorkspace untuk mengenali peran 'hr' (LV-033) dan 'manager' (LV-002, LV-032). Menghitung flag canReview = actor?.role === 'manager' || actor?.role === 'hr' sehingga pengguna HRD dan manajer menampilkan panel LeaveReviewPanel. Meneruskan daftar manajer (employees.filter(e => e.role === 'manager' && e.id !== actorId)) ke LeaveRequestForm.

- Aktor dengan peran 'hr' dapat melihat panel peninjauan 'Menunggu keputusan Anda'
- Daftar atasan yang diteruskan ke form pengajuan tidak menyertakan aktor yang sedang aktif

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const isManager = actor?.role === "manager";
  const isHR = actor?.role === "hr";
  const canReview = isManager || isHR;
  const availableManagers = employees.filter((e) => e.role === "manager" && e.id !== actorId);

  return (
    <main className="leave-page">
      {/* ... header & actor selector ... */}
      <div className="leave-grid">
        {actor?.role === "employee" && (
          <LeaveRequestForm actorId={actorId} managers={availableManagers} onSubmitted={reload} />
        )}
        {canReview && (
          <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
        )}
        <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employeeId === actorId)} />
      </div>
    </main>
  );
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test NewRequest untuk memvalidasi aturan delegasi peninjau pengganti

Sesuaikan pemanggilan NewRequest pada unit test domain agar menyertakan parameter baru (isUnavailable, delegateID, reqDelegate, reqHR). Tambahkan test cases untuk memverifikasi aturan NOTE-GW-LV-HALANGAN, NOTE-GW-LV-WAKIL-SPLIT, dan NOTE-LV-032: (1) jika isUnavailable = true tetapi !reqDelegate && !reqHR, harus mengembalikan ErrReviewerRequired; (2) jika reqDelegate = true tetapi delegateID kosong atau sama dengan employeeID pengaju, harus mengembalikan ErrInvalidDelegate; (3) skenario valid saat atasan berhalangan dengan delegasi.

- `go test ./backend/internal/leave/domain/...` berhasil dijalankan tanpa error.
- Kasus atasan berhalangan tanpa memilih pengganti menghasilkan `ErrReviewerRequired`.
- Kasus atasan pengganti kosong atau menunjuk diri sendiri menghasilkan `ErrInvalidDelegate`.

```go
func TestNewRequestRejectsBadInput(t *testing.T) {
	cases := []struct {
		name             string
		start, end       time.Time
		reason           string
		isUnavailable    bool
		delegateID       string
		reqDel, reqHR    bool
		want             error
	}{
		{"end before start", day(19), day(17), "x", false, "", false, false, ErrInvalidDates},
		{"longer than the limit", day(1), day(1).AddDate(0, 0, MaxDays), "x", false, "", false, false, ErrTooLong},
		{"blank reason", day(17), day(17), "   ", false, "", false, false, ErrReasonRequired},
		{"unavailable without reviewer", day(17), day(17), "x", true, "", false, false, ErrReviewerRequired},
		{"unavailable with self delegate", day(17), day(17), "x", true, rina.ID, true, false, ErrInvalidDelegate},
		{"unavailable without delegate ID", day(17), day(17), "x", true, "", true, false, ErrInvalidDelegate},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if _, err := NewRequest(rina, c.start, c.end, c.reason, c.isUnavailable, c.delegateID, c.reqDel, c.reqHR, now); !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui unit test Service.Submit untuk skenario atasan berhalangan dan delegasi peninjau

Perbarui pemanggilan Service.Submit pada service_test.go agar mencakup pengujian pengajuan cuti dengan is_manager_unavailable = true, require_delegate_manager = true, dan require_hr = true. Verifikasi bahwa data delegasi tersimpan dengan benar pada domain.LeaveRequest yang dihasilkan.

- `go test ./backend/internal/leave/application/...` lolos pengujian.
- Submit dengan parameter delegasi tervalidasi dan menghasilkan objek `domain.LeaveRequest` dengan atribut delegasi yang sesuai.

```go
func TestSubmitWithUnavailableManager(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:              "2026-11-17",
		EndDate:                "2026-11-19",
		Reason:                 "Acara keluarga",
		IsManagerUnavailable:   true,
		DelegateManagerID:      "e-budi",
		RequireDelegateManager: true,
		RequireHR:              true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsManagerUnavailable || !got.RequireDelegateManager || !got.RequireHR || got.DelegateManagerID != "e-budi" {
		t.Fatalf("unexpected delegate configuration: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want trace %s, got %+v", domain.TraceSubmit, store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui handler HTTP test untuk mendukung payload atasan berhalangan dan delegasi peninjau

Tambahkan test case pada handler_test.go yang memanggil endpoint `POST /api/v1/leave-requests` dengan JSON payload yang memuat `is_manager_unavailable`, `require_delegate_manager`, `require_hr`, dan `delegate_manager_id`. Verifikasi bahwa HTTP status 201 Created dikembalikan dan field delegasi tersimpan.

- `go test ./backend/internal/leave/adapter/http/...` berhasil tanpa kegagalan.
- Pemanggilan endpoint HTTP POST `/api/v1/leave-requests` dengan konfigurasi delegasi valid mengembalikan status 201 dan payload yang sesuai.

```go
func TestSubmitWithDelegatesHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{
		"startDate":"2026-11-17",
		"endDate":"2026-11-19",
		"reason":"Acara",
		"is_manager_unavailable":true,
		"delegate_manager_id":"e-budi",
		"require_delegate_manager":true,
		"require_hr":true
	}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit delegate: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["isManagerUnavailable"] != true {
		t.Fatalf("expected isManagerUnavailable true, got %v", data)
	}
}
```

## S14 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk memvalidasi interaksi input atasan berhalangan dan peninjau pengganti

Perbarui pengujian LeaveRequestForm agar meneruskan properti `managers` dan menguji interaksi elemen delegasi: (1) mencentang checkbox atasan berhalangan menampilkan opsi peninjau; (2) menolak submit jika atasan berhalangan dicentang namun tidak ada peninjau yang dipilih; (3) menolak submit jika atasan pengganti dipilih tanpa memilih atasan dari dropdown; (4) berhasil mengirimkan payload delegasi lengkap ke `submitLeaveRequest`.

- `npm test` atau `vitest run leave-request-form.test.tsx` berhasil.
- Validasi form klien untuk atasan berhalangan teruji dan menampilkan pesan peringatan yang sesuai saat aturan dilanggar.

```tsx
it("validates delegate reviewers when manager is unavailable", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  const managers = [{ id: "e-budi", name: "Budi", role: "manager" as const }];
  render(<LeaveRequestForm actorId="e-rina" managers={managers} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText(/atasan berhalangan/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu peninjau pengganti");
  expect(submit).not.toHaveBeenCalled();

  await user.click(screen.getByLabelText(/atasan pengganti/i));
  await user.selectOptions(screen.getByRole("combobox"), "e-budi");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    is_manager_unavailable: true,
    require_delegate_manager: true,
    delegate_manager_id: "e-budi",
  }));
});
```

## Risiko

- BPMN tidak mendefinisikan mekanisme pemilihan pengguna HR spesifik saat pengajuan (apakah diisi acak, sistem antrean tiket, atau pengguna HR manapun yang login), sehingga di tabel delegate_reviews reviewer_id diset nullable hingga diulas.
- BPMN tidak mendefinisikan batas waktu (timeout) respon bila peninjau pengganti atau HRD tidak memberikan ulasan, sehingga pengajuan cuti berpotensi menggantung dalam status pending.
- BPMN tidak menjelaskan apakah atasan pengganti dan HRD dapat meninjau dalam urutan tertentu atau secara simultan (paralel). Implementasi saat ini mengasumsikan kedua ulasan dapat dilakukan secara independen (paralel/inklusif) sampai keduanya selesai atau salah satu menolak.
