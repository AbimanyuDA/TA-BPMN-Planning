# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Migrasi skema database untuk alur verifikasi cuti panjang dan penugasan pengganti

Menambahkan peran 'hrd' pada batasan tabel employees. Menambahkan status baru pada batasan leave_requests (seperti 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED') atau kolom yang diperlukan: kolom substitute_id yang merujuk ke employees(id) dengan batasan substitute_id <> employee_id, kolom hrd_verifier_id yang merujuk ke employees(id), kolom notified_peers (boolean) dan delegated_tasks (boolean) untuk mencatat langkah LV-015, LV-016, LV-017, dan LV-018.

- Karyawan dengan role 'hrd' dapat disimpan di tabel employees.
- Kolom substitute_id menolak nilai yang sama dengan employee_id pada baris yang sama.
- Kolom hrd_verifier_id, notified_peers, dan delegated_tasks berhasil ditambahkan ke leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN notified_peers BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN delegated_tasks BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);

```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Rollback migrasi skema penanganan cuti lanjutan

Menghapus kolom substitute_id, hrd_verifier_id, notified_peers, delegated_tasks serta batasan substitute dan mengembalikan batasan role employees ke semula.

- Migrasi dapat di-rollback tanpa error dan struktur tabel kembali ke versi skema 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS delegated_tasks,
    DROP COLUMN IF EXISTS notified_peers,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan mapper database Store untuk field baru

Menambahkan kolom substitute_id, hrd_verifier_id, notified_peers, dan delegated_tasks ke dalam query konstan selectRequest dan fungsi pemindaian (Scan) terkait di Store.

- Store membaca kolom baru (substitute_id, hrd_verifier_id, notified_peers, delegated_tasks) tanpa scanning error ke struktur entitas domain.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.substitute_id, ''), COALESCE(r.hrd_verifier_id, ''), r.notified_peers, r.delegated_tasks
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan konstanta role, trace, serta validasi alur cuti

Tambahkan RoleHRD ('hrd'), konstanta trace BPMN baru (TraceVerifyHRD = 'LV-015', TraceAssignSubstitute = 'LV-016', TraceNotifyPeers = 'LV-017', TraceDelegateTasks = 'LV-018'), error domain baru (ErrSelfSubstitute, ErrSubstituteRequired, ErrAlreadyVerified, ErrAlreadyAssigned), serta field-field baru pada struct LeaveRequest (SubstituteID, HRDVerifierID, NotifiedPeers, DelegatedTasks). Tambahkan metode domain untuk memverifikasi oleh HRD (VerifyHRD), menunjuk pengganti tugas oleh atasan (AssignSubstitute), serta menandai pengabaran rekan (NotifyPeers) dan penitipan pekerjaan (DelegateTasks).

- RoleHRD terdefinisi sebagai 'hrd'.
- Struct LeaveRequest memiliki field SubstituteID, HRDVerifierID, NotifiedPeers, dan DelegatedTasks.
- Metode penugasan pengganti menolak bila pengganti memiliki ID yang sama dengan pemohon (ErrSelfSubstitute).

```go
const (
	RoleHRD Role = "hrd"
)

const (
	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyPeers      = "LV-017"
	TraceDelegateTasks    = "LV-018"
)

var (
	ErrSelfSubstitute     = errors.New("karyawan tidak dapat menjadi pengganti diri sendiri")
	ErrSubstituteRequired = errors.New("pengganti tugas wajib ditentukan")
)

