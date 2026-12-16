# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Buat migrasi skema untuk mendukung peran hrd dan atribut proses cuti baru

Perbarui constraint role pada tabel employees agar mendukung 'hrd'. Tambahkan kolom-kolom baru pada tabel leave_requests untuk mengakomodasi kebutuhan LV-015 (verifikasi HRD), LV-016 (pengganti tugas), LV-017 (notifikasi rekan), dan LV-018 (titip pekerjaan): hrd_verified_by, hrd_verified_at, replacement_employee_id, team_notified, delegated_to_id, delegation_note. Tambahkan constraint foreign key ke employees jika ada serta update constraint status jika diperlukan.

- Constraint check role pada employees mengizinkan nilai 'hrd'.
- Tabel leave_requests memiliki kolom hrd_verified_by, hrd_verified_at, replacement_employee_id, team_notified, delegated_to_id, dan delegation_note.
- Constraint check_replacement_not_applicant menolak jika replacement_employee_id sama dengan employee_id.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN hrd_verified_by TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN replacement_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_notified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN delegated_to_id TEXT REFERENCES employees (id),
    ADD COLUMN delegation_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_replacement_not_applicant CHECK (replacement_employee_id IS NULL OR replacement_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Buat migrasi rollback skema untuk alur cuti baru

Hapus kolom-kolom baru dan constraint pada leave_requests, serta kembalikan constraint employees_role_check ke ('employee', 'manager').

- Migrasi down berhasil dieksekusi tanpa error.
- Kolom-kolom tambahan dihapus dari tabel leave_requests.
- Constraint role employees kembali hanya 'employee' dan 'manager'.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_replacement_not_applicant,
    DROP COLUMN IF EXISTS delegation_note,
    DROP COLUMN IF EXISTS delegated_to_id,
    DROP COLUMN IF EXISTS team_notified,
    DROP COLUMN IF EXISTS replacement_employee_id,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_verified_by;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan pemindaian domain model LeaveRequest pada adapter PostgreSQL

Perbarui query konstan selectRequest dan fungsi pemindaian/operasi simpan (seperti verifikasi HRD dan penunjukan pengganti tugas) untuk menyertakan field baru: hrd_verified_by, hrd_verified_at, replacement_employee_id, team_notified, delegated_to_id, dan delegation_note.

- Query selectRequest mengambil field-field baru dari skema database.
- Method pembaruan extended flow berhasil menyimpan perubahan verifikasi HRD, pengganti tugas, notifikasi rekan, dan delegasi ke PostgreSQL.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.hrd_verified_by, ''), r.hrd_verified_at,
       COALESCE(r.replacement_employee_id, ''), r.team_notified,
       COALESCE(r.delegated_to_id, ''), r.delegation_note
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdateExtendedFlow(ctx context.Context, req domain.LeaveRequest) error {
	_, err := s.Pool.Exec(ctx, `
UPDATE leave_requests SET
    hrd_verified_by = NULLIF($1, ''), hrd_verified_at = $2,
    replacement_employee_id = NULLIF($3, ''), team_notified = $4,
    delegated_to_id = NULLIF($5, ''), delegation_note = $6
WHERE id = $7::uuid`, req.HRDVerifiedBy, req.HRDVerifiedAt, req.ReplacementEmployeeID, req.TeamNotified, req.DelegatedToID, req.DelegationNote, req.ID)
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Perbarui model domain LeaveRequest dan konstanta peran serta trace BPMN

Tambahkan konstanta RoleHRD ("hrd"), konstanta trace untuk LV-015 (TraceHRDVerify = "LV-015"), LV-016 (TraceAssignReplacement = "LV-016"), LV-017 (TraceNotifyTeam = "LV-017"), dan LV-018 (TraceDelegateTasks = "LV-018"). Tambahkan field extended flow pada struct LeaveRequest: HRDVerifiedBy, HRDVerifiedAt, ReplacementEmployeeID, TeamNotified, DelegatedToID, dan DelegationNote. Tambahkan metode verifikasi domain: VerifyHRD(actor Employee, now time.Time), AssignReplacement(actor Employee, replacement Employee), NotifyTeam(actor Employee), dan DelegateTasks(actor Employee, delegate Employee, note string).

- RoleHRD terdefinisi sebagai 'hrd'
- Struct LeaveRequest memuat field baru sesuai migrasi database
- Validasi penunjukan pengganti menolak jika replacement.ID == employee_id

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit            = "LV-001"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
	TraceHRDVerify         = "LV-015"
	TraceAssignReplacement = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceDelegateTasks     = "LV-018"
)

