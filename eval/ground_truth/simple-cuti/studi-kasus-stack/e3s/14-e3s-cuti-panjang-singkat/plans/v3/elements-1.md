# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_support_hr_and_replacement.up.sql

Tambah peran HRD dan kolom pengganti tugas pada skema database

Buat migrasi baru untuk memperbarui check constraint peran pegawai agar mendukung 'hrd', serta menambahkan kolom `replacement_id` dan `hrd_id` pada tabel `leave_requests` untuk mendukung penunjukan pengganti tugas dan verifikasi oleh HRD.

- Migrasi 000003_support_hr_and_replacement.up.sql dapat dijalankan tanpa galat
- Karyawan dengan role 'hrd' dapat dimasukkan ke tabel employees
- Kolom replacement_id dan hrd_id dapat menyimpan referensi ke employees
- Constraint check_replacement_not_applicant menolak jika replacement_id sama dengan employee_id

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_replacement_not_applicant
    CHECK (replacement_id IS NULL OR replacement_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_support_hr_and_replacement.down.sql

Tambahkan skrip rollback migrasi 000003

Buat migrasi down untuk mengembalikan perubahan kolom dan batasan pada tabel employees dan leave_requests.

- Migrasi 000003_support_hr_and_replacement.down.sql dapat dieksekusi untuk mengembalikan skema ke state migrasi 000002

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_replacement_not_applicant;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS replacement_id,
    DROP COLUMN IF EXISTS hrd_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan store untuk membaca dan menyimpan pengganti tugas serta HRD

Perbarui konstanta selectRequest di adapter postgres agar menyertakan replacement_id dan hrd_id.

- Query selectRequest berhasil mengekstrak replacement_id dan hrd_id
- Pemanggilan Store yang membaca leave request tidak mengembalikan error scan

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.replacement_id, ''), COALESCE(r.hrd_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Tambahkan peran HRD, status, error, dan konstanta trace BPMN baru pada domain

Definisikan konstanta RoleHRD ('hrd'), konstanta trace BPMN (TraceVerifyHRD = 'LV-015', TraceAssignCover = 'LV-016', TraceNotifyTeam = 'LV-017', TraceHandover = 'LV-018'), error terkait penunjukan pengganti tugas (ErrInvalidCover, ErrUnauthorizedRole), serta field dan method domain untuk verifikasi HRD dan penunjukan pengganti tugas yang memastikan pengganti bukan pemohon.

- Konstanta RoleHRD bernilai 'hrd' terdefinisi.
- TraceVerifyHRD bernilai 'LV-015' dan TraceAssignCover bernilai 'LV-016' terdefinisi.
- Validasi penunjukan pengganti tugas menghasilkan ErrInvalidCover bila cover employee ID sama dengan employee ID pemohon.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit      = "LV-001"
	TraceApprove     = "LV-003"
	TraceReject      = "LV-004"
	TraceVerifyHRD   = "LV-015"
	TraceAssignCover = "LV-016"
	TraceNotifyTeam  = "LV-017"
	TraceHandover    = "LV-018"
)

var (
	ErrInvalidCover     = errors.New("pengganti tugas tidak boleh pemohon sendiri")
	ErrHRDOnly          = errors.New("hanya HRD yang dapat memverifikasi")
	ErrManagerOnly      = errors.New("hanya atasan yang dapat menunjuk pengganti")
)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method use case untuk verifikasi HRD, penunjukan pengganti, pemberitahuan rekan, dan serah terima pekerjaan

Perluas struct Service dan interface-nya dengan method VerifyHRD(ctx, actorID, requestID), AssignCover(ctx, actorID, requestID, coverEmployeeID), NotifyTeam(ctx, actorID, requestID), dan HandoverTask(ctx, actorID, requestID, note). Validasi role masing-masing aktor (HRD untuk LV-015, Atasan/Manager untuk LV-016, Pemohon untuk LV-017/LV-018) dan simpan jejak trace BPMN ke store/leave_events.

- AssignCover menolak request jika CoverEmployeeID sama dengan req.EmployeeID dengan error ErrInvalidCover.
- VerifyHRD hanya dapat dieksekusi oleh aktor dengan RoleHRD.
- Event tersimpan dengan trace tag LV-015 dan LV-016 pada masing-masing aksi.

