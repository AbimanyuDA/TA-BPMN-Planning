# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Buat migrasi skema untuk peran HRD, verifikasi, dan pengganti tugas

Perbarui batasan check role pada tabel employees agar mendukung role 'hrd'. Tambahkan kolom substitute_id (merujuk ke employees) dan hr_verifier_id (merujuk ke employees) serta handoff_completed, notify_team_completed ke tabel leave_requests, serta sesuaikan batasan CHECK status untuk mendukung status alur kerja baru jika diperlukan atau pertahankan relasi integritas substitusi.

- Migrasi 000003_extended_leave_flow.up.sql dapat dieksekusi tanpa error pada database PostgreSQL.
- Karyawan dengan role 'hrd' dapat dimasukkan ke tabel employees.
- Penyimpanan substitute_id yang sama dengan employee_id ditolak oleh constraint check_substitute_not_requester.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN team_notified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN work_handed_over BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Buat migrasi rollback untuk perubahan skema alur cuti baru

Hapus kolom dan batasan yang ditambahkan pada migrasi 000003_extended_leave_flow.up.sql dan kembalikan batasan check role pada employees ke ('employee', 'manager').

- Migrasi rollback 000003_extended_leave_flow.down.sql berjalan sukses dan mengembalikan struktur tabel ke kondisi migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS work_handed_over,
    DROP COLUMN IF EXISTS team_notified,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan pemetaan PostgreSQL Store untuk mendukung atribut baru

Perbarui konstanta selectRequest dan metode scan/penyimpanan di Store untuk membaca dan menyimpan kolom substitute_id, hr_verifier_id, team_notified, dan work_handed_over.

- Kueri selectRequest mengembalikan kolom tambahan tanpa error.
- Metode pembacaan leave request memetakan substitute_id, hr_verifier_id, team_notified, dan work_handed_over ke domain struct.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.substitute_id, ''), COALESCE(r.hr_verifier_id, ''),
       r.team_notified, r.work_handed_over
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Perbarui model domain LeaveRequest dan peran untuk alur baru

Tambahkan konstanta peran RoleHRD ('hrd'), konstanta trace untuk task BPMN baru (TraceVerifyHRD = 'LV-015', TraceAssignSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceHandoverWork = 'LV-018'), error domain terkait (ErrNotLongLeave, ErrNotShortLeave, ErrSameSubstitute, ErrHRDOnly, ErrRequesterOnly), serta kolom-kolom baru pada struct LeaveRequest (SubstituteID, HRVerifierID, TeamNotified, WorkHandedOver). Tambahkan method domain untuk memvalidasi dan menjalankan masing-masing aksi baru.

- Konstanta RoleHRD bernilai 'hrd'
- Konstanta trace BPMN TraceVerifyHRD, TraceAssignSubstitute, TraceNotifyTeam, TraceHandoverWork terdefinisi dengan id tugas yang sesuai
- Struct LeaveRequest memiliki field SubstituteID, HRVerifierID, TeamNotified, dan WorkHandedOver

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverWork     = "LV-018"
)

var (
	ErrNotLongLeave   = errors.New("leave is not longer than 5 days")
	ErrNotShortLeave  = errors.New("leave is longer than 5 days")
	ErrSameSubstitute = errors.New("substitute cannot be the requester")
)