var (
	ErrSelfReplacement = errors.New("replacement cannot be the applicant")
	ErrNotHRD          = errors.New("only HRD can verify")
	ErrNotManager      = errors.New("only manager can assign replacement")
)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan usecase untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan titip tugas

Tambahkan method pada Service: VerifyHRD(ctx, actorID, requestID), AssignReplacement(ctx, actorID, requestID, replacementEmployeeID), NotifyTeam(ctx, actorID, requestID), dan DelegateTasks(ctx, actorID, requestID, delegatedToID, note). Setiap method memeriksa izin peran aktor, mengambil data cuti dari store, memvalidasi aturan domain, dan memanggil Store.UpdateExtendedFlow beserta pencatatan event trace audit yang sesuai.

- VerifyHRD hanya dapat dieksekusi oleh aktor dengan role 'hrd'
- AssignReplacement memvalidasi pengganti bukan pemohon dan aktor adalah manajer
- Semua method memperbarui store dan mencatat event trace

```go
type AssignReplacementInput struct {
	ReplacementEmployeeID string `json:"replacement_employee_id"`
}

type DelegateTasksInput struct {
	DelegatedToID  string `json:"delegated_to_id"`
	DelegationNote string `json:"delegation_note"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID string, requestID string) (domain.LeaveRequest, error) {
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
	req.HRDVerifiedBy = actor.ID
	now := s.Now()
	req.HRDVerifiedAt = &now
	if err := s.Store.UpdateExtendedFlow(ctx, req); err != nil {
		return domain.LeaveRequest{}, err
	}
	_ = s.Store.RecordEvent(ctx, req.ID, domain.TraceHRDVerify, actor.ID)
	return req, nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk LV-015, LV-016, LV-017, dan LV-018

Perbarui mux.HandleFunc di Register() untuk mendaftarkan rute baru: POST /api/v1/leave-requests/{id}/verify-hrd (LV-015), POST /api/v1/leave-requests/{id}/assign-replacement (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), dan POST /api/v1/leave-requests/{id}/delegate-tasks (LV-018). Tambahkan handler method yang bersesuaian dengan decode input JSON dan mapping error ke HTTP problem response.

- Semua endpoint baru terdaftar pada HTTP mux dengan method POST
- Kegagalan otorisasi atau validasi mengembalikan status 403 Forbidden atau 400 Bad Request
- Respons sukses mengembalikan data leave request yang sudah diperbarui dengan status 200 OK

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-replacement", h.assignReplacement)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-tasks", h.delegateTasks)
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

Perbarui klien API frontend untuk mendukung endpoint alur extended leave

Tambahkan fungsi helper API pada frontend/lib/api.ts: verifyHRD(actorId, requestId), assignReplacement(actorId, requestId, replacementEmployeeId), notifyTeam(actorId, requestId), dan delegateTasks(actorId, requestId, input). Perbarui tipe LeaveRequest untuk menyertakan field baru.

- Fungsi verifyHRD, assignReplacement, notifyTeam, dan delegateTasks tersedia di api.ts
- Header X-Actor-Id dikirimkan pada setiap pemanggilan

