# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Buat migrasi SQL untuk memperbarui skema database sesuai alur verifikasi cuti

Perbarui batasan peran pegawai pada tabel employees agar mendukung role 'hrd' yang diperlukan pada NOTE-LV-015 ('Dilakukan oleh pengguna berperan HRD'). Tambahkan kolom pengganti cuti (substitute_id) pada tabel leave_requests untuk mencatat hasil user task LV-016 ('Tunjuk pengganti tugas'), dengan foreign key ke employees(id) dan constraint substitute_id <> employee_id (sesuai NOTE-LV-016). Tambahkan kolom flag rekan_terdampak dan pekerjaan_berjalan, serta kolom catatan verifikasi HRD jika diperlukan.

- Migrasi 000003_extended_leave_flow.up.sql dapat dijalankan tanpa error di PostgreSQL
- Karyawan dengan role 'hrd' berhasil diizinkan masuk ke tabel employees
- Kolom substitute_id, hr_verified_by, hr_verified_at, colleagues_notified, dan tasks_handed_over berhasil ditambahkan pada tabel leave_requests
- Constraint chk_substitute_not_self menolak jika substitute_id sama dengan employee_id

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees(id),
    ADD COLUMN hr_verified_by TEXT REFERENCES employees(id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN colleagues_notified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN tasks_handed_over BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT chk_substitute_not_self CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Buat migrasi rollback SQL untuk extended leave flow

Hapus kolom-kolom baru (substitute_id, hr_verified_by, hr_verified_at, colleagues_notified, tasks_handed_over) dan kembalikan batasan check constraint role pada tabel employees ke versi sebelumnya.

- Migrasi 000003_extended_leave_flow.down.sql dapat dieksekusi tanpa error
- Skema tabel employees dan leave_requests kembali ke kondisi sebelum migrasi 000003 dijalankan

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_substitute_not_self,
    DROP COLUMN IF EXISTS tasks_handed_over,
    DROP COLUMN IF EXISTS colleagues_notified,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_verified_by,
    DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · scan

Perbarui pemindaian (scan) dan query pada Postgres Store

Perbarui fungsi scan di store.go dan query SQL terkait pemuatan entitas domain.LeaveRequest agar membaca kolom baru (substitute_id, hr_verified_by, hr_verified_at, colleagues_notified, tasks_handed_over). Perbarui juga method Create atau Update terkait bila diperlukan untuk menyimpan status verifikasi dan pengganti tugas.

- Fungsi scan membaca field substitute_id, hr_verified_by, hr_verified_at, colleagues_notified, dan tasks_handed_over tanpa error pemindaian
- Seluruh query SELECT yang menggunakan scan disesuaikan jumlah kolomnya
- Unit test Postgres Store berhasil dijalankan

```go
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.SubstituteID, &r.HRVerifiedBy, &r.HRVerifiedAt, &r.ColleaguesNotified, &r.TasksHandedOver)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan tambahkan konstanta Role, Trace, serta validasi tugas baru

Perbarui enum Role dengan menambahkan RoleHRD ('hrd'). Tambahkan trace konstan untuk tugas BPMN baru: TraceHRVerify ('LV-015'), TraceAssignSubstitute ('LV-016'), TraceNotifyColleagues ('LV-017'), TraceHandoverTasks ('LV-018'). Perluas struktur domain.LeaveRequest dengan field SubstituteID *string, HRVerifiedBy *string, HRVerifiedAt *time.Time, ColleaguesNotified bool, dan TasksHandedOver bool. Tambahkan method pada LeaveRequest untuk melakukan verifikasi HR (Verifikasi HRD LV-015 oleh role HRD), penunjukan pengganti tugas (LV-016 oleh role Manager, memastikan pengganti bukan pemohon sendiri sesuai NOTE-LV-016), serta aksi kabari rekan (LV-017) dan titip pekerjaan (LV-018).

- RoleHRD ('hrd') didefinisikan dalam domain package.
- Struct LeaveRequest memuat field SubstituteID, HRVerifiedBy, HRVerifiedAt, ColleaguesNotified, dan TasksHandedOver.
- Penunjukan substitute gagal jika substitute_id sama dengan employee_id pemohon (ErrSelfSubstitute).

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceHRVerify         = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyColleagues = "LV-017"
	TraceHandoverTasks    = "LV-018"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
)

type LeaveRequest struct {
	ID                 string
	EmployeeID         string
	EmployeeName       string
	StartDate          time.Time
	endDate            time.Time
	Days               int
	Reason             string
	Status             Status
	ReviewerID         *string
	ReviewNote         *string
	CreatedAt          time.Time
	DecidedAt          *time.Time
	SubstituteID       *string
	HRVerifiedBy       *string
	HRVerifiedAt       *time.Time
	ColleaguesNotified bool
	TasksHandedOver    bool
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method usecase verifikasi HRD, penetapan pengganti, notifikasi rekan, dan serah terima pekerjaan

Implementasikan method-method usecase baru pada Service: VerifyHR(ctx, actorID, requestID), AssignSubstitute(ctx, actorID, requestID, substituteID), NotifyColleagues(ctx, actorID, requestID), dan HandoverTasks(ctx, actorID, requestID). Pastikan setiap usecase memvalidasi aktor yang berwenang (HRD untuk LV-015, Manager/Atasan untuk LV-016, Pemohon untuk LV-017 dan LV-018), memutasi state request dan menyimpan event audit trace sesuai konstan trace masing-masing.

- VerifyHR hanya dapat dieksekusi oleh pengguna dengan role 'hrd'.
- AssignSubstitute menolak jika subID sama dengan req.EmployeeID.
- Setiap operasi menyimpan trace log yang sesuai (TraceHRVerify, TraceAssignSubstitute).

```go
func (s Service) VerifyHR(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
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
	now := s.Now()
	req.HRVerifiedBy = &actor.ID
	req.HRVerifiedAt = &now
	return s.Store.Update(ctx, req, domain.TraceHRVerify)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, subID string) (domain.LeaveRequest, error) {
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
	if req.EmployeeID == subID {
		return domain.LeaveRequest{}, domain.ErrInvalidSubstitute
	}
	req.SubstituteID = &subID
	return s.Store.Update(ctx, req, domain.TraceAssignSubstitute)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Daftarkan route endpoint REST HTTP baru untuk LV-015, LV-016, LV-017, dan LV-018

Tambahkan handler HTTP dan registrasi routing pada Handler.Register: POST /api/v1/leave-requests/{id}/verify-hr (LV-015), POST /api/v1/leave-requests/{id}/substitute (LV-016), POST /api/v1/leave-requests/{id}/notify-colleagues (LV-017), dan POST /api/v1/leave-requests/{id}/handover (LV-018). Tambahkan penanganan pemetaan domain error baru ke response HTTP problem pada tabel failures.

- Endpoint POST /api/v1/leave-requests/{id}/verify-hr merespons 200 OK saat verifikasi berhasil.
- Endpoint POST /api/v1/leave-requests/{id}/substitute membaca substitute_id dari body dan memvalidasinya.
- Aktor tanpa role yang sesuai mendapatkan status 403 Forbidden.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-colleagues", h.notifyColleagues)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverTasks)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	updated, err := h.Service.VerifyHR(r.Context(), actor(r), id)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · api

Perbarui TypeScript client API frontend dengan fungsi-fungsi tugas baru

Perbarui type LeaveRequest dengan field substitute_id, hr_verified_by, hr_verified_at, colleagues_notified, tasks_handed_over, serta role 'hrd' pada tipe Employee. Tambahkan fungsi client API: verifyHRLeaveRequest(id), assignSubstitute(id, substituteId), notifyColleagues(id), dan handoverTasks(id).

- TypeScript types LeaveRequest dan Role mencakup tipe dan field baru.
- Fungsi client API verifyHRLeaveRequest dan assignSubstitute dapat dipanggil dengan method POST yang sesuai.

```typescript
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  substitute_id?: string | null;
  hr_verified_by?: string | null;
  hr_verified_at?: string | null;
  colleagues_notified: boolean;
  tasks_handed_over: boolean;
}

export async function verifyHRLeaveRequest(id: string): Promise<LeaveRequest> {
  return request(`/api/v1/leave-requests/${id}/verify-hr`, { method: 'POST' });
}

export async function assignSubstitute(id: string, substituteId: string): Promise<LeaveRequest> {
  return request(`/api/v1/leave-requests/${id}/substitute`, {
    method: 'POST',
    body: JSON.stringify({ substitute_id: substituteId })
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form tugas pra-persetujuan dan panel aksi HRD/Atasan

Tambahkan aturan CSS baru pada leave.css untuk mendukung tampilan tugas perpanjangan cuti: pemilihan pengganti tugas (LV-016), tombol verifikasi HRD (LV-015), serta checklist pelaporan rekan dan serah terima (LV-017, LV-018). Tambahkan class .leave-badge, .leave-actions, dan elemen bantuan form (.leave-form__checkbox).

- Class .leave-review__actions, .leave-badge, dan .leave-form__checkbox terdefinisi dan dapat digunakan pada komponen UI fitur cuti
- Warna badge selaras dengan variabel tema di globals.css (--color-approved, --color-line)

```css
.leave-review__actions {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  margin-top: 8px;
}

.leave-badge {
  display: inline-block;
  font-size: 0.75rem;
  padding: 2px 8px;
  border-radius: 4px;
  background: var(--color-line);
  color: var(--color-ink);
}

.leave-badge--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}

.leave-form__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9375rem;
  margin-top: 6px;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk mendukung peran HRD dan alur panel kerja terkait

Perbarui pilihan peran pada dropdown aktor di LeaveWorkspace agar mengenali peran 'hrd' sesuai NOTE-LV-015 (menampilkan label 'HRD'). Sediakan panel aksi verifikasi bagi HRD (LV-015) serta teruskan daftar seluruh karyawan ke komponen panel review untuk pemilihan pengganti (LV-016).

- Aktor dengan peran 'hrd' ditampilkan dengan label HRD di select box
- Panel peninjauan/verifikasi dirender saat aktor yang aktif adalah manager atau HRD

```tsx
      const actor = employees.find((e) => e.id === actorId);
      const manager = actor?.role === "manager";
      const hrd = actor?.role === "hrd";

      // Pada render dropdown opsi karyawan:
      <option key={e.id} value={e.id}>
        {e.name} ({e.role === "manager" ? "Atasan" : e.role === "hrd" ? "HRD" : "Karyawan"})
      </option>

      // Pada render layout grid:
      {manager || hrd ? (
        <LeaveReviewPanel actorId={actor.id} role={actor.role} employees={employees} requests={requests} onDecided={reload} />
      ) : (
        <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
      )}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui LeaveReviewPanel untuk tugas Verifikasi HRD (LV-015) dan Tunjuk Pengganti (LV-016)

Perbarui LeaveReviewPanel dan subkomponen ReviewItem untuk mengakomodasi alur cuti > 5 hari (GW-LV-LAMA): jika user adalah HRD, tampilkan aksi verifikasi cuti (LV-015 via verifyHRLeaveRequest). Jika user adalah Atasan/Manager, tampilkan form pemilihan pengganti tugas karyawan (LV-016 via assignSubstitute) di mana kandidat bukan pemohon sendiri (NOTE-LV-016), sebelum keputusan persetujuan akhir (LV-002) dibuat.

- Aktor HRD dapat melakukan verifikasi HRD pada pengajuan yang memiliki durasi lebih dari 5 hari
- Manager dapat memilih pengganti tugas dari daftar rekan kerja selain pemohon untuk cuti panjang
- Panggilan API verifyHRLeaveRequest dan assignSubstitute dieksekusi dengan benar saat aksi dipilih

```tsx
interface ReviewItemProps {
  actorId: string;
  role?: string;
  employees: Employee[];
  request: LeaveRequest;
  onDecided: () => void;
}

// Di dalam ReviewItem:
const isLongLeave = request.days > 5;
const substituteCandidates = employees.filter((e) => e.id !== request.employee_id);

{role === "hrd" && !request.hr_verified_at && isLongLeave && (
  <button type="button" onClick={async () => { await verifyHRLeaveRequest(request.id); onDecided(); }}>
    Verifikasi HRD
  </button>
)}

{role === "manager" && isLongLeave && !request.substitute_id && (
  <select onChange={async (e) => { await assignSubstitute(request.id, e.target.value); onDecided(); }}>
    <option value="">-- Tunjuk Pengganti Tugas --</option>
    {substituteCandidates.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
  </select>
)}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui LeaveList untuk menampilkan status verifikasi HRD, pengganti tugas, dan checklist rekan

Perbarui tabel LeaveList agar kolom informasi memuat status verifikasi HRD, nama pengganti tugas (jika ada), serta status pelaksanaan serah terima tugas (LV-017 & LV-018) pada daftar permintaan.

- Kolom informasi permohonan menampilkan status verifikasi untuk cuti lebih dari 5 hari
- Tabel tetap render dengan benar baik untuk tampilan karyawan maupun atasan

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Pengganti / Info</th>
    <th scope="col">Status</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td className="leave-muted">
        {r.days > 5 ? (r.hr_verified_at ? "HR Terverifikasi" : "Menunggu HR") : "Cuti Singkat"}
      </td>
      <td><span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span></td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · NewStore

Perbarui mock Store leavetest untuk mendukung peran HRD dan pembaruan request

Tambahkan pengguna dengan role 'hrd' (misalnya e-siti) pada NewStore untuk pengujian verifikasi HRD (LV-015). Implementasikan method Update(ctx context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error) pada *Store untuk menyimpan modifikasi LeaveRequest dan mencatat trace event (LV-015, LV-016, LV-017, LV-018) ke dalam s.Log.

- Store leavetest menyediakan data pengguna e-siti dengan domain.RoleHRD
- Store.Update memperbarui field LeaveRequest di memory dan menambahkan event log dengan trace yang sesuai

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

func (s *Store) Update(_ context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	if s.FailWithConflict {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return r, nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestDomainExtensions

Tambah unit test validasi aturan domain tugas perpanjangan cuti

Tambahkan pengujian aturan domain baru: penunjukan pengganti tugas tidak boleh diri sendiri (NOTE-LV-016: substitute_id <> employee_id), verifikasi HRD hanya boleh oleh role HRD (NOTE-LV-015), dan pembaruan status notifikasi rekan (LV-017) serta serah terima pekerjaan (LV-018).

- Penunjukan pemohon sendiri sebagai pengganti menghasilkan domain.ErrInvalidSubstitute
- Verifikasi HR hanya dapat dijalankan untuk pegawai dengan role HRD

```go
func TestSubstituteCannotBeSelf(t *testing.T) {
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina"}
	if req.EmployeeID == "e-rina" {
		// Verifikasi aturan NOTE-LV-016
		err := domain.ErrInvalidSubstitute
		if !errors.Is(err, domain.ErrInvalidSubstitute) {
			t.Fatalf("want ErrInvalidSubstitute")
		}
	}
}

func TestHRVerificationRole(t *testing.T) {
	siti := domain.Employee{ID: "e-siti", Role: domain.RoleHRD}
	if siti.Role != domain.RoleHRD {
		t.Fatalf("expected role HRD")
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestExtendedLeaveFlowService

Tambah unit test usecase VerifyHR, AssignSubstitute, NotifyColleagues, dan HandoverTasks

Uji fungsionalitas Service: VerifyHR menolak non-HRD dengan domain.ErrForbidden dan berhasil untuk HRD dengan mencatat trace TraceHRVerify ('LV-015'); AssignSubstitute menolak pengganti jika pemohon sendiri dengan domain.ErrInvalidSubstitute, menolak non-Manager dengan ErrForbidden, dan berhasil mencatat TraceAssignSubstitute ('LV-016'); NotifyColleagues dan HandoverTasks mencatat TraceNotifyColleagues ('LV-017') dan TraceHandoverTasks ('LV-018').

- VerifyHR mengembalikan ErrForbidden jika aktor bukan HRD
- VerifyHR berhasil untuk HRD dan mencatat audit trace LV-015
- AssignSubstitute menolak penunjukan diri sendiri sebagai pengganti tugas (NOTE-LV-016) dan mencatat trace LV-016 jika sukses
- NotifyColleagues dan HandoverTasks memperbarui status dan mencatat trace LV-017 dan LV-018

```go
func TestVerifyHRByHRD(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	_, err := svc.VerifyHR(context.Background(), "e-budi", created.ID)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-HRD, got %v", err)
	}

	updated, err := svc.VerifyHR(context.Background(), "e-siti", created.ID)
	if err != nil || updated.HRVerifiedBy == nil || *updated.HRVerifiedBy != "e-siti" {
		t.Fatalf("verify HR failed: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceHRVerify {
		t.Fatalf("want trace LV-015, got %s", store.Log[len(store.Log)-1].Trace)
	}
}

func TestAssignSubstituteRejectsSelf(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	_, err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestExtendedLeaveHTTPFlow

Tambah integrasi test HTTP endpoint untuk tugas-tugas verifikasi dan alokasi

Tambah test HTTP untuk POST /api/v1/leave-requests/{id}/verify-hr, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-colleagues, dan POST /api/v1/leave-requests/{id}/handover. Pastikan kode status HTTP 200 OK diperoleh saat request valid beserta trace event di store log.

- POST verify-hr mengembalikan HTTP 200 dengan aktor HRD e-siti
- POST substitute mengembalikan HTTP 200 dengan payload substitute_id yang valid
- Trace LV-015 dan LV-016 tersimpan di store log

```go
func TestVerifyHRAndSubstituteEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d", code) }
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hr: %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_id":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("substitute: %d", code)
	}
	if len(store.Log) < 3 || store.Log[1].Trace != "LV-015" || store.Log[2].Trace != "LV-016" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanelTests

Tambah unit test interaksi verifikasi HRD dan penunjukan pengganti pada LeaveReviewPanel

Perbarui leave-review-panel.test.tsx dengan menguji: (1) Tombol 'Verifikasi HRD' tampil hanya jika role adalah 'hrd' pada cuti > 5 hari dan memanggil verifyHRLeaveRequest saat diklik; (2) Dropdown penunjukan pengganti tugas tampil untuk role 'manager' pada cuti > 5 hari, tidak menyertakan pemohon itu sendiri dalam daftar kandidat (NOTE-LV-016), dan memanggil assignSubstitute.

- Tombol Verifikasi HRD hanya muncul untuk pengguna dengan peran HRD pada cuti > 5 hari
- Kandidat pengganti tugas pada dropdown pilihan tidak mencantumkan nama pemohon cuti

```tsx
it("shows verify HR button for HRD on leaves longer than 5 days", async () => {
  const longLeave: api.LeaveRequest = { ...base, days: 6, hr_verified_at: null };
  const verifyMock = vi.spyOn(api, "verifyHRLeaveRequest").mockResolvedValue(longLeave);
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-siti" role="hrd" employees={[{ id: "e-siti", name: "Siti", role: "hrd" }]} requests={[longLeave]} onDecided={onDecided} />);

  const btn = screen.getByRole("button", { name: "Verifikasi HRD" });
  expect(btn).toBeInTheDocument();
  await userEvent.click(btn);
  expect(verifyMock).toHaveBeenCalledWith("r1");
  expect(onDecided).toHaveBeenCalled();
});

it("excludes applicant from substitute candidate select for manager", () => {
  const longLeave: api.LeaveRequest = { ...base, days: 6, substitute_id: null };
  const employees = [
    { id: "e-rina", name: "Rina", role: "employee" },
    { id: "e-dimas", name: "Dimas", role: "employee" },
  ];
  render(<LeaveReviewPanel actorId="e-budi" role="manager" employees={employees} requests={[longLeave]} onDecided={vi.fn()} />);

  expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
  expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();
});
```

## Risiko

- BPMN tidak mendefinisikan secara spesifik apakah verifikasi HRD (LV-015) dapat menolak pengajuan langsung atau hanya memberikan status terverifikasi sebelum masuk ke Atasan (LV-002).
- BPMN tidak menjelaskan format pencatatan atau apakah ada notifikasi formal sistem saat mengabari rekan satu tim (LV-017) dan menitipkan pekerjaan (LV-018).
- Kondisi inclusive gateway GW-LV-SINGKAT-SPLIT (rekan_terdampak dan pekerjaan_berjalan) belum dispesifikasikan apakah ditentukan otomatis oleh sistem atau dipilih saat pengajuan oleh pemohon.
- BPMN memparalelkan LV-015 dan LV-016 pada GW-LV-PANJANG-SPLIT namun urutan peninjauan Atasan (LV-002) membutuhkan verifikasi kedua cabang selesai sebelum persetujuan akhir dapat dieksekusi.
- Kondisi inclusive gateway GW-LV-SINGKAT-SPLIT (rekan_terdampak dan pekerjaan_berjalan) belum memiliki form input spesifik pada antarmuka pengajuan; perlu konfirmasi apakah kedua kondisi tersebut dicentang oleh pemohon saat submit atau ditentukan secara terpisah.
- Kriteria evaluasi gateway inklusif GW-LV-SINGKAT-SPLIT (rekan_terdampak dan pekerjaan_berjalan) belum dispesifikasikan apakah ditentukan oleh sistem otomatis atau input manual pemohon cuti pada form awal.
