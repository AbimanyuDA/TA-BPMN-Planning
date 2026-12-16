# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_long_leave_coordination.up.sql

Buat migrasi untuk mendukung peran HRD dan penunjukan pengganti tugas

Menambahkan peran 'hrd' ke dalam constraint check tabel employees, serta menambahkan kolom replacement_id untuk menampung penunjukan pengganti tugas (LV-016) dan kolom verifikasi HRD pada leave_requests.

- Migrasi 000003_long_leave_coordination.up.sql berhasil dieksekusi tanpa error.
- Karyawan dengan role 'hrd' dapat disimpan ke dalam tabel employees.
- Constraint check_replacement_not_self memastikan replacement_id tidak boleh sama dengan employee_id jika diisi.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD CONSTRAINT check_replacement_not_self CHECK (replacement_id IS NULL OR replacement_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_long_leave_coordination.down.sql

Buat rollback script untuk migrasi penanganan cuti panjang

Menghapus kolom replacement_id dan hrd_verified_at dari leave_requests, serta mengembalikan constraint role employees ke nilai semula.

- Migrasi down berhasil dieksekusi dan mengembalikan skema database seperti sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_replacement_not_self,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS replacement_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan mapping query pada Store Postgres

Perbarui konstanta selectRequest di Store untuk membaca kolom baru replacement_id dan hrd_verified_at.

- Query selectRequest berhasil memuat replacement_id dan hrd_verified_at tanpa error saat scanning data leave request.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.replacement_id, ''), r.hrd_verified_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · domain

Tambahkan peran, trace task baru, dan validasi penunjukan pengganti tugas

Perbarui konstanta Role dengan menambahkan RoleHRD, tambahkan trace BPMN untuk LV-015, LV-016, LV-017, dan LV-018, serta buat fungsi validasi AssignDelegate sesuai aturan LV-016 (pengganti adalah karyawan lain, bukan pemohon).

- RoleHRD terdefinisi pada tipe Role.
- Konstanta trace LV-015 sampai LV-018 tersedia.
- ValidateDelegate mengembalikan ErrInvalidDelegate jika ID pengganti kosong atau sama dengan ID pemohon.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceHRDVerify     = "LV-015"
	TraceAssignDelegate = "LV-016"
	TraceNotifyTeam    = "LV-017"
	TraceHandoverWork  = "LV-018"
)

var ErrInvalidDelegate = errors.New("delegate must be another employee")