```ts
export interface LeaveRequestExtended extends LeaveRequest {
  hrd_verified_by?: string;
  hrd_verified_at?: string;
  replacement_employee_id?: string;
  team_notified: boolean;
  delegated_to_id?: string;
  delegation_note?: string;
}

export async function verifyHRD(actorId: string, id: string) {
  return request<LeaveRequestExtended>(`/api/v1/leave-requests/${id}/verify-hrd`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
  });
}

export async function assignReplacement(actorId: string, id: string, replacementEmployeeId: string) {
  return request<LeaveRequestExtended>(`/api/v1/leave-requests/${id}/assign-replacement`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
    body: JSON.stringify({ replacement_employee_id: replacementEmployeeId }),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-extended-actions.tsx · LeaveExtendedActions

Buat komponen formulir dan tombol tindakan alur lanjutan cuti

Buat komponen antarmuka untuk menangani tugas-tugas BPMN baru berdasarkan peran aktor dan kondisi cuti (> 5 hari atau <= 5 hari): LV-015 (Verifikasi oleh HRD untuk pengguna berstatus HRD pada cuti > 5 hari yang belum diverifikasi), LV-016 (Tunjuk pengganti tugas oleh Atasan/Manager pada cuti > 5 hari, memilih karyawan lain selain pemohon), LV-017 (Kabari rekan satu tim oleh pemohon cuti <= 5 hari), dan LV-018 (Titipkan pekerjaan ke rekan beserta catatan oleh pemohon cuti <= 5 hari). Sertakan pemanggilan API verifyHRD, assignReplacement, notifyTeam, dan delegateTasks.

- LV-015: Tombol verifikasi HRD hanya muncul jika aktor memiliki peran hrd dan permohonan berdurasi lebih dari 5 hari serta belum diverifikasi.
- LV-016: Dropdown dan tombol penunjukan pengganti tugas hanya muncul bagi atasan (manager) untuk cuti > 5 hari, dan opsi dropdown tidak menyertakan pemohon cuti itu sendiri.
- LV-017: Tombol kabari rekan hanya muncul bagi pemohon cuti (karyawan) dengan durasi <= 5 hari yang belum memberi notifikasi.
- LV-018: Formulir titipkan pekerjaan ke rekan beserta catatan muncul bagi pemohon cuti dengan durasi <= 5 hari yang belum menitipkan pekerjaan.

```tsx
import { useState } from "react";
import { type Employee, type LeaveRequestExtended, assignReplacement, delegateTasks, notifyTeam, verifyHRD } from "@/lib/api";

interface Props {
  actor: Employee;
  request: LeaveRequestExtended;
  employees: Employee[];
  onUpdated: (req: LeaveRequestExtended) => void;
}

