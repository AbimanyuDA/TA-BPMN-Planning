# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_delegate_reviews.up.sql

Buat migrasi untuk mendukung peninjau pengganti dan peran HRD

Perbarui batasan peran (role CHECK constraint) pada tabel `employees` agar mencakup peran `'hrd'` (sesuai penambahan Lane HRD / tugas LV-033). Tambahkan kolom pada `leave_requests` untuk menandai atasan berhalangan (`manager_unavailable` BOOLEAN NOT NULL DEFAULT FALSE), atasan pengganti (`substitute_manager_id` TEXT REFERENCES employees(id)), dan flag apakah meminta peninjauan HRD (`requires_hr_review` BOOLEAN NOT NULL DEFAULT FALSE). Buat tabel `leave_substitute_reviews` untuk menyimpan status peninjauan individual (oleh atasan pengganti dan/atau HRD) lengkap dengan keputusan dan catatan, guna mengakomodasi inclusive gateway GW-LV-WAKIL-JOIN dan aturan NOTE-GW-LV-DECISION.

- Migrasi 000003_delegate_reviews.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom role pada tabel employees menerima nilai 'hrd'.
- Tabel leave_substitute_reviews terbentuk dengan foreign key dan check constraints yang sesuai.
- leave_requests berhasil menyimpan flag manager_unavailable, substitute_manager_id, dan requires_hr_review.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN manager_unavailable BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN requires_hr_review BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_substitute_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    reviewer_id TEXT NOT NULL REFERENCES employees (id),
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('substitute_manager', 'hrd')),
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    review_note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ,
    UNIQUE (request_id, reviewer_role)
);
```

## S2 [db] CREATE backend/migrations/000003_delegate_reviews.down.sql

Buat migrasi rollback untuk peninjau pengganti dan peran HRD

Sediakan script rollback untuk menghapus tabel `leave_substitute_reviews`, menghapus kolom baru dari `leave_requests`, serta mengembalikan batasan peran `employees_role_check` ke `('employee', 'manager')`.

- Migrasi 000003_delegate_reviews.down.sql dapat dieksekusi tanpa error dan mengembalikan skema seperti pada migrasi 000002.

```sql
DROP TABLE IF EXISTS leave_substitute_reviews;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS requires_hr_review,
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS manager_unavailable;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui Store.Create dan query pemetaan untuk menyimpan peninjau pengganti

Perbarui `const selectRequest` dan fungsi `Create` pada `Store` agar mengikutsertakan kolom baru (`manager_unavailable`, `substitute_manager_id`, `requires_hr_review`). Jika `manager_unavailable` aktif, lakukan insert baris ke `leave_substitute_reviews` untuk setiap peninjau pengganti yang dipilih (atasan pengganti dan/atau HRD) dengan status awal `PENDING` di dalam satu transaksi pgx.

- Fungsi Create menyimpan kolom manager_unavailable, substitute_manager_id, dan requires_hr_review ke database.
- Data permintaan cuti yang berhasil disimpan dapat dibaca kembali dengan nilai flag pengganti yang sesuai.