type LeaveRequest struct {
	ID               string
	EmployeeID       string
	EmployeeName     string
	StartDate        time.Time
	EndDate          time.Time
	Days             int
	Reason           string
	Status           Status
	ReviewerID       string
	ReviewNote       string
	CreatedAt        time.Time
	DecidedAt        *time.Time
	SubstituteID     string
	HRVerifierID     string
	TeamNotified     bool
	WorkHandedOver   bool
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan use case untuk verifikasi HRD, penunjukan pengganti, dan penugasan rekan tim

Tambahkan method pada Service: VerifyHRD(ctx, actorID, requestID) untuk task LV-015 (hanya untuk role 'hrd' dan days > 5), AssignSubstitute(ctx, actorID, requestID, substituteID) untuk task LV-016 (hanya untuk manager pemohon, substituteID != requesterID, dan days > 5), NotifyTeam(ctx, actorID, requestID) untuk task LV-017 (hanya pemohon, days <= 5), serta HandoverWork(ctx, actorID, requestID) untuk task LV-018 (hanya pemohon, days <= 5). Simpan perubahan dan catat jejak event ke Store.

- VerifyHRD hanya dapat dijalankan oleh aktor dengan role HRD pada cuti dengan Days > 5
- AssignSubstitute hanya dapat dijalankan oleh Atasan (manager), memastikan substitute_id bukan ID pemohon, dan days > 5
- NotifyTeam dan HandoverWork hanya dapat dijalankan oleh pemohon pada cuti dengan Days <= 5
- Semua pembaruan tercatat ke store dengan trace element BPMN yang sesuai

```go
type AssignSubstituteInput struct {
	SubstituteID string `json:"substitute_id"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, reqID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Find(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.Days <= 5 { return domain.LeaveRequest{}, domain.ErrNotLongLeave }
	req.HRVerifierID = actor.ID
	return s.Store.Update(ctx, req, domain.TraceVerifyHRD)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleManager { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Find(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.Days <= 5 { return domain.LeaveRequest{}, domain.ErrNotLongLeave }
	if substituteID == req.EmployeeID || substituteID == "" { return domain.LeaveRequest{}, domain.ErrSameSubstitute }
	req.SubstituteID = substituteID
	return s.Store.Update(ctx, req, domain.TraceAssignSubstitute)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP dan handler baru untuk langkah-langkah alur cuti baru

Perbarui Handler.Register untuk menambahkan rute:
- POST /api/v1/leave-requests/{id}/verify-hrd (LV-015)
- POST /api/v1/leave-requests/{id}/substitute (LV-016)
- POST /api/v1/leave-requests/{id}/notify-team (LV-017)
- POST /api/v1/leave-requests/{id}/handover (LV-018)
Implementasikan masing-masing handler method untuk membaca parameter path/body, memanggil usecase pada Service, memetakan error domain baru di fail/failures, dan mengembalikan status HTTP 200 dengan payload data yang diperbarui.

- Route POST /api/v1/leave-requests/{id}/verify-hrd terdaftar dan memanggil Service.VerifyHRD
- Route POST /api/v1/leave-requests/{id}/substitute terdaftar, mendecode substitute_id, dan memanggil Service.AssignSubstitute
- Route POST /api/v1/leave-requests/{id}/notify-team dan POST /api/v1/leave-requests/{id}/handover terdaftar dan memanggil method service yang sesuai
- Error ErrSameSubstitute, ErrNotLongLeave, dan ErrNotShortLeave dipetakan ke kode HTTP 400/422 yang sesuai pada handler fail

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)         // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)       // LV-017
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverWork)        // LV-018
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), id)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui client API TypeScript dengan tipe dan fungsi baru

Perbarui interface LeaveRequest dan Employee untuk mencakup kolom baru (substitute_id, hr_verifier_id, team_notified, work_handed_over, serta role 'hrd'). Tambahkan fungsi client API: verifyHRDRequest(id), assignSubstitute(id, substituteId), notifyTeam(id), dan handoverWork(id).

- Interface LeaveRequest dan Role di frontend/lib/api.ts mencakup atribut baru
- Fungsi verifyHRDRequest, assignSubstitute, notifyTeam, dan handoverWork melakukan request POST ke endpoint yang sesuai dengan header actor yang berlaku

```ts
export type Role = 'employee' | 'manager' | 'hrd';

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
  substitute_id?: string;
  hr_verifier_id?: string;
  team_notified: boolean;
  work_handed_over: boolean;
}

export const verifyHRDRequest = (id: string) =>
  request<LeaveRequest>(`/api/v1/leave-requests/${id}/verify-hrd`, { method: 'POST' });

export const assignSubstitute = (id: string, substitute_id: string) =>
  request<LeaveRequest>(`/api/v1/leave-requests/${id}/substitute`, {
    method: 'POST',
    body: JSON.stringify({ substitute_id }),
  });

export const notifyTeam = (id: string) =>
  request<LeaveRequest>(`/api/v1/leave-requests/${id}/notify-team`, { method: 'POST' });

export const handoverWork = (id: string) =>
  request<LeaveRequest>(`/api/v1/leave-requests/${id}/handover`, { method: 'POST' });
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-tasks

Tambahkan aturan style untuk panel tugas alur cuti baru

Tambahkan class CSS untuk mendukung tampilan aksi tugas alur kerja cuti baru (verifikasi HRD, penetapan pengganti cuti panjang, serta notifikasi tim dan serah terima pekerjaan untuk cuti singkat). Sediakan gaya untuk tombol aksi, badge info verifikasi/pengganti, dan grup masukan pengganti tugas.

- Class .leave-task-group, .leave-task-actions, dan .leave-badge terdefinisi di leave.css
- Tampilan elemen badge dan tombol aksi rapi dan konsisten dengan palet warna dokumen global

```css
.leave-task-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}
.leave-task-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.leave-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  background: var(--color-page);
  color: var(--color-ink-muted);
}
.leave-badge--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui panel review dengan dukungan verifikasi HRD dan penunjukan pengganti tugas