```go
type AssignCoverInput struct {
	CoverEmployeeID string `json:"cover_employee_id"`
}

func (s Service) AssignCover(ctx context.Context, actorID, requestID string, in AssignCoverInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleManager {
		return domain.ErrManagerOnly
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return err
	}
	if in.CoverEmployeeID == req.EmployeeID {
		return domain.ErrInvalidCover
	}
	return s.Store.AssignCover(ctx, requestID, in.CoverEmployeeID, domain.TraceAssignCover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.Register

Daftarkan endpoint HTTP baru untuk alur LV-015 hingga LV-018

Tambahkan routing HTTP pada `Register(mux *http.ServeMux)`: `POST /api/v1/leave-requests/{id}/verify-hrd` (LV-015), `POST /api/v1/leave-requests/{id}/assign-cover` (LV-016), `POST /api/v1/leave-requests/{id}/notify-team` (LV-017), dan `POST /api/v1/leave-requests/{id}/handover` (LV-018), beserta handler methods pembantunya.

- `POST /api/v1/leave-requests/{id}/assign-cover` terdaftar dan mengembalikan status 200 saat berhasil.
- `POST /api/v1/leave-requests/{id}/verify-hrd` terdaftar dan mengembalikan status 200 saat berhasil diverifikasi HRD.
- Error domain seperti ErrInvalidCover dipetakan secara tepat oleh fungsi `fail`.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)     // LV-015
mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-cover", h.assignCover) // LV-016
mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)   // LV-017
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)       // LV-018

func (h Handler) assignCover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.AssignCoverInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.AssignCover(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Cover assigned"})
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui workspace untuk mendukung peran HRD dan pemisahan alur cuti panjang serta singkat

Sesuaikan peran pengguna (mendukung HRD selain manajer dan karyawan) dan tampilkan daftar tugas berdasarkan jalur BPMN baru: verifikasi HRD (LV-015), penunjukan pengganti oleh atasan (LV-016), serta koordinasi rekan tim untuk cuti singkat (LV-017 dan LV-018).

- Aktor dengan peran HRD dapat melihat tugas verifikasi yang dialokasikan ke HRD.
- Aktor manajer/atasan dapat melihat permintaan yang memerlukan penunjukan pengganti.
- Karyawan dapat melihat status tindak lanjut untuk tugas cuti singkat maupun cuti panjang.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const isManager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* header & actor selector */}
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        <div className="leave-workspace__panels">
          {(isManager || isHrd) && (
            <LeaveReviewPanel
              actorId={actorId}
              actorRole={actor?.role}
              requests={requests}
              employees={employees}
              onDecided={reload}
            />
          )}
          <LeaveList title="Semua Permintaan" requests={requests} showEmployee={isManager || isHrd} />
        </div>
      </div>
    </main>
  );
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Tambahkan aksi verifikasi HRD, penunjukan pengganti tugas, dan tugas koordinasi rekan

Perbarui komponen peninjauan agar menangani userTask LV-015 (Verifikasi oleh HRD), LV-016 (Tunjuk pengganti tugas oleh Atasan dengan memilih karyawan lain), serta aksi koordinasi karyawan (LV-017 dan LV-018).

- Atasan tidak dapat memilih pemohon cuti sebagai pengganti tugas (LV-016).
- Form menampilkan opsi verifikasi untuk lane HRD jika cuti > 5 hari (LV-015).
- Tugas koordinasi tim (LV-017, LV-018) dapat diakses jika cuti <= 5 hari.

```tsx
export function ReviewItem({ actorId, actorRole, request, employees, onDecided }: ReviewItemProps) {
  const [substituteId, setSubstituteId] = useState("");
  const eligibleSubstitutes = employees.filter((e) => e.id !== request.employeeId);
  const isLongLeave = request.days > 5;

  return (
    <li className="leave-review__item">
      <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
      {isLongLeave && actorRole === "manager" && (
        <label className="leave-substitute-picker">
          Tunjuk pengganti tugas
          <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
            <option value="">Pilih karyawan pengganti...</option>
            {eligibleSubstitutes.map((emp) => (
              <option key={emp.id} value={emp.id}>{emp.name}</option>
            ))}
          </select>
        </label>
      )}
      {/* Aksi Verifikasi HRD atau Persetujuan Atasan */}
    </li>
  );
}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tampilan pemilih pengganti tugas dan status badge verifikasi HRD

Tambahkan aturan CSS untuk kontrol dropdown pengganti tugas (`.leave-substitute-picker`) dan badge status baru terkait verifikasi HRD maupun koordinasi rekan tim.

- Dropdown pengganti tugas ditampilkan rapi dengan spasi dan border yang konsisten.
- Badge status baru dirender sesuai warna tema aplikasi tanpa merusak layout tabel.