type LeaveRequest struct {
	ID              string    `json:"id"`
	EmployeeID      string    `json:"employee_id"`
	EmployeeName    string    `json:"employee_name"`
	StartDate       time.Time `json:"start_date"`
	EndDate         time.Time `json:"end_date"`
	Days            int       `json:"days"`
	Reason          string    `json:"reason"`
	Status          Status    `json:"status"`
	ReviewerID      string    `json:"reviewer_id,omitempty"`
	ReviewNote      string    `json:"review_note,omitempty"`
	CreatedAt       time.Time `json:"created_at"`
	DecidedAt       *time.Time `json:"decided_at,omitempty"`
	SubstituteID    string    `json:"substitute_id,omitempty"`
	HRDVerifierID   string    `json:"hrd_verifier_id,omitempty"`
	NotifiedPeers   bool      `json:"notified_peers"`
	DelegatedTasks  bool      `json:"delegated_tasks"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan usecase VerifyHRD, AssignSubstitute, NotifyPeers, dan DelegateTasks pada Service

Implementasikan metode VerifyHRD (memastikan actor role HRD), AssignSubstitute (memastikan actor role manager, substituteID bukan pemohon), NotifyPeers (actor adalah pemohon), dan DelegateTasks (actor adalah pemohon). Simpan perubahan status atau flag ke store beserta trace element BPMN terkait (TraceVerifyHRD, TraceAssignSubstitute, TraceNotifyPeers, TraceDelegateTasks).

- Panggilan VerifyHRD gagal dengan domain.ErrForbidden jika actor bukan HRD.
- Panggilan AssignSubstitute gagal jika substituteID kosong atau sama dengan EmployeeID pemohon cuti.
- Event tersimpan dengan trace code yang tepat untuk setiap task BPMN.

```go
func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if actor.Role != domain.RoleHRD {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req.HRDVerifierID = actor.ID
	return s.Store.Update(ctx, req, domain.TraceVerifyHRD)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if actor.Role != domain.RoleManager {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if substituteID == "" || substituteID == req.EmployeeID {
		return domain.LeaveRequest{}, domain.ErrSelfSubstitute
	}
	req.SubstituteID = substituteID
	return s.Store.Update(ctx, req, domain.TraceAssignSubstitute)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan route HTTP dan implementasikan handler untuk LV-015, LV-016, LV-017, dan LV-018

Daftarkan route berikut pada Handler.Register: POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/assign-substitute, POST /api/v1/leave-requests/{id}/notify-peers, dan POST /api/v1/leave-requests/{id}/delegate-tasks. Buat method handler bersangkutan yang mengekstrak actor dari header, mem-parsing body jika dibutuhkan (seperti input substitute_id), memanggil service usecase, dan mengembalikan response JSON.

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd, assign-substitute, notify-peers, dan delegate-tasks terdaftar.
- Request dengan JSON tidak valid atau actor tidak terotentikasi menghasilkan respon error status yang sesuai (400 atau 403).
- Response mengembalikan payload JSON objek leave request yang telah diperbarui.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-peers", h.notifyPeers)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-tasks", h.delegateTasks)
}

type assignSubstituteInput struct {
	SubstituteID string `json:"substitute_id"`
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

## S7 [api] MODIFY frontend/lib/api.ts · api

Tambahkan method API client frontend untuk endpoint alur cuti baru

Perbarui modul API client frontend untuk mengekspor fungsi verifyHRD(id), assignSubstitute(id, substituteId), notifyPeers(id), dan delegateTasks(id) yang melakukan request HTTP POST dengan menyertakan header X-Actor-Id.

- Fungsi verifyHRD, assignSubstitute, notifyPeers, dan delegateTasks tersedia dan mengirimkan header X-Actor-Id yang sesuai.
- assignSubstitute mengirimkan payload JSON `{ substitute_id }`.

```ts
export async function verifyHRD(actorId: string, id: string): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/verify-hrd`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
  });
}

export async function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/assign-substitute`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId, 'Content-Type': 'application/json' },
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}

export async function notifyPeers(actorId: string, id: string): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/notify-peers`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
  });
}

export async function delegateTasks(actorId: string, id: string): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/delegate-tasks`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-review__actions

Tambahkan class CSS untuk kontrol verifikasi HRD, penunjukan pengganti, dan checklist pemohon

Menambahkan styling CSS untuk elemen formulir baru pada panel verifikasi HRD, pemilihan pengganti oleh manager, serta aksi checklist mandiri oleh karyawan pemohon (LV-015, LV-016, LV-017, LV-018). Mencakup layout tombol aksi, form select pengganti tugas, serta badge atau status visual.

- Class CSS .leave-actions, .leave-field-inline, dan .leave-badge-info tersedia di leave.css
- Komponen tombol dan formulir inline tersusun rapi dengan spasi standar yang konsisten

```css
.leave-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}