export function LeaveExtendedActions({ actor, request, employees, onUpdated }: Props) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [replacementId, setReplacementId] = useState("");
  const [delegateId, setDelegateId] = useState("");
  const [delegationNote, setDelegationNote] = useState("");

  const otherEmployees = employees.filter((e) => e.id !== request.employee_id);
  const isLongLeave = request.days > 5;
  const isOwner = actor.id === request.employee_id;
  const isHRD = actor.role === "hrd";
  const isManager = actor.role === "manager";

  async function handleVerifyHRD() {
    setSubmitting(true);
    try {
      const res = await verifyHRD(actor.id, request.id);
      onUpdated(res);
    } catch (e: any) { setError(e?.message || "Gagal memverifikasi HRD"); } finally { setSubmitting(false); }
  }

  async function handleAssignReplacement() {
    if (!replacementId) return;
    setSubmitting(true);
    try {
      const res = await assignReplacement(actor.id, request.id, replacementId);
      onUpdated(res);
    } catch (e: any) { setError(e?.message || "Gagal menunjuk pengganti"); } finally { setSubmitting(false); }
  }

  return (
    <div className="leave-extended-actions">
      {error && <p className="leave-error">{error}</p>}
      {isLongLeave && isHRD && !request.hrd_verified_by && (
        <button type="button" className="leave-btn" onClick={handleVerifyHRD} disabled={submitting}>
          Verifikasi HRD (LV-015)
        </button>
      )}
      {isLongLeave && isManager && !request.replacement_employee_id && (
        <div className="leave-action-group">
          <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)}>
            <option value="">Pilih Pengganti Tugas...</option>
            {otherEmployees.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </select>
          <button type="button" className="leave-btn" onClick={handleAssignReplacement} disabled={!replacementId || submitting}>
            Tunjuk Pengganti (LV-016)
          </button>
        </div>
      )}
      {!isLongLeave && isOwner && (
        <div className="leave-action-group">
          {!request.team_notified && (
            <button type="button" className="leave-btn" onClick={async () => { setSubmitting(true); const res = await notifyTeam(actor.id, request.id); onUpdated(res); setSubmitting(false); }} disabled={submitting}>
              Kabari Rekan Satu Tim (LV-017)
            </button>
          )}
          {!request.delegated_to_id && (
            <div className="leave-delegate-form">
              <select value={delegateId} onChange={(e) => setDelegateId(e.target.value)}>
                <option value="">Pilih Rekan Titip Tugas...</option>
                {otherEmployees.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
              </select>
              <input type="text" placeholder="Catatan pekerjaan" value={delegationNote} onChange={(e) => setDelegationNote(e.target.value)} />
              <button type="button" className="leave-btn" onClick={async () => { setSubmitting(true); const res = await delegateTasks(actor.id, request.id, { delegated_to_id: delegateId, delegation_note: delegationNote }); onUpdated(res); setSubmitting(false); }} disabled={!delegateId || submitting}>
                Titipkan Pekerjaan (LV-018)
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti tugas, verifikasi HRD, dan status serah terima pada daftar cuti

Perbarui tabel LeaveList untuk menambahkan kolom info proses lanjutan alur cuti (seperti status verifikasi HRD untuk LV-015, pengganti tugas untuk LV-016, serta status notifikasi rekan dan penitipan pekerjaan untuk LV-017 & LV-018). Komponen juga mengintegrasikan komponen LeaveExtendedActions untuk setiap baris permohonan yang relevan.

- Daftar cuti menampilkan ringkasan status extended flow: status HRD dan pengganti untuk cuti > 5 hari, serta status tim dan titip tugas untuk cuti <= 5 hari.
- Komponen LeaveExtendedActions terpasang dan memicu callback reload/update ketika aksi berhasil dieksekusi.

```tsx
import { LeaveExtendedActions } from "./leave-extended-actions";
import type { Employee, LeaveRequestExtended } from "@/lib/api";

interface LeaveListExtendedProps {
  title: string;
  requests: LeaveRequestExtended[];
  showEmployee?: boolean;
  actor?: Employee;
  employees?: Employee[];
  onUpdated?: (req: LeaveRequestExtended) => void;
}

// Menambahkan kolom Info Alur & Aksi pada tabel
<th scope="col">Alur Tambahan</th>
<th scope="col">Aksi</th>

// Pada perulangan baris:
<td>
  {r.days > 5 ? (
    <div className="leave-meta-list">
      <span>HRD: {r.hrd_verified_by ? "Terverifikasi" : "Belum"}</span>
      <span>Pengganti: {r.replacement_employee_id || "Belum ditunjuk"}</span>
    </div>
  ) : (
    <div className="leave-meta-list">
      <span>Tim: {r.team_notified ? "Dikabari" : "Belum"}</span>
      <span>Titip tugas: {r.delegated_to_id ? "Dititipkan" : "Belum"}</span>
    </div>
  )}
</td>
<td>
  {actor && employees && onUpdated && (
    <LeaveExtendedActions actor={actor} request={r} employees={employees} onUpdated={onUpdated} />
  )}
</td>
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui ruang kerja cuti untuk mendukung peran HRD dan integrasi extended leave flow

Perbarui komponen utama LeaveWorkspace agar tipe permintaan cuti mengacu pada LeaveRequestExtended, mendukung pergantian aktor ke peran 'hrd', dan meneruskan state aktor beserta callback pembaruan data ke komponen daftar dan peninjauan.

- Aktor dengan peran 'hrd' terdeteksi dari daftar karyawan dan dapat dipilih pada pemilih akun.
- Daftar permintaan cuti menampilkan status dan kontrol aksi extended leave flow untuk setiap baris yang sesuai.

```tsx
import type { LeaveRequestExtended } from "@/lib/api";

export function LeaveWorkspace() {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [actorId, setActorId] = useState("");
  const [requests, setRequests] = useState<LeaveRequestExtended[]>([]);
  const [error, setError] = useState<string | null>(null);

  // reload & listLeaveRequests pembaruan
  const handleRequestUpdated = (updated: LeaveRequestExtended) => {
    setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
  };

  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const hrd = actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <LeaveList
        title="Daftar Permintaan Cuti"
        requests={requests}
        showEmployee={true}
        actor={actor}
        employees={employees}
        onUpdated={handleRequestUpdated}
      />
    </main>
  );
}
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk kontrol tindakan tambahan dan metadata alur cuti

Tambahkan class CSS pendukung komponen antarmuka baru: .leave-extended-actions, .leave-action-group, .leave-delegate-form, .leave-meta-list, dan .leave-btn untuk menampilkan kontrol aksi formulir dan status metadata alur cuti secara terstruktur dan rapi.

- Elemen dengan kelas .leave-extended-actions, .leave-action-group, dan .leave-btn tampil rapi pada tabel antarmuka.
- Kontrol tombol memiliki tampilan visual saat status hover dan disabled yang konsisten dengan tema desain sistem.

```css
.leave-extended-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-action-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.leave-delegate-form {
  display: grid;
  gap: 6px;
}

.leave-meta-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}

.leave-btn {
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 4px 10px;
  font-size: 0.8125rem;
  cursor: pointer;
  color: var(--color-ink);
}

.leave-btn:hover:not(:disabled) {
  background: var(--color-page);
  border-color: var(--color-accent);
}

.leave-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui test double Store untuk mendukung user HRD dan fungsi extended leave flow

Perbarui in-memory Store pada leavetest untuk menyertakan user HRD (misal "e-siti" dengan Role RoleHRD) dalam default People, menambahkan implementasi UpdateExtendedFlow(ctx, req) dan RecordEvent(ctx, requestID, trace, actorID) serta memastikan method Get/Request dan Saved menyimpan atribut extended flow.

- Store memiliki personil 'e-siti' dengan role domain.RoleHRD
- Method UpdateExtendedFlow dan RecordEvent tersedia pada *leavetest.Store tanpa error kompilasi
- RecordEvent mencatat event ke s.Log dengan trace yang sesuai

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

func (s *Store) UpdateExtendedFlow(ctx context.Context, r domain.LeaveRequest) error {
	if _, ok := s.Saved[r.ID]; !ok {
		return domain.ErrNotFound
	}
	s.Saved[r.ID] = r
	return nil
}

func (s *Store) RecordEvent(ctx context.Context, reqID, trace, actorID string) error {
	s.Log = append(s.Log, Event{RequestID: reqID, Trace: trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go

Tambah unit test aturan domain alur perpanjangan cuti (LV-015, LV-016, LV-017, LV-018)

Tambahkan unit test untuk domain LeaveRequest terkait peran dan aturan baru: Verifikasi HRD hanya bisa dilakukan aktor HRD (ErrNotHRD jika bukan HRD), penunjukan pengganti tugas (LV-016) menolak jika pengganti adalah pemohon sendiri (ErrSelfReplacement) atau bukan manager (ErrNotManager), serta validasi untuk notifikasi rekan (LV-017) dan titip tugas (LV-018).

- TestVerifyHRD memastikan verifikasi ditolak jika aktor bukan HRD dan berhasil jika aktor adalah HRD
- TestAssignReplacementRejectsSelf memastikan ErrSelfReplacement jika replacementEmployeeID sama dengan rina.ID
- Pengujian domain lulus dengan 'go test ./backend/internal/leave/domain/...'

```go
func TestVerifyHRD(t *testing.T) {
	req, _ := NewRequest(rina, day(10), day(20), "Liburan panjang", now)
	siti := Employee{ID: "e-siti", Name: "Siti", Role: RoleHRD}
	if err := req.VerifyHRD(budi, now); !errors.Is(err, ErrNotHRD) {
		t.Fatalf("want ErrNotHRD, got %v", err)
	}
	if err := req.VerifyHRD(siti, now); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.HRDVerifiedBy != siti.ID || req.HRDVerifiedAt == nil {
		t.Fatalf("hrd verification not recorded: %+v", req)
	}
}

func TestAssignReplacementRejectsSelf(t *testing.T) {
	req, _ := NewRequest(rina, day(10), day(20), "Liburan", now)
	if err := req.AssignReplacement(budi, rina); !errors.Is(err, ErrSelfReplacement) {
		t.Fatalf("want ErrSelfReplacement, got %v", err)
	}
	dimas := Employee{ID: "e-dimas", Name: "Dimas", Role: RoleEmployee}
	if err := req.AssignReplacement(budi, dimas); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go

Tambah unit test service application untuk usecase alur cuti baru

Tambahkan pengujian Service.VerifyHRD, Service.AssignReplacement, Service.NotifyTeam, dan Service.DelegateTasks. Pastikan event trace tersimpan di log audit store: TraceHRDVerify (LV-015), TraceAssignReplacement (LV-016), TraceNotifyTeam (LV-017), dan TraceDelegateTasks (LV-018), serta memverifikasi penolakan aktor yang tidak berwenang.

- TestVerifyHRDAndAssignReplacementTraces memverifikasi eksekusi usecase dan pencatatan trace LV-015 serta LV-016 pada store.Log
- Aktor bukan HRD gagal menjalankan VerifyHRD dengan domain.ErrForbidden
- Pengujian usecase application lulus dengan 'go test ./backend/internal/leave/application/...'

```go
func TestVerifyHRDAndAssignReplacementTraces(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	req, err := svc.Submit(ctx, "e-rina", SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-18", Reason: "Cuti panjang"})
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	// LV-015 Verifikasi HRD
	vReq, err := svc.VerifyHRD(ctx, "e-siti", req.ID)
	if err != nil || vReq.HRDVerifiedBy != "e-siti" {
		t.Fatalf("verifyHRD error: %v", err)
	}

	// LV-016 Penunjukan pengganti tugas oleh Manager
	aReq, err := svc.AssignReplacement(ctx, "e-budi", req.ID, "e-dimas")
	if err != nil || aReq.ReplacementEmployeeID != "e-dimas" {
		t.Fatalf("assignReplacement error: %v", err)
	}

	if len(store.Log) < 3 || store.Log[1].Trace != domain.TraceHRDVerify || store.Log[2].Trace != domain.TraceAssignReplacement {
		t.Fatalf("unexpected trace events: %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go

Tambah endpoint HTTP integration test untuk verifikasi HRD dan penunjukan pengganti

Tambahkan test function TestExtendedLeaveEndpoints pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/verify-hrd dan POST /api/v1/leave-requests/{id}/assign-replacement, termasuk memastikan status HTTP 200 OK dan pembaruan data respons.

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd merespons dengan HTTP 200 OK ketika dipanggil oleh 'e-siti'
- Endpoint POST /api/v1/leave-requests/{id}/assign-replacement merespons dengan HTTP 200 OK saat pemohon menunjuk 'e-dimas'
- Pengujian handler HTTP lulus dengan 'go test ./backend/internal/leave/adapter/http/...'

```go
func TestExtendedLeaveEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit failed: %d", code)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Verifikasi HRD
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hrd: %d %v", code, body)
	}

	// Tunjuk Pengganti (LV-016)
	assignPayload := `{"replacement_employee_id":"e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-replacement", "e-budi", assignPayload)
	if code != http.StatusOK {
		t.Fatalf("assign-replacement: %d %v", code, body)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-extended-actions.test.tsx

Buat unit test komponen LeaveExtendedActions untuk verifikasi HRD dan penunjukan tugas

Buat berkas unit test Vitest untuk menguji render dan interaksi pengguna pada komponen LeaveExtendedActions: memastikan tombol Verifikasi HRD muncul untuk aktor HRD pada cuti > 5 hari, formulir penunjukan pengganti muncul untuk atasan/manager, dan pengiriman form memanggil API klien yang tepat.

- Tombol Verifikasi HRD tampil saat aktor memiliki role 'hrd' pada cuti > 5 hari
- Klik tombol Verifikasi memanggil fungsi verifyHRD dengan actor.id dan request.id
- Pengujian Vitest pada frontend lulus saat dijalankan dengan npm test

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveExtendedActions } from "./leave-extended-actions";

const mockRequest: api.LeaveRequestExtended = {
  id: "r1",
  employee_id: "e-rina",
  employee_name: "Rina",
  start_date: "2026-11-10T00:00:00Z",
  end_date: "2026-11-18T00:00:00Z",
  days: 7,
  reason: "Libur",
  status: "SUBMITTED",
  created_at: "2026-11-01T00:00:00Z",
  team_notified: false,
};

const hrdUser: api.Employee = { id: "e-siti", name: "Siti", role: "hrd" };
const employees: api.Employee[] = [hrdUser, { id: "e-rina", name: "Rina", role: "employee" }, { id: "e-dimas", name: "Dimas", role: "employee" }];

afterEach(() => vi.restoreAllMocks());

describe("LeaveExtendedActions", () => {
  it("allows HRD to verify long leave requests (LV-015)", async () => {
    const spy = vi.spyOn(api, "verifyHRD").mockResolvedValue({ ...mockRequest, hrd_verified_by: "e-siti" });
    const onUpdated = vi.fn();
    render(<LeaveExtendedActions actor={hrdUser} request={mockRequest} employees={employees} onUpdated={onUpdated} />);

    const btn = screen.getByRole("button", { name: /verifikasi hrd/i });
    await userEvent.click(btn);

    expect(spy).toHaveBeenCalledWith("e-siti", "r1");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak mendefinisikan perubahan status eksplisit untuk leave request setelah verifikasi HRD atau penunjukan pengganti (apakah tetap 'SUBMITTED' sampai manager approve/reject, atau membutuhkan status transisi seperti 'HRD_VERIFIED').
- BPMN tidak menjelaskan apakah tugas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') bersifat wajib salah satu atau bisa keduanya/keduanya opsional pada inclusive gateway GW-LV-SINGKAT-SPLIT.
- BPMN tidak menjelaskan apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) bersifat wajib atau opsional pada gateway inklusif (GW-LV-SINGKAT-SPLIT), serta apakah persetujuan manajer harus menunggu seluruh tugas paralel/inklusif selesai sebelum status akhir APPROVED diberikan.
- BPMN mendefinisikan gateway inklusif (GW-LV-SINGKAT-SPLIT) untuk LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan'), namun tidak menspesifikasikan kondisi apakah pemohon wajib menjalankan keduanya atau boleh memilih salah satu.
- BPMN tidak mendefinisikan batasan apakah tugas LV-015 dan LV-016 harus diselesaikan sebelum atau sesudah manajer menyetujui pengajuan cuti awal.
- Belum ada kejelasan dari BPMN apakah verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016) harus diselesaikan sebelum atasan menyetujui (LV-003/LV-004), atau dapat dilakukan secara paralel.
- BPMN tidak mendefinisikan apakah karyawan wajib melakukan kedua tugas LV-017 dan LV-018 pada cuti singkat (inclusive gateway) atau salah satu saja sudah cukup.