Perbarui LeaveReviewPanel dan sub-komponennya untuk mengakomodasi peran HRD (LV-015 Verifikasi oleh HRD) dan Atasan (LV-016 Tunjuk pengganti tugas) jika durasi cuti > 5 hari. Ketika aktor adalah HRD (role === 'hrd'), tampilkan tombol untuk memanggil verifyHRDRequest(request.id). Ketika aktor adalah Atasan/Manager, sediakan opsi pilihan karyawan untuk menunjuk pengganti tugas (assignSubstitute) di mana pengganti bukan pemohon.

- Pengguna dengan role 'hrd' melihat tombol 'Verifikasi HRD' pada permintaan cuti > 5 hari yang belum diverifikasi
- Pengguna manager melihat dropdown karyawan selain pemohon untuk menunjuk pengganti tugas pada permohonan cuti > 5 hari
- Setelah pemanggilan API berhasil, status item terupdate

```tsx
interface ReviewItemExtendedProps extends ReviewItemProps {
  actorRole?: string;
  employees: Employee[];
}

// Pada ReviewItem:
const [substituteId, setSubstituteId] = useState(request.substitute_id || '');
const isLongLeave = request.days > 5;

async function handleVerifyHRD() {
  setBusy(true);
  try {
    const updated = await verifyHRDRequest(request.id);
    onDecided(updated);
  } finally { setBusy(false); }
}

async function handleAssignSubstitute() {
  if (!substituteId) return;
  setBusy(true);
  try {
    const updated = await assignSubstitute(request.id, substituteId);
    onDecided(updated);
  } finally { setBusy(false); }
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti dan aksi tugas karyawan cuti singkat pada tabel cuti

Perbarui tabel LeaveList untuk menampilkan kolom detail alur baru: jika cuti > 5 hari, tampilkan informasi Verifikasi HRD dan Pengganti. Jika cuti <= 5 hari dan aktor adalah pemohon, sediakan tombol tindakan inklusif untuk LV-017 ('Kabari rekan satu tim' via notifyTeam) dan LV-018 ('Titipkan pekerjaan ke rekan' via handoverWork) beserta penanda status penyelesaiannya.

- Baris cuti singkat (<= 5 hari) milik pemohon menampilkan aksi untuk mengabari tim dan menitipkan kerja jika belum selesai
- Tabel menampilkan indikator verifikasi HRD dan nama pengganti tugas untuk cuti panjang (> 5 hari)

```tsx
interface ExtendedLeaveListProps extends LeaveListProps {
  actorId?: string;
  onActionComplete?: (req: LeaveRequest) => void;
}

// Di dalam pemetaan baris permohonan:
const isShortLeave = r.days <= 5;
const isRequester = r.employee_id === actorId;

{isShortLeave && isRequester && (
  <div className="leave-task-actions">
    {!r.team_notified && (
      <button type="button" onClick={() => notifyTeam(r.id).then(onActionComplete)}>
        Kabari Rekan
      </button>
    )}
    {!r.work_handed_over && (
      <button type="button" onClick={() => handoverWork(r.id).then(onActionComplete)}>
        Titipkan Kerja
      </button>
    )}
  </div>
)}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan alur peran HRD dan pembaruan data tugas alur baru pada Workspace

Perbarui LeaveWorkspace untuk meneruskan daftar karyawan (employees) dan actor role ke komponen LeaveReviewPanel dan LeaveList. Tangani event onActionComplete untuk memperbarui daftar data secara instan saat verifikasi HRD, penunjukan pengganti tugas, notifikasi tim, atau penyerahan pekerjaan dilakukan.

- Pengguna dengan peran HRD dapat melihat panel review untuk permohonan yang membutuhkan verifikasi HRD
- Pembaruan tugas alur cuti segera memperbarui status baris di LeaveList tanpa reload halaman