```go
// In store.go: update selectRequest and Create
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.manager_unavailable, COALESCE(r.substitute_manager_id, ''), r.requires_hr_review
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Inside Create:
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, manager_unavailable, substitute_manager_id, requires_hr_review)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''), $10)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
	req.ManagerUnavailable, req.SubstituteManagerID, req.RequiresHRReview,
).Scan(&created.ID); err != nil {
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain model dan validasi pengajuan untuk peninjau pengganti

Perbarui entitas domain `LeaveRequest` dengan menambahkan field `ManagerUnavailable` (bool), `SubstituteManagerID` (string), dan `RequiresHRReview` (bool). Tambahkan peran baru `RoleHRD = "hrd"` pada daftar role. Tambahkan konstanta error domain seperti `ErrSubstituteReviewerRequired` (bila atasan berhalangan namun tidak memilih atasan pengganti maupun HRD). Perbarui fungsi konstruktor `NewRequest` (atau sediakan parameter konfigurasi peninjau pengganti) untuk memvalidasi: jika `managerUnavailable` bernilai true, maka setidaknya salah satu dari `substituteManagerID` tidak kosong atau `requiresHRReview` true; pastikan pula `substituteManagerID` tidak sama dengan ID karyawan pemohon (sesuai NOTE-LV-002 bahwa pemohon tidak boleh meninjau permintaannya sendiri).

- Domain `LeaveRequest` memuat field `ManagerUnavailable`, `SubstituteManagerID`, dan `RequiresHRReview`.
- `RoleHRD` terdefinisi dan valid.
- Mengembalikan `ErrSubstituteReviewerRequired` jika `ManagerUnavailable` bernilai true namun tidak ada atasan pengganti dan tidak memilih HRD.
- Mengembalikan `ErrSelfReview` jika `SubstituteManagerID` sama dengan ID pemohon cuti.

```go
const (
	RoleHRD = "hrd"
)

var (
	ErrSubstituteReviewerRequired = errors.New("at least one substitute reviewer must be selected")
	ErrSelfReview = errors.New("substitute manager cannot be the applicant")
)

type SubstituteOptions struct {
	ManagerUnavailable  bool
	SubstituteManagerID string
	RequiresHRReview    bool
}