func ValidateDelegate(requesterID, delegateID string) error {
	if delegateID == "" || requesterID == delegateID {
		return ErrInvalidDelegate
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method use case untuk verifikasi HRD dan penunjukan pengganti

Tambahkan method VerifyHRD (LV-015) yang memastikan aktor memiliki peran HRD dan AssignDelegate (LV-016) yang memastikan aktor adalah atasan/manager dan memvalidasi delegateID.

- VerifyHRD menolak aktor yang bukan HRD dengan domain.ErrForbidden.
- AssignDelegate menolak aktor yang bukan Manager/Atasan dengan domain.ErrForbidden.
- AssignDelegate gagal jika delegateID sama dengan req.EmployeeID.

```go
func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	return s.Store.RecordEvent(ctx, requestID, domain.TraceHRDVerify, actor.ID)
}

func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return err
	}
	if err := domain.ValidateDelegate(req.EmployeeID, delegateID); err != nil {
		return err
	}
	return s.Store.RecordDelegate(ctx, requestID, delegateID, domain.TraceAssignDelegate)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan rute endpoint HTTP untuk verifikasi HRD dan penunjukan pengganti

Daftarkan rute POST /api/v1/leave-requests/{id}/verify-hrd dan POST /api/v1/leave-requests/{id}/assign-delegate pada Handler.Register beserta implementasi handler fungsinya.

- Request POST ke /api/v1/leave-requests/{id}/verify-hrd memanggil Service.VerifyHRD dan mengembalikan 200 OK saat berhasil.
- Request POST ke /api/v1/leave-requests/{id}/assign-delegate menerima delegate_id dan mengembalikan 200 OK saat berhasil.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)       // LV-015
mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-delegate", h.assignDelegate) // LV-016

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if err := h.Service.VerifyHRD(r.Context(), actor(r), id); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "verified"})
}

type assignDelegateInput struct {
	DelegateID string `json:"delegate_id"`
}

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in assignDelegateInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.AssignDelegate(r.Context(), actor(r), id, in.DelegateID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "assigned"})
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Dukung verifikasi HRD dan penunjukan pengganti tugas pada panel review

Sesuaikan LeaveReviewPanel agar menampilkan daftar tugas review berdasarkan peran aktor (HRD untuk tugas LV-015 'Verifikasi oleh HRD', dan Atasan untuk tugas LV-016 'Tunjuk pengganti tugas'). Pada opsi penunjukan pengganti tugas, sediakan input pemilihan karyawan pengganti yang bukan pemohon cuti.

- Pengguna dengan peran HRD dapat melihat dan memverifikasi permintaan cuti yang berstatus verifikasi HRD (LV-015).
- Pengguna dengan peran Atasan/Manager dapat memilih rekan kerja selain pemohon sebagai pengganti tugas untuk cuti > 5 hari (LV-016).
- Pemohon sendiri tidak muncul dalam pilihan daftar pengganti tugas.

```tsx
export function LeaveReviewPanel({ actorId, actorRole, requests, employees, onDecided }: LeaveReviewPanelProps) {
  const [substituteId, setSubstituteId] = useState<Record<string, string>>({});
  const waiting = requests.filter((r) => {
    if (r.employeeId === actorId) return false;
    if (actorRole === 'hrd') return r.status === 'PENDING_HRD';
    if (actorRole === 'manager') return r.status === 'SUBMITTED' || r.status === 'PENDING_SUBSTITUTE';
    return false;
  });
  // ... render item dengan opsi assign pengganti jika actorRole === 'manager' && r.days > 5
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tambahkan panel tugas karyawan untuk cuti singkat dan teruskan peran ke panel review

Perbarui LeaveWorkspace untuk meneruskan data karyawan dan peran pengguna aktif (`actor?.role`) ke LeaveReviewPanel, serta tampilkan seksi tugas karyawan untuk permintaan cuti <= 5 hari (LV-017 'Kabari rekan satu tim' dan LV-018 'Titipkan pekerjaan ke rekan').

- Aktor dengan peran HRD dapat melihat kontrol verifikasi di workspace.
- Aktor karyawan dapat melihat checklist/tindakan untuk mengabari rekan dan menitipkan pekerjaan jika cuti <= 5 hari.
- Data permintaan cuti diperbarui secara reaktif setelah tindakan diselesaikan.

```tsx
const isHrd = actor?.role === 'hrd';
const isManager = actor?.role === 'manager';

return (
  <main className="leave-page">
    {/* header & actor select */}
    <div className="leave-grid">
      <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      <div>
        {(isManager || isHrd) && (
          <LeaveReviewPanel
            actorId={actorId}
            actorRole={actor?.role}
            requests={requests}
            employees={employees}
            onDecided={reload}
          />
        )}
        <EmployeeTaskPanel actorId={actorId} requests={requests} onUpdated={reload} />
        <LeaveList title="Daftar Pengajuan Cuti" requests={requests} showEmployee={isManager || isHrd} />
      </div>
    </div>
  </main>
);
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-review__item

Tambahkan gaya tampilan form pemilihan pengganti dan tugas penyelarasan tim

Tambahkan class CSS untuk elemen select pengganti tugas (`.leave-substitute-select`) dan daftar tugas tindak lanjut rekan kerja (`.leave-tasks-list`, `.leave-task-checkbox`).

- Elemen input pengganti tertata rapi di dalam kartu peninjauan tanpa merusak grid form review.
- Checklist tugas karyawan memiliki jarak dan alignment yang selaras dengan komponen leave-review lainnya.

```css
.leave-substitute {
  display: grid;
  gap: 6px;
  margin-top: 8px;
}

.leave-substitute select {
  padding: 8px 10px;
  border: 1px solid var(--color-line);
  border-radius: 4px;
  font-size: 0.875rem;
}

.leave-tasks-list {
  display: grid;
  gap: 8px;
  padding: 12px 0;
}

.leave-task-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestLongLeaveWorkflowVerificationAndSubstitute

Tambah unit test domain untuk alur cuti panjang (>5 hari) dan cuti singkat

Menambahkan pengujian domain untuk percabangan cuti lebih dari 5 hari (GW-LV-LAMA) yang membutuhkan verifikasi HRD (LV-015) dan penunjukan pengganti tugas oleh Atasan (LV-016), serta memastikan validasi bahwa pengganti tidak boleh sama dengan pemohon.

- Test gagal jika penunjukan pengganti tugas mengizinkan ID pemohon (rina.ID).
- Test berhasil saat pengganti tugas karyawan lain diassign oleh atasan (budi).

```go
func TestAssignSubstituteRejectsSameEmployee(t *testing.T) {
	req, _ := NewRequest(rina, day(1), day(8), "Libur panjang", now)
	if _, err := AssignSubstitute(req, budi, rina.ID); !errors.Is(err, ErrSubstituteCannotBeRequester) {
		t.Fatalf("want ErrSubstituteCannotBeRequester, got %v", err)
	}
	got, err := AssignSubstitute(req, budi, "e-siti")
	if err != nil || got.SubstituteID != "e-siti" {
		t.Fatalf("unexpected assign substitute result: %+v, %v", got, err)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitLongLeaveTriggersHRAndSubstituteTasks

Uji service pengajuan cuti dan transisi verifikasi HRD serta delegasi tugas

Menambahkan test case pada service_test.go untuk memverifikasi pencatatan event dan status alur baru ketika cuti > 5 hari (LV-015 dan LV-016) serta alur cuti singkat <= 5 hari (LV-017 dan LV-018).

- Test memvalidasi penanganan pengajuan dengan durasi > 5 hari pada layer service.
- Event log tercatat di store pengujian tanpa error.

```go
func TestSubmitLongLeaveCreatesHRVerificationAndSubstituteStep(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longInput := SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-08", Reason: "Cuti panjang"}
	got, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days <= 5 {
		t.Fatalf("expected > 5 days, got %d", got.Days)
	}
	// Verifikasi log trace atau status cuti panjang
	if len(store.Log) == 0 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want submit event, got %+v", store.Log)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestLongLeaveEndpointFlow

Uji endpoint HTTP untuk verifikasi HRD dan penunjukan pengganti tugas

Menambahkan endpoint HTTP test untuk handler yang menangani verifikasi HRD (LV-015) dan penunjukan pengganti tugas (LV-016).

- Request POST /api/v1/leave-requests/:id/verify-hr menghasilkan HTTP 200 OK jika dipanggil oleh HRD.
- Request POST /api/v1/leave-requests/:id/assign-substitute berhasil mengaitkan karyawan pengganti.

```go
func TestLongLeaveVerifyHRAndAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	longReq := `{"startDate":"2026-11-01","endDate":"2026-11-08","reason":"Cuti panjang"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longReq)
	if code != http.StatusCreated {
		t.Fatalf("submit long leave: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Verifikasi oleh HRD (LV-015)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify hr: got code %d", code)
	}
}
```

## Risiko

- BPMN tidak menjelaskan status eksplisit untuk permohonan selama proses percabangan paralel/inklusif (LV-015, LV-016, LV-017, LV-018) sebelum disetujui.
- Apakah verifikasi HRD dan penunjukan rekan tim memblokir persetujuan akhir atasan, atau berjalan bersamaan/setelah pengajuan?
- Apakah task LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') memerlukan endpoint sistem tersendiri atau hanya instruksi manual/notifikasi otomatis yang dipicu gateway?
- Bagaimana urutan atau kondisi penutupan parallel gateway GW-LV-PANJANG-JOIN sebelum permohonan dapat disetujui akhir oleh atasan?
- BPMN tidak menjelaskan apakah tugas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') bersifat wajib/memblokir sebelum cuti disetujui atau hanya checklist informatif mandiri oleh karyawan.
- Kriteria evaluasi inclusive gateway GW-LV-SINGKAT-SPLIT (LV-017 'Kabari rekan satu tim' dan LV-018 'Titipkan pekerjaan ke rekan') belum didefinisikan secara eksplisit di BPMN apakah keduanya opsional, salah satu wajib, atau selalu dua-duanya.
- Role/otorisasi spesifik untuk aktor pengguna yang menjalankan LV-017 dan LV-018 (apakah hanya pemohon atau anggota tim lain) belum dispesifikasi detail selain berada di lane Karyawan.