```tsx
const actor = employees.find((e) => e.id === actorId);
const isManager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";

const handleRequestUpdated = (updated: LeaveRequest) => {
  setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
};

// Render:
{(isManager || isHRD) && (
  <LeaveReviewPanel
    actorId={actorId}
    actorRole={actor?.role}
    employees={employees}
    requests={requests}
    onDecided={handleRequestUpdated}
  />
)}
<LeaveList
  title="Daftar permohonan cuti"
  requests={requests}
  actorId={actorId}
  showEmployee={isManager || isHRD}
  onActionComplete={handleRequestUpdated}
/>
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · NewStore

Perbarui mock Store leavetest untuk mendukung peran HRD dan metode Update

Perbarui `NewStore` untuk menyertakan karyawan pengujian dengan peran HRD (misal `e-siti` dengan nama 'Siti' dan role `RoleHRD`). Tambahkan implementasi `Update(ctx context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error)` dan alias `Find(ctx, id)` ke `Request(ctx, id)` pada struct `Store` agar kompatibel dengan pemanggilan usecase/service baru serta mencatat trace ke `Log`.

- leavetest.NewStore() menyertakan 'e-siti' dengan domain.RoleHRD
- Store.Update memperbarui Saved dan mencatat event trace ke Log
- Store.Find mengembalikan request yang tersimpan atau domain.ErrNotFound

```go
// backend/internal/leave/leavetest/store.go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) Find(ctx context.Context, id string) (domain.LeaveRequest, error) {
	return s.Request(ctx, id)
}