func NewRequestWithSubstitutes(employee Employee, start, end time.Time, reason string, opts SubstituteOptions, now time.Time) (LeaveRequest, error) {
	req, err := NewRequest(employee, start, end, reason, now)
	if err != nil {
		return LeaveRequest{}, err
	}
	if opts.ManagerUnavailable {
		if opts.SubstituteManagerID == "" && !opts.RequiresHRReview {
			return LeaveRequest{}, ErrSubstituteReviewerRequired
		}
		if opts.SubstituteManagerID != "" && opts.SubstituteManagerID == employee.ID {
			return LeaveRequest{}, ErrSelfReview
		}
		req.ManagerUnavailable = true
		req.SubstituteManagerID = opts.SubstituteManagerID
		req.RequiresHRReview = opts.RequiresHRReview
	}
	return req, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui application SubmitInput dan logika Review untuk delegasi

Perbarui `SubmitInput` pada `application/service.go` dengan field `ManagerUnavailable bool`, `SubstituteManagerID string`, dan `RequiresHRReview bool`. Modifikasi pemanggilan di dalam fungsi `Service.Submit` agar memanggil pembentukan permintaan cuti dengan opsi peninjau pengganti (`NewRequestWithSubstitutes`). Selain itu, perbarui `Service.Review` untuk memeriksa apakah peninjau adalah atasan pengganti yang ditugaskan atau pengguna dengan peran `RoleHRD` ketika `ManagerUnavailable` aktif, serta mengintegrasikan status peninjauan individual sesuai aturan NOTE-GW-LV-DECISION (cuti disetujui hanya jika semua peninjau yang ditugaskan menyetujui, dan ditolak jika salah satu menolak).

- `SubmitInput` dapat mendeserialisasi field `manager_unavailable`, `substitute_manager_id`, dan `requires_hr_review`.
- Permintaan cuti tersimpan dengan peninjau pengganti dan review pending di database.
- Review oleh HRD (LV-033) dan atasan pengganti (LV-032) tervalidasi dengan benar sesuai hak aksesnya.

```go
type SubmitInput struct {
	StartDate           string `json:"start_date"`
	EndDate             string `json:"end_date"`
	Reason              string `json:"reason"`
	ManagerUnavailable  bool   `json:"manager_unavailable"`
	SubstituteManagerID string `json:"substitute_manager_id"`
	RequiresHRReview    bool   `json:"requires_hr_review"`
}

// In Submit:
opts := domain.SubstituteOptions{
	ManagerUnavailable:  in.ManagerUnavailable,
	SubstituteManagerID: in.SubstituteManagerID,
	RequiresHRReview:    in.RequiresHRReview,
}
req, err := domain.NewRequestWithSubstitutes(actor, start, end, in.Reason, opts, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
```

## S6 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui antarmuka TypeScript LeaveRequestInput dan LeaveRequest untuk peninjau pengganti

Perbarui type `LeaveRequestInput` pada frontend API client dengan field opsional `manager_unavailable?: boolean`, `substitute_manager_id?: string`, dan `requires_hr_review?: boolean`. Perbarui interface `LeaveRequest` agar mencakup `manager_unavailable: boolean`, `substitute_manager_id?: string`, dan `requires_hr_review: boolean`. Pastikan `submitLeaveRequest` mengirimkan field-field tersebut ke endpoint POST `/leave-requests`.

- `LeaveRequestInput` memiliki field `manager_unavailable`, `substitute_manager_id`, dan `requires_hr_review`.
- `LeaveRequest` merefleksikan metadata peninjau delegasi.
- `submitLeaveRequest` mengirimkan payload yang sesuai tanpa type error.

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  manager_unavailable?: boolean;
  substitute_manager_id?: string;
  requires_hr_review?: boolean;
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
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
  manager_unavailable: boolean;
  substitute_manager_id?: string;
  requires_hr_review: boolean;
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti untuk mendukung pilihan atasan berhalangan dan peninjau pengganti

Perbarui komponen `LeaveRequestForm` agar menerima prop daftar karyawan (`employees: Employee[]`). Tambahkan opsi input checkbox 'Atasan berhalangan' (`manager_unavailable`). Jika dicentang, tampilkan pilihan peninjau pengganti: dropdown memilih atasan pengganti (dari daftar karyawan ber-role 'manager' dan bukan pemohon itu sendiri) dan checkbox 'Tinjau oleh HRD' (`requires_hr_review`). Tambahkan validasi sisi klien: bila atasan berhalangan dipilih, minimal salah satu peninjau pengganti (atasan pengganti atau HRD) harus dipilih sesuai aturan BPMN GW-LV-WAKIL-SPLIT. Kirimkan nilai `manager_unavailable`, `substitute_manager_id`, dan `requires_hr_review` saat memanggil `submitLeaveRequest`.

- Checkbox 'Atasan berhalangan' tersedia pada formulir pengajuan cuti.
- Saat checkbox 'Atasan berhalangan' dicentang, input pemilihan atasan pengganti dan checkbox HRD muncul.
- Daftar atasan pengganti tidak memuat nama pemohon (actorId).
- Form menolak pengiriman dan menampilkan pesan kesalahan jika atasan berhalangan dicentang namun tidak ada atasan pengganti maupun HRD yang dipilih.
- Payload yang dikirimkan ke `submitLeaveRequest` menyertakan `manager_unavailable`, `substitute_manager_id`, dan `requires_hr_review`.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (created: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, employees, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [managerUnavailable, setManagerUnavailable] = useState(false);
  const [substituteManagerId, setSubstituteManagerId] = useState("");
  const [requiresHRReview, setRequiresHRReview] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const managerOptions = employees.filter((e) => e.role === "manager" && e.id !== actorId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (managerUnavailable && !substituteManagerId && !requiresHRReview) {
      setError("Pilih paling sedikit satu peninjau pengganti (atasan pengganti atau HRD).");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        start_date: startDate,
        end_date: endDate,
        reason,
        manager_unavailable: managerUnavailable,
        substitute_manager_id: managerUnavailable ? substituteManagerId : undefined,
        requires_hr_review: managerUnavailable ? requiresHRReview : false,
      });
      // reset form...
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui alur kerja workspace cuti untuk peninjau pengganti dan peran HRD

Perbarui `LeaveWorkspace` agar meneruskan prop `employees` ke `LeaveRequestForm`. Sesuaikan kondisi pemeriksaan peninjau: pengguna yang memiliki wewenang meninjau permintaan kini mencakup peran 'manager' (baik atasan langsung maupun atasan pengganti LV-032) dan pengguna dengan peran 'hrd' (LV-033). Berikan penanda peran baru 'HRD' pada selector 'Masuk sebagai' jika ada karyawan ber-role 'hrd'. Filter permintaan pada panel peninjauan sesuai peran aktif.

- Prop `employees` diteruskan ke `LeaveRequestForm`.
- Pengguna dengan peran HRD dapat melihat panel review cuti (`LeaveReviewPanel`).
- Panel review menyaring permintaan cuti yang relevan bagi atasan pengganti dan HRD.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const isManager = actor?.role === "manager";
  const isHR = actor?.role === "hrd";
  const canReview = isManager || isHR;

  return (
    <main className="leave-page">
      {/* header and selector */}
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
        <div className="leave-stack">
          {canReview && (
            <LeaveReviewPanel
              actorId={actorId}
              actorRole={actor?.role}
              requests={requests}
              onDecided={reload}
            />
          )}
          <LeaveList title="Permintaan saya" requests={myRequests} showEmployee={false} />
          {canReview && (
            <LeaveList title="Semua permintaan cuti" requests={requests} showEmployee={true} />
          )}
        </div>
      </div>
    </main>
  );
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Dukung penyaringan tugas peninjauan untuk atasan pengganti dan HRD

Perbarui `LeaveReviewPanelProps` dengan menambahkan prop opsional `actorRole?: string`. Sesuaikan filter item peninjauan (`waiting`): sertakan permintaan yang statusnya `SUBMITTED`, bukan diajukan oleh pemohon sendiri, dan memenuhi kriteria: jika `manager_unavailable` tidak aktif maka peninjau adalah manajer normal; jika `manager_unavailable` aktif maka tampilkan jika `actorRole === 'hrd'` (dan `request.requires_hr_review` bernilai true) atau `request.substitute_manager_id === actorId`. Pada `ReviewItem`, tampilkan label informasi delegasi jika pengajuan ditugaskan ke peninjau pengganti/HRD.

- HRD hanya melihat pengajuan dengan `requires_hr_review` true saat atasan berhalangan.
- Atasan pengganti hanya melihat pengajuan dengan `substitute_manager_id` yang sesuai dengan ID-nya.
- Pemohon tidak dapat meninjau pengajuannya sendiri sekalipun terdaftar sebagai atasan.

```tsx
interface LeaveReviewPanelProps {
  actorId: string;
  actorRole?: string;
  requests: LeaveRequest[];
  onDecided: (request: LeaveRequest) => void;
}

export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employee_id === actorId) return false;
    if (r.manager_unavailable) {
      const isAssignedSub = r.substitute_manager_id === actorId;
      const isTargetHR = actorRole === "hrd" && r.requires_hr_review;
      return isAssignedSub || isTargetHR;
    }
    return actorRole === "manager";
  });

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk opsi peninjau pengganti dan checkbox delegasi pada formulir

Tambahkan class CSS pendukung formulir cuti pada `leave.css`, yaitu `.leave-form__checkbox-group`, `.leave-form__substitute-section`, dan badge status delegasi `.leave-badge--substitute`. Pastikan tata letak checkbox rapi berjejer vertikal dengan indentasi dan spasi serasi dengan tema UI formulir saat ini.

- Checkbox peninjau pengganti ditampilkan rapi dengan alignment vertikal center.
- Container `.leave-form__substitute-section` memiliki batas tepi dashed dan latar belakang kontras halus.
- Tampilan form responsif dan tidak merusak layout grid formulir cuti yang ada.

```css
.leave-form__checkbox-group {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-form__checkbox-group input[type="checkbox"] {
  width: auto;
  margin: 0;
  cursor: pointer;
}

.leave-form__substitute-section {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  margin-top: 4px;
}

.leave-badge--substitute {
  display: inline-block;
  font-size: 0.75rem;
  color: var(--color-accent);
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: 4px;
  padding: 1px 6px;
  margin-left: 6px;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithSubstitutes

Uji validasi domain pengajuan cuti dengan peninjau pengganti

Tambahkan unit test untuk `NewRequestWithSubstitutes` yang memverifikasi skenario atasan berhalangan: berhasil mengajukan bila memilih atasan pengganti, HRD, atau keduanya; gagal dengan `ErrSubstituteReviewerRequired` bila `ManagerUnavailable` true namun tidak memilih keduanya; dan gagal dengan `ErrSelfReview` jika `SubstituteManagerID` sama dengan ID pemohon.

- Pengajuan dengan ManagerUnavailable = true tanpa peninjau pengganti maupun HRD menghasilkan error ErrSubstituteReviewerRequired.
- Pengajuan dengan SubstituteManagerID sama dengan ID pemohon menghasilkan error ErrSelfReview.
- Pengajuan yang valid dengan salah satu atau kedua opsi peninjau pengganti berhasil dibuat tanpa error.

```go
func TestNewRequestWithSubstitutes(t *testing.T) {
	cases := []struct {
		name string
		opts SubstituteOptions
		want error
	}{
		{"missing both", SubstituteOptions{ManagerUnavailable: true}, ErrSubstituteReviewerRequired},
		{"self review", SubstituteOptions{ManagerUnavailable: true, SubstituteManagerID: rina.ID}, ErrSelfReview},
		{"substitute manager only", SubstituteOptions{ManagerUnavailable: true, SubstituteManagerID: budi.ID}, nil},
		{"hr only", SubstituteOptions{ManagerUnavailable: true, RequiresHRReview: true}, nil},
		{"both reviewers", SubstituteOptions{ManagerUnavailable: true, SubstituteManagerID: budi.ID, RequiresHRReview: true}, nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequestWithSubstitutes(rina, day(17), day(19), "Acara keluarga", c.opts, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitWithSubstitutes

Uji pengajuan dan peninjauan cuti dengan atasan pengganti dan HRD pada Application Service

Tambahkan unit test pada service_test.go untuk menguji fungsi Submit dengan parameter `ManagerUnavailable`, `SubstituteManagerID`, dan `RequiresHRReview`. Tambahkan juga test untuk memverifikasi bahwa atasan pengganti dan pengguna HRD dapat meninjau permintaan sesuai hak aksesnya, serta keputusan multi-reviewer mematuhi aturan persetujuan (NOTE-GW-LV-DECISION).

- Submit dengan opsi delegasi berhasil mengembalikan domain.LeaveRequest dengan field ManagerUnavailable, SubstituteManagerID, dan RequiresHRReview yang sesuai.
- Log event store mencatat trace pengajuan dengan benar.

```go
func TestSubmitWithSubstitutes(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	in := SubmitInput{
		StartDate:           "2026-11-17",
		EndDate:             "2026-11-19",
		Reason:              "Acara keluarga",
		ManagerUnavailable:  true,
		SubstituteManagerID: "e-budi",
		RequiresHRReview:    true,
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.ManagerUnavailable || got.SubstituteManagerID != "e-budi" || !got.RequiresHRReview {
		t.Fatalf("substitute options not stored: %+v", got)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitWithDelegateOptions

Uji endpoint HTTP pengajuan cuti dengan opsi peninjau delegasi

Perbarui handler_test.go dengan menambahkan skenario POST /api/v1/leave-requests yang mengirimkan payload JSON berisi field `manager_unavailable`, `substitute_manager_id`, dan `requires_hr_review`, serta memverifikasi respons status HTTP 201 Created dan data kembalian.

- Request POST /api/v1/leave-requests dengan data delegasi menghasilkan status code 201.
- Payload response 'data' mencerminkan nilai manager_unavailable, substitute_manager_id, dan requires_hr_review.

```go
func TestSubmitWithDelegateOptions(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Acara","manager_unavailable":true,"substitute_manager_id":"e-budi","requires_hr_review":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["manager_unavailable"] != true || data["substitute_manager_id"] != "e-budi" || data["requires_hr_review"] != true {
		t.Fatalf("unexpected response data: %v", data)
	}
}
```

## S14 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · describe LeaveRequestForm

Uji komponen LeaveRequestForm untuk pemilihan atasan berhalangan dan peninjau pengganti

Perbarui pengujian LeaveRequestForm untuk memverifikasi interaksi form delegasi: mengaktifkan checkbox 'Atasan berhalangan' memunculkan opsi peninjau pengganti, menampilkan pesan error bila tidak ada peninjau yang dipilih, serta memanggil `submitLeaveRequest` dengan payload delegasi yang benar saat salah satu atau kedua opsi dipilih.

- Form menampilkan pesan error bila checkbox atasan berhalangan aktif namun tidak ada peninjau yang dipilih.
- Pemanggilan API submitLeaveRequest menyertakan manager_unavailable, substitute_manager_id, dan requires_hr_review yang sesuai saat disubmit.

```tsx
it("shows validation error when manager is unavailable but no substitute selected", async () => {
  const user = userEvent.setup();
  const mockEmployees = [{ id: "e-budi", name: "Budi", role: "manager" }];
  render(<LeaveRequestForm actorId="e-rina" employees={mockEmployees} onSubmitted={vi.fn()} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText(/Atasan berhalangan/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih paling sedikit satu peninjau pengganti");
});
```

## S15 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · describe LeaveReviewPanel

Uji penyaringan panel peninjauan untuk atasan pengganti dan HRD

Perbarui unit test LeaveReviewPanel untuk memverifikasi penyaringan daftar permintaan menunggu: peninjau pengganti melihat permintaan yang menugaskan dirinya, dan pengguna dengan `actorRole === 'hrd'` melihat permintaan dengan `requires_hr_review = true`.

- LeaveReviewPanel menampilkan permintaan cuti jika actorId cocok dengan substitute_manager_id.
- LeaveReviewPanel menampilkan permintaan cuti jika actorRole adalah 'hrd' dan requires_hr_review bernilai true.

```tsx
it("displays delegated request to assigned substitute manager and HRD", () => {
  const delegatedReq: api.LeaveRequest = {
    ...base,
    id: "r-sub",
    manager_unavailable: true,
    substitute_manager_id: "e-budi-sub",
    requires_hr_review: true,
  };
  const { rerender } = render(
    <LeaveReviewPanel actorId="e-budi-sub" actorRole="manager" requests={[delegatedReq]} onDecided={vi.fn()} />
  );
  expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();

  rerender(
    <LeaveReviewPanel actorId="e-hrd" actorRole="hrd" requests={[delegatedReq]} onDecided={vi.fn()} />
  );
  expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
});
```

## Risiko

- BPMN menyatakan bahwa HRD dapat meninjau (LV-033), namun belum menentukan bagaimana sistem memilih akun HRD tertentu jika ada lebih dari satu pengguna dengan peran HRD, atau apakah ada pembagian antrean untuk tim HRD.
- Bagaimana urutan atau batas waktu peninjauan jika kedua peninjau (atasan pengganti dan HRD) dipilih secara bersamaan (apakah terdapat SLA khusus sebelum eskalasi otomatis)?
- Apakah atasan utama yang berhalangan tetap diizinkan meninjau jika tiba-tiba hadir kembali sebelum peninjau pengganti mengambil keputusan?
- Apakah saat salah satu peninjau pengganti menolak, status di UI langsung berubah menjadi Ditolak dan menutup kesempatan peninjau lain untuk memutuskan?
- Apakah karyawan pemohon dapat melihat rincian catatan dari masing-masing peninjau pengganti (atasan pengganti dan HRD) secara terpisah di daftar permintaan?
- BPMN mendefinisikan inclusive gateway merge (GW-LV-WAKIL-JOIN) jika kedua peninjau (atasan pengganti dan HRD) dipilih, namun urutan peninjauan atau penanganan parsial (apakah peninjauan dapat dilakukan secara paralel dan kapan status akhir diperbarui) perlu diselaraskan dalam spesifikasi usecase.