```css
.leave-substitute-picker {
  display: grid;
  gap: 6px;
  font-size: 0.875rem;
  font-weight: 500;
  margin-top: 8px;
}

.leave-substitute-picker select {
  padding: 8px 10px;
  border: 1px solid var(--color-line);
  border-radius: 6px;
  background: var(--color-surface);
}

.leave-status--hr-verified {
  color: var(--color-accent);
  background: var(--color-accent-bg, rgba(0, 120, 212, 0.1));
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestLongLeaveWorkflowAndAssignments

Tambahkan unit test domain untuk alur cuti panjang (>5 hari) dan pendek (<=5 hari)

Menambahkan pengujian domain untuk validasi aturan cabang GW-LV-LAMA (>5 hari), penunjukan pengganti tugas (LV-016) yang memverifikasi bahwa pengganti bukan pemohon sendiri, verifikasi HRD (LV-015), serta tugas pemberitahuan/penitipan tugas rekan (LV-017, LV-018).

- TestDelegateTaskMustNotBeRequester memverifikasi kegagalan jika pengganti tugas sama dengan pemohon
- Test berhasil saat pengganti tugas adalah karyawan yang berbeda
- Pengujian memverifikasi perhitungan hari cuti yang membedakan alur > 5 hari dan <= 5 hari

```go
func TestDelegateTaskMustNotBeRequester(t *testing.T) {
	req, _ := NewRequest(rina, day(10), day(18), "Cuti panjang", now)
	if req.Days <= 5 {
		t.Fatalf("expected > 5 days, got %d", req.Days)
	}
	err := req.AssignDelegate(budi, rina.ID, now)
	if !errors.Is(err, ErrInvalidDelegate) {
		t.Fatalf("want ErrInvalidDelegate when assigning requester, got %v", err)
	}
	err = req.AssignDelegate(budi, "e-siti", now)
	if err != nil {
		t.Fatalf("unexpected error assigning delegate: %v", err)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitLongLeaveTracesAndActions

Tambahkan unit test service layer untuk tugas LV-015, LV-016, LV-017, dan LV-018

Menambahkan pengujian service untuk eksekusi aksi verifikasi HRD (LV-015), penunjukan pengganti tugas oleh Atasan (LV-016), serta aksi kabari rekan (LV-017) dan titip pekerjaan (LV-018) dengan memastikan event audit trace tercatat dengan benar di store.

- Aksi verifikasi HRD menghasilkan event trace LV-015 di store.Log
- Aksi penunjukan pengganti tugas oleh Atasan menghasilkan event trace LV-016 di store.Log
- Validasi wewenang peran (HRD vs Atasan) diverifikasi

```go
func TestLongLeaveVerificationAndDelegateService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// submit cuti > 5 hari
	req, err := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-18", Reason: "Libur panjang"})
	if err != nil {
		t.Fatalf("submit: %v", err)
	}
	err = svc.VerifyHRD(context.Background(), "e-hrd", req.ID)
	if err != nil {
		t.Fatalf("verify HRD: %v", err)
	}
	err = svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-siti")
	if err != nil {
		t.Fatalf("assign delegate: %v", err)
	}
	if len(store.Log) < 3 || store.Log[1].Trace != "LV-015" || store.Log[2].Trace != "LV-016" {
		t.Fatalf("traces LV-015 and LV-016 not found in log: %+v", store.Log)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestLongLeaveHTTPFlow

Tambahkan integration test HTTP handler untuk alur cuti baru

Menguji endpoint API HTTP untuk verifikasi HRD (/api/v1/leave-requests/:id/verify-hrd) dan penunjukan tugas pengganti (/api/v1/leave-requests/:id/assign-delegate) dengan payload serta autentikasi role pengguna yang sesuai.

- POST /api/v1/leave-requests/:id/verify-hrd mengembalikan status 200 OK saat dipanggil HRD
- POST /api/v1/leave-requests/:id/assign-delegate mengembalikan status 200 OK dengan payload delegasi valid
- Memanggil assign-delegate dengan ID pemohon sendiri mengembalikan status error 400 Bad Request

```go
func TestLongLeaveHTTPWorkflow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-10","endDate":"2026-11-18","reason":"Acara panjang"}`)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify hrd: %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-delegate", "e-budi", `{"delegateId":"e-siti"}`)
	if code != http.StatusOK {
		t.Fatalf("assign delegate: %d %v", code, body)
	}
}
```

## Risiko

- Bagaimana transisi status detail untuk alur paralel HRD dan Atasan (LV-015 dan LV-016) serta tugas Karyawan (LV-017 dan LV-018) belum didefinisikan statusnya dalam BPMN.
- Apakah penugasan 'Titipkan pekerjaan ke rekan' (LV-018) memerlukan kolom persetujuan atau catatan khusus di database belum dinyatakan di BPMN.
- BPMN tidak menspesifikasikan apakah inclusive gateway GW-LV-SINGKAT-SPLIT mewajibkan salah satu atau kedua task (LV-017 dan LV-018) sebelum pengajuan dapat dilanjutkan.
- BPMN tidak mendefinisikan secara eksplisit status transisi LeaveRequest setelah verifikasi HRD dan penunjukan pengganti tugas dilakukan apakah status berubah menjadi IN_REVIEW atau tetap SUBMITTED.
- Apakah tugas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') merupakan checklist mandiri pemohon cuti atau membutuhkan konfirmasi terpisah dari rekan kerja di sistem?
- Apakah peran 'hrd' sudah didefinisikan pada backend/auth model saat ini atau perlu penambahan peran baru?
- Kriteria kondisi inklusif gateway GW-LV-SINGKAT-SPLIT (apakah salah satu atau kedua task LV-017 dan LV-018 wajib dilakukan) tidak didefinisikan secara eksplisit di BPMN.
- Siapa yang memvalidasi bahwa LV-017 dan LV-018 sudah selesai sebelum proses menuju GW-LV-LAMA-MERGE tidak ditentukan pada spesifikasi BPMN.