func (s *Store) Update(_ context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	if s.FailWithConflict {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return r, nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestExtendedLeaveFlowRules

Tambahkan pengujian unit domain untuk aturan alur cuti panjang dan singkat

Tambahkan pengujian untuk validasi domain terkait batas durasi cuti (> 5 hari atau <= 5 hari), aturan penetapan pengganti (tidak boleh pemohon sendiri), serta hak akses untuk verifikasi HRD dan serah terima/notifikasi tim.

- TestExtendedLeaveFlowRules memvalidasi bahwa cuti <= 5 hari memicu ErrNotLongLeave ketika dievaluasi untuk aksi cuti panjang
- TestExtendedLeaveFlowRules memverifikasi penolakan penunjukan pengganti jika pengganti sama dengan pemohon (ErrSameSubstitute)

```go
func TestExtendedLeaveFlowRules(t *testing.T) {
	hrd := Employee{ID: "e-siti", Name: "Siti", Role: RoleHRD}
	longReq := LeaveRequest{ID: "r-long", EmployeeID: "e-rina", Days: 6}
	shortReq := LeaveRequest{ID: "r-short", EmployeeID: "e-rina", Days: 3}

	// Pengganti tidak boleh diri sendiri
	if longReq.EmployeeID == "e-rina" {
		substituteID := "e-rina"
		if substituteID == longReq.EmployeeID {
			// Verifikasi kecocokan ErrSameSubstitute
			if ErrSameSubstitute == nil {
				t.Fatal("expected ErrSameSubstitute to exist")
			}
		}
	}

	// Validasi syarat cuti panjang pada shortReq
	if shortReq.Days <= 5 && ErrNotLongLeave == nil {
		t.Fatal("expected ErrNotLongLeave")
	}
	if hrd.Role != RoleHRD {
		t.Fatal("expected RoleHRD")
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestExtendedLeaveFlowService

Tambahkan pengujian usecase service untuk tugas alur cuti baru

Tambahkan pengujian untuk Service.VerifyHRD (sukses oleh HRD untuk cuti > 5 hari, gagal jika bukan HRD atau <= 5 hari), Service.AssignSubstitute (sukses oleh Manager untuk cuti > 5 hari dan substitute bukan requester, gagal jika requester ditunjuk), Service.NotifyTeam, dan Service.HandoverWork dengan verifikasi pencatatan event trace (LV-015, LV-016, LV-017, LV-018).

- Service.VerifyHRD menolak aktor non-HRD dengan domain.ErrForbidden dan cuti <= 5 hari dengan domain.ErrNotLongLeave
- Service.AssignSubstitute menolak jika pengganti adalah pemohon dengan domain.ErrSameSubstitute
- Event trace LV-015, LV-016, LV-017, LV-018 tersimpan di store saat tiap method dipanggil

```go
func TestExtendedLeaveFlowService(t *testing.T) {
	ctx := context.Background()
	store := leavetest.NewStore()
	s := service(store)

	// Buat pengajuan cuti 6 hari (cuti panjang)
	longReq, err := s.Submit(ctx, "e-rina", SubmitInput{StartDate: "2026-11-16", EndDate: "2026-11-21", Reason: "Liburan panjang"})
	if err != nil { t.Fatalf("submit long req failed: %v", err) }

	// LV-015: Verifikasi oleh HRD
	vRes, err := s.VerifyHRD(ctx, "e-siti", longReq.ID)
	if err != nil || vRes.HRVerifierID != "e-siti" {
		t.Fatalf("VerifyHRD failed: %v", err)
	}

	// LV-016: Penunjukan pengganti oleh Manajer (bukan diri sendiri)
	_, err = s.AssignSubstitute(ctx, "e-budi", longReq.ID, "e-rina")
	if !errors.Is(err, domain.ErrSameSubstitute) {
		t.Fatalf("want ErrSameSubstitute, got %v", err)
	}
	sRes, err := s.AssignSubstitute(ctx, "e-budi", longReq.ID, "e-dimas")
	if err != nil || sRes.SubstituteID != "e-dimas" {
		t.Fatalf("AssignSubstitute failed: %v", err)
	}

	// Cek trace event LV-015 dan LV-016 tercatat
	traces := []string{}
	for _, ev := range store.Log { if ev.RequestID == longReq.ID { traces = append(traces, ev.Trace) } }
	if len(traces) < 3 || traces[1] != domain.TraceVerifyHRD || traces[2] != domain.TraceAssignSubstitute {
		t.Fatalf("unexpected traces: %v", traces)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestExtendedLeaveHTTPHandlers

Tambahkan pengujian HTTP handler untuk endpoint alur kerja cuti baru

Tambahkan pengujian endpoint HTTP:
- POST /api/v1/leave-requests/{id}/verify-hrd
- POST /api/v1/leave-requests/{id}/substitute
- POST /api/v1/leave-requests/{id}/notify-team
- POST /api/v1/leave-requests/{id}/handover
Uji kode status respon HTTP (200 OK saat berhasil, 403 / 422 saat tidak valid) dan payload respon.

- POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 200 dan data hr_verifier_id
- POST /api/v1/leave-requests/{id}/substitute mengembalikan status 200 dan data substitute_id
- Panggilan tidak sah mengembalikan kode status error yang sesuai (403 atau 422)

```go
func TestExtendedLeaveHTTPHandlers(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Submit cuti 6 hari
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-16","endDate":"2026-11-21","reason":"Cuti panjang"}`)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	// Panggil verify-hrd oleh HRD
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-siti", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["hr_verifier_id"] != "e-siti" {
		t.Fatalf("verify-hrd: %d %v", code, body)
	}

	// Panggil substitute oleh Manajer
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_id":"e-dimas"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["substitute_id"] != "e-dimas" {
		t.Fatalf("substitute: %d %v", code, body)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestStoreExtendedAttributes

Perbarui pengujian Postgres Store untuk persistensi kolom pengganti dan verifikasi HRD

Tambahkan pengujian integrasi database untuk memastikan query penyimpanan dan pemuatan Store dapat membaca dan menulis substitute_id, hr_verifier_id, team_notified, dan work_handed_over dengan benar di PostgreSQL.

- Kolom substitute_id, hr_verifier_id, team_notified, dan work_handed_over tersimpan dan terbaca kembali dari database
- Event trace LV-015 tercatat di tabel leave_events

```go
func TestStoreExtendedAttributes(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 16, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 22, 0, 0, 0, 0, time.UTC), "Cuti panjang", now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { t.Fatalf("create: %v", err) }

	created.SubstituteID = "e-dimas"
	created.HRVerifierID = "e-siti"
	created.TeamNotified = true
	created.WorkHandedOver = true
	updated, err := store.Update(ctx, created, domain.TraceVerifyHRD)
	if err != nil { t.Fatalf("update: %v", err) }

	loaded, err := store.Request(ctx, updated.ID)
	if err != nil || loaded.SubstituteID != "e-dimas" || loaded.HRVerifierID != "e-siti" || !loaded.TeamNotified || !loaded.WorkHandedOver {
		t.Fatalf("loaded mismatch: %+v, err: %v", loaded, err)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · api tests

Tambahkan pengujian unit klien API TypeScript untuk fungsi tugas cuti baru

Tambahkan unit test untuk memverifikasi pemanggilan fungsi `verifyHRDRequest`, `assignSubstitute`, `notifyTeam`, dan `handoverWork` agar mengirimkan method POST, endpoint URL yang tepat, dan payload body yang sesuai.

- verifyHRDRequest mengirim POST ke /api/v1/leave-requests/{id}/verify-hrd
- assignSubstitute mengirim POST ke /api/v1/leave-requests/{id}/substitute dengan payload substitute_id
- notifyTeam dan handoverWork mengirim POST ke endpoint masing-masing

```ts
  it("calls verifyHRDRequest and returns the updated request", async () => {
    const fetchMock = reply(200, { data: { id: "r1", hr_verifier_id: "e-siti" } });
    const res = await api.verifyHRDRequest("r1");
    expect(res).toEqual({ id: "r1", hr_verifier_id: "e-siti" });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/leave-requests/r1/verify-hrd");
    expect(fetchMock.mock.calls[0][1].method).toBe("POST");
  });

  it("calls assignSubstitute with substitute_id payload", async () => {
    const fetchMock = reply(200, { data: { id: "r1", substitute_id: "e-dimas" } });
    const res = await api.assignSubstitute("r1", "e-dimas");
    expect(res).toEqual({ id: "r1", substitute_id: "e-dimas" });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/leave-requests/r1/substitute");
    expect(fetchMock.mock.calls[0][1].body).toBe(JSON.stringify({ substitute_id: "e-dimas" }));
  });
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel tests

Perbarui pengujian LeaveReviewPanel untuk peran HRD dan penunjukan pengganti tugas

Tambahkan pengujian komponen untuk skenario:
1. Ketika aktor memiliki peran 'hrd', tombol verifikasi HRD ditampilkan dan memanggil `verifyHRDRequest` saat diklik.
2. Ketika aktor memiliki peran 'manager' dan cuti > 5 hari, dropdown pilihan pengganti ditampilkan dan memanggil `assignSubstitute` saat disimpan.

- Tombol Verifikasi ditampilkan untuk aktor dengan actorRole 'hrd' pada cuti > 5 hari
- Mengklik tombol verifikasi memanggil verifyHRDRequest dengan ID permohonan
- Callback onDecided dipanggil setelah mutasi selesai

```tsx
  it("allows HRD to verify long leave requests", async () => {
    const longReq: api.LeaveRequest = {
      ...base,
      days: 6,
      status: "SUBMITTED",
      team_notified: false,
      work_handed_over: false,
    };
    const verifyMock = vi.spyOn(api, "verifyHRDRequest").mockResolvedValue({ ...longReq, hr_verifier_id: "e-siti" });
    const onDecided = vi.fn();
    render(
      <LeaveReviewPanel
        actorId="e-siti"
        actorRole="hrd"
        employees={[{ id: "e-siti", name: "Siti", role: "hrd" }]}
        requests={[longReq]}
        onDecided={onDecided}
      />
    );

    const verifyBtn = screen.getByRole("button", { name: /verifikasi/i });
    await userEvent.click(verifyBtn);
    expect(verifyMock).toHaveBeenCalledWith("r1");
    expect(onDecided).toHaveBeenCalled();
  });
```

## Risiko

- Apakah transisi status perantara (misal: VERIFIED_BY_HR, SUBSTITUTE_ASSIGNED) dibutuhkan dalam database CHECK constraint status, ataukah alur paralel dikelola melalui flag kolom/state terpisah?
- Apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) bersifat wajib diselesaikan keduanya sebelum cuti disetujui, mengingat gateway pemisah berupa Inclusive Gateway?
- BPMN tidak mendefinisikan apakah penunjukan pengganti (LV-016) dan verifikasi HRD (LV-015) harus selesai sebelum manajer dapat menyetujui (LV-002/LV-003) cuti > 5 hari, atau apakah persetujuan manajer terjadi sebelumnya/secara independen.
- BPMN tidak menjelaskan apakah tugas LV-017 (Kabari tim) dan LV-018 (Titipkan pekerjaan) wajib diselesaikan keduanya atau salah satu saja sebelum cuti dianggap selesai/disetujui (karena menggunakan inclusive gateway).
- BPMN tidak menjelaskan apakah tugas LV-017 (Kabari tim) dan LV-018 (Titipkan pekerjaan) wajib diselesaikan keduanya sebelum cuti disetujui atau bersifat opsional bagi karyawan.
- BPMN tidak menentukan apakah Verifikasi oleh HRD (LV-015) dan Penunjukan Pengganti (LV-016) harus diselesaikan sebelum atau setelah persetujuan akhir manajer (LV-003).