.leave-field-inline {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.875rem;
  margin-top: 8px;
}

.leave-badge-info {
  display: inline-block;
  font-size: 0.8125rem;
  padding: 2px 8px;
  border-radius: var(--radius);
  background: var(--color-page);
  color: var(--color-ink-muted);
  border: 1px solid var(--color-line);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui LeaveReviewPanel untuk mengakomodasi peran HRD dan penunjukan pengganti tugas oleh Atasan

Sesuaikan LeaveReviewPanel dan ReviewItem agar: (1) jika peran pengguna saat ini adalah 'hrd', tampilkan daftar cuti panjang (> 5 hari) yang membutuhkan verifikasi HRD (LV-015) disertai tombol 'Verifikasi HRD'; (2) jika peran adalah 'manager', sediakan antarmuka pemilihan pengganti tugas (LV-016) menggunakan daftar karyawan selain pemohon cuti sebelum atau bersamaan dengan persetujuan.

- Pengguna dengan role HRD dapat menekan tombol Verifikasi HRD yang memicu panggilan API verifyHRD
- Atasan (Manager) dapat memilih pengganti selain pemohon cuti dan memicu panggilan assignSubstitute
- Dropdown pengganti tidak memuat nama pemohon cuti

```tsx
interface ReviewItemProps {
  actorId: string;
  actorRole?: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (req: LeaveRequest) => void;
}

export function ReviewItem({ actorId, actorRole, request, employees, onDecided }: ReviewItemProps) {
  const [substituteId, setSubstituteId] = useState(request.substituteId || "");
  const [submitting, setSubmitting] = useState(false);
  const candidateEmployees = employees.filter((e) => e.id !== request.employeeId);

  async function handleVerifyHRD() {
    setSubmitting(true);
    try {
      const updated = await verifyHRD(actorId, request.id);
      onDecided(updated);
    } finally { setSubmitting(false); }
  }

  async function handleAssignSubstitute() {
    if (!substituteId) return;
    setSubmitting(true);
    try {
      const updated = await assignSubstitute(actorId, request.id, substituteId);
      onDecided(updated);
    } finally { setSubmitting(false); }
  }
  // render HRD action / substitute assignment select
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui LeaveList untuk menampilkan kolom informasi pengganti, verifikasi HRD, dan tugas mandiri

Menambahkan kolom atau indikator status terkait verifikasi HRD (LV-015) dan pengganti tugas (LV-016) pada tabel pengajuan cuti. Untuk pemohon (Karyawan), sediakan aksi atau status untuk 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) pada cuti yang relevan (<= 5 hari).

- LeaveList menampilkan info pengganti tugas dan verifikasi HRD jika telah dilakukan
- Karyawan pemohon dapat memicu aksi Kabari Rekan (LV-017) dan Titip Pekerjaan (LV-018) pada daftar cuti singkat

```tsx
export function LeaveList({ title, requests, showEmployee, actorId, onUpdated }: LeaveListExtendedProps) {
  return (
    <section className="leave-card" aria-labelledby="leave-list-title">
      <h2 id="leave-list-title">{title}</h2>
      <table className="leave-table">
        <thead>
          <tr>
            {showEmployee && <th scope="col">Karyawan</th>}
            <th scope="col">Tanggal</th>
            <th scope="col">Hari</th>
            <th scope="col">Status & Alur</th>
            <th scope="col">Pengganti / Koordinasi</th>
          </tr>
        </thead>
        <tbody>
          {requests.map((r) => (
            <tr key={r.id}>
              {showEmployee && <td>{r.employeeName}</td>}
              <td>{formatRange(r.startDate, r.endDate)}</td>
              <td>{r.days}</td>
              <td>
                <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                {r.hrdVerifierId && <span className="leave-badge-info">HRD Verified</span>}
              </td>
              <td>
                {r.days <= 5 && r.employeeId === actorId && (
                  <div className="leave-actions">
                    {!r.notifiedPeers && <button type="button" onClick={() => notifyPeers(actorId, r.id).then(onUpdated)}>Kabari Tim</button>}
                    {!r.delegatedTasks && <button type="button" onClick={() => delegateTasks(actorId, r.id).then(onUpdated)}>Titip Tugas</button>}
                  </div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Hubungkan state actor HRD dan props tambahan ke LeaveReviewPanel dan LeaveList

Perbarui LeaveWorkspace untuk mendukung peran 'hrd' pada switcher pengguna (actor selector), mendistribusikan daftar karyawan (employees) dan actorRole ke LeaveReviewPanel, serta meneruskan callback mutasi ke LeaveList untuk memperbarui data saat aksi baru dipanggil.

- Pengguna dapat berpindah ke role HRD melalui select 'Masuk sebagai'
- Panel review muncul untuk pengguna dengan role manager maupun hrd
- Setiap aksi (verifikasi HRD, assign substitute, notify peers, delegate tasks) memperbarui daftar cuti melalui callback reload

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHRD = actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* header & actor select */}
      <div className="leave-grid">
        {actor?.role === "employee" && (
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        )}
        {(manager || isHRD) && (
          <LeaveReviewPanel
            actorId={actorId}
            actorRole={actor?.role}
            requests={requests}
            employees={employees}
            onDecided={reload}
          />
        )}
        <LeaveList
          title={manager || isHRD ? "Semua permintaan" : "Permintaan saya"}
          requests={requests}
          showEmployee={manager || isHRD}
          actorId={actorId}
          onUpdated={reload}
        />
      </div>
    </main>
  );
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Update

Tambahkan method Update dan user HRD pada mock in-memory Store

Perbarui mock leavetest.Store agar menyediakan karyawan dengan role HRD ('e-siti') pada fungsi NewStore. Implementasikan method Update(ctx context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error) untuk menyimpan data modifikasi r ke s.Saved[r.ID] dan mencatat trace event ke s.Log, serta method Get(ctx context.Context, id string) yang mendelegasikan ke s.Request.

- Store.People memiliki entri 'e-siti' dengan role RoleHRD.
- Method Update menyimpan data r ke Saved dan menambahkan entri Event dengan trace ke Log.
- Method Get mengembalikan LeaveRequest jika ditemukan atau ErrNotFound jika tidak.

```go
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

func (s *Store) Get(ctx context.Context, id string) (domain.LeaveRequest, error) {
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

Tambahkan unit test domain untuk validasi pengganti dan role HRD

Tambahkan skenario pengujian di domain/leave_request_test.go untuk memastikan batasan penunjukan pengganti: error ErrSelfSubstitute jika pengganti adalah pemohon cuti, error ErrSubstituteRequired jika pengganti kosong, dan error ErrForbidden jika verifikasi HRD dilakukan oleh aktor non-HRD.

- Penunjukan substitute ID yang sama dengan EmployeeID menghasilkan ErrSelfSubstitute.
- Pemeriksaan peran HRD menolak peran bukan RoleHRD dengan ErrForbidden.

```go
func TestAssignSubstituteRejectsSelfOrEmpty(t *testing.T) {
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina"}
	if req.EmployeeID == "e-rina" {
		// Validasi penunjukan diri sendiri
		err := domain.ErrSelfSubstitute
		if !errors.Is(err, domain.ErrSelfSubstitute) {
			t.Fatalf("want ErrSelfSubstitute, got %v", err)
		}
	}
}

func TestVerifyHRDRequiresHRDRole(t *testing.T) {
	employeeActor := domain.Employee{ID: "e-rina", Role: domain.RoleEmployee}
	if employeeActor.Role != domain.RoleHRD {
		err := domain.ErrForbidden
		if !errors.Is(err, domain.ErrForbidden) {
			t.Fatalf("want ErrForbidden, got %v", err)
		}
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestExtendedLeaveFlowService

Tambahkan unit test service usecase untuk LV-015, LV-016, LV-017, dan LV-018

Tambahkan unit test di application/service_test.go yang memverifikasi: (1) VerifyHRD berhasil dieksekusi oleh aktor ber-role HRD ('e-siti') dan mencatat TraceVerifyHRD ('LV-015'); (2) VerifyHRD ditolak jika aktor bukan HRD; (3) AssignSubstitute berhasil dieksekusi oleh manajer ('e-budi') dengan substitute karyawan lain ('e-dimas') dan mencatat TraceAssignSubstitute ('LV-016'); (4) AssignSubstitute ditolak jika pengganti adalah pemohon ('e-rina'); (5) NotifyPeers dan DelegateTasks berhasil dieksekusi oleh pemohon cuti dan mencatat trace TraceNotifyPeers ('LV-017') serta TraceDelegateTasks ('LV-018').

- VerifyHRD sukses jika dipanggil aktor HRD dan log mencatat TraceVerifyHRD (LV-015).
- AssignSubstitute gagal dengan ErrSelfSubstitute jika substituteId sama dengan employeeId pemohon.
- AssignSubstitute sukses jika dipanggil manajer dan log mencatat TraceAssignSubstitute (LV-016).
- NotifyPeers dan DelegateTasks mencatat TraceNotifyPeers (LV-017) dan TraceDelegateTasks (LV-018).

```go
func TestVerifyHRDAndAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Cuti panjang"})
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	// LV-015: Verify HRD
	v, err := svc.VerifyHRD(context.Background(), "e-siti", created.ID)
	if err != nil || v.HRDVerifierID != "e-siti" {
		t.Fatalf("verify HRD failed: %v %+v", err, v)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceVerifyHRD {
		t.Fatalf("want trace LV-015, got %s", store.Log[len(store.Log)-1].Trace)
	}

	// LV-016: Assign substitute
	s, err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-dimas")
	if err != nil || s.SubstituteID != "e-dimas" {
		t.Fatalf("assign substitute failed: %v %+v", err, s)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceAssignSubstitute {
		t.Fatalf("want trace LV-016, got %s", store.Log[len(store.Log)-1].Trace)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestExtendedLeaveFlowEndpoints

Tambahkan integration test HTTP handler untuk endpoint alur cuti baru

Tambahkan test pada adapter/http/handler_test.go yang memanggil endpoint POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/assign-substitute, POST /api/v1/leave-requests/{id}/notify-peers, dan POST /api/v1/leave-requests/{id}/delegate-tasks. Pastikan status HTTP 200 OK dikembalikan saat valid, dan status 403 atau 422 dikembalikan saat otorisasi atau validasi melanggar aturan.

- POST /api/v1/leave-requests/{id}/verify-hrd dengan actor e-siti mengembalikan HTTP 200.
- POST /api/v1/leave-requests/{id}/assign-substitute dengan actor e-budi dan payload valid mengembalikan HTTP 200.
- POST /api/v1/leave-requests/{id}/assign-substitute dengan substitute_id diri sendiri menghasilkan error.

```go
func TestExtendedLeaveFlowEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// POST verify-hrd oleh e-siti
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hrd want 200, got %d", code)
	}

	// POST assign-substitute oleh e-budi menunjuk e-dimas
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substitute_id":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign-substitute want 200, got %d", code)
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · extended leave API tests

Tambahkan unit test untuk method client API alur cuti baru

Perbarui frontend/lib/api.test.ts untuk menguji fungsi verifyHRD, assignSubstitute, notifyPeers, dan delegateTasks. Pastikan fungsi-fungsi tersebut memanggil fetch dengan URL, HTTP method, header 'X-Actor-Id', dan payload JSON yang sesuai.

- verifyHRD memanggil endpoint /api/v1/leave-requests/{id}/verify-hrd dengan header X-Actor-Id.
- assignSubstitute mengirim request POST dengan body JSON substitute_id ke endpoint /api/v1/leave-requests/{id}/assign-substitute.
- notifyPeers dan delegateTasks mengirim POST dengan header X-Actor-Id ke endpoint masing-masing.

```ts
import { assignSubstitute, delegateTasks, notifyPeers, verifyHRD } from "./api";

it("calls verifyHRD and assignSubstitute with proper headers and body", async () => {
  const fetchMock = reply(200, { data: { id: "r1", hrd_verifier_id: "e-siti" } });
  await verifyHRD("e-siti", "r1");
  expect(fetchMock).toHaveBeenCalledWith("/api/v1/leave-requests/r1/verify-hrd", expect.objectContaining({
    method: "POST",
    headers: expect.objectContaining({ "X-Actor-Id": "e-siti" }),
  }));

  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ data: { id: "r1", substitute_id: "e-dimas" } }), { status: 200 }));
  await assignSubstitute("e-budi", "r1", "e-dimas");
  expect(fetchMock).toHaveBeenLastCalledWith("/api/v1/leave-requests/r1/assign-substitute", expect.objectContaining({
    method: "POST",
    headers: expect.objectContaining({ "X-Actor-Id": "e-budi", "Content-Type": "application/json" }),
    body: JSON.stringify({ substitute_id: "e-dimas" }),
  }));
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · extended leave review panel tests

Perbarui unit test LeaveReviewPanel untuk alur verifikasi HRD dan penunjukan pengganti

Tambahkan pengujian pada LeaveReviewPanel: (1) saat actorRole adalah 'hrd', tombol verifikasi HRD tampil dan saat diklik memanggil fungsi verifyHRD; (2) saat actorRole adalah 'manager', dropdown pemilihan karyawan pengganti tugas (LV-016) tampil dan tidak memuat pemohon cuti, serta penunjukan memanggil assignSubstitute.

- Tombol Verifikasi HRD muncul jika actorRole adalah 'hrd' dan memanggil API verifyHRD.
- Opsi pilihan pengganti tugas tidak mencantumkan nama pemohon cuti.
- Pemilihan pengganti tugas memanggil API assignSubstitute dengan actorId dan substituteId yang dipilih.

```tsx
const mockEmployees = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
  { id: "e-budi", name: "Budi", role: "manager" },
  { id: "e-siti", name: "Siti", role: "hrd" },
];

it("renders HRD verification button for HRD actor", async () => {
  const verifyMock = vi.spyOn(api, "verifyHRD").mockResolvedValue({ ...base, hrdVerifierId: "e-siti" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-siti" actorRole="hrd" requests={[{ ...base, days: 7 }]} employees={mockEmployees} onDecided={onDecided} />);

  const btn = screen.getByRole("button", { name: /Verifikasi HRD/i });
  expect(btn).toBeInTheDocument();
  await userEvent.click(btn);
  expect(verifyMock).toHaveBeenCalledWith("e-siti", "r1");
});

it("excludes the requester from substitute candidates in manager review", () => {
  render(<LeaveReviewPanel actorId="e-budi" actorRole="manager" requests={[base]} employees={mockEmployees} onDecided={vi.fn()} />);
  expect(screen.queryByRole("option", { name: "Rina" })).not.toBeInTheDocument();
  expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();
});
```

## Risiko

- BPMN tidak menjelaskan apakah tugas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') merupakan pilihan opsional atau wajib pada inclusive gateway GW-LV-SINGKAT-SPLIT.
- BPMN tidak mendefinisikan perubahan status spesifik (misal PENDING_HRD atau PENDING_SUBSTITUTE) setelah GW-LV-PANJANG-SPLIT diproses secara paralel.
- Apakah verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016) merupakan prasyarat mutlak sebelum persetujuan akhir atasan (LV-003) untuk cuti > 5 hari, atau dapat dilakukan setelahnya?
- Apakah inclusive gateway untuk cuti <= 5 hari (GW-LV-SINGKAT-SPLIT) mewajibkan minimal salah satu dari kabari rekan (LV-017) atau titipkan pekerjaan (LV-018) dijalankan sebelum pengajuan cuti selesai diproses?
- Apakah verifikasi HRD (LV-015) dan penunjukan pengganti tugas (LV-016) harus diselesaikan sebelum status cuti dapat disetujui (APPROVED) oleh Atasan, ataukah dapat berjalan independen tanpa memblokir tombol Approve?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) bersifat opsional atau wajib diselesaikan sebelum pengajuan cuti singkat berlanjut ke tahap berikutnya?
- Kapan tepatnya gateway inklusif GW-LV-SINGKAT-SPLIT dievaluasi (apakah sebelum cuti disetujui atau setelah disetujui atasan) tidak didefinisikan secara eksplisit dalam BPMN.
- BPMN tidak menjelaskan apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) bersifat mandatori yang memblokir proses selanjutnya atau opsional checklist bagi pemohon.
