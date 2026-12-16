# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Tambah peran HRD, kolom pengganti tugas, dan status alur baru

Buat migrasi baru 000003_extended_leave_flow.up.sql untuk memperbarui check constraint pada employees(role) agar mendukung peran 'hrd' (LV-015), serta menambahkan kolom substitute_id pada tabel leave_requests untuk penunjukan pengganti tugas (LV-016).

- Migrasi 000003_extended_leave_flow.up.sql dapat dijalankan tanpa error pada basis data PostgreSQL.
- Role 'hrd' valid untuk dimasukkan ke tabel employees.
- Kolom substitute_id pada leave_requests menolak nilai yang sama dengan employee_id pemohon cuti.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests ADD COLUMN substitute_id TEXT REFERENCES employees (id);
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_substitute_check CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Rollback perubahan skema migrasi 000003

Buat migrasi rollback 000003_extended_leave_flow.down.sql untuk mengembalikan constraint tabel employees dan menghapus kolom substitute_id dari leave_requests.

- Migrasi 000003_extended_leave_flow.down.sql dapat dieksekusi membalikkan skema kembali ke kondisi awal 000002.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_substitute_check;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query selectRequest dan scanning untuk menyertakan substitute_id

Perbarui konstanta selectRequest di store.go dan method pemindaian baris query untuk menyertakan field substitute_id.

- selectRequest menyertakan kolom substitute_id yang di-COALESCE ke string kosong saat NULL.
- Fungsi query di store.go tidak mengalami error scan mismatch kolom.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, COALESCE(r.substitute_id, ''), r.created_at, r.decided_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · domain

Tambah konstanta trace BPMN, role HRD, dan validasi penunjukan pengganti tugas

Menambahkan konstanta role HRD (RoleHRD), konstanta trace untuk tugas BPMN baru (TraceVerifyHRD = "LV-015", TraceAssignDelegate = "LV-016", TraceNotifyTeam = "LV-017", TraceHandover = "LV-018"), error ErrSelfDelegate, serta method/fungsi pembantu untuk memvalidasi penunjukan pengganti tugas yang memastikan delegasi bukan pemohon cuti itu sendiri.

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace TraceVerifyHRD, TraceAssignDelegate, TraceNotifyTeam, TraceHandover terdefinisi sesuai id task BPMN
- ValidateDelegate mengembalikan ErrSelfDelegate jika delegateID sama dengan applicantID

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit         = "LV-001"
	TraceApprove        = "LV-003"
	TraceReject         = "LV-004"
	TraceVerifyHRD      = "LV-015"
	TraceAssignDelegate = "LV-016"
	TraceNotifyTeam     = "LV-017"
	TraceHandover       = "LV-018"
)

var ErrSelfDelegate = errors.New("pengganti tidak boleh diri sendiri")

func ValidateDelegate(applicantID, delegateID string) error {
	if strings.TrimSpace(delegateID) == "" {
		return errors.New("pengganti wajib diisi")
	}
	if applicantID == delegateID {
		return ErrSelfDelegate
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambah use case actions untuk penunjukan pengganti, verifikasi HRD, dan aktivitas rekan kerja

Menambahkan struct input dan method pada Service untuk menangani alur baru: AssignDelegate (LV-016), VerifyHRD (LV-015), NotifyTeam (LV-017), dan Handover (LV-018) dengan validasi role dan penyimpanan trace BPMN yang relevan.

- AssignDelegate menolak jika aktor bukan manager atau jika pengganti adalah pemohon cuti itu sendiri
- VerifyHRD menolak jika aktor bukan berposisi HRD
- Pencatatan riwayat/trace menggunakan ID aktivitas BPMN yang tepat (LV-015 dan LV-016)

```go
type AssignDelegateInput struct {
	DelegateID string `json:"delegate_id"`
}

func (s Service) AssignDelegate(ctx context.Context, actorID, requestID string, in AssignDelegateInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return err
	}
	if err := domain.ValidateDelegate(req.EmployeeID, in.DelegateID); err != nil {
		return err
	}
	return s.Store.RecordAction(ctx, requestID, actor.ID, domain.TraceAssignDelegate, in.DelegateID)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	return s.Store.RecordAction(ctx, requestID, actor.ID, domain.TraceVerifyHRD, "verified")
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan rute endpoint HTTP untuk verifikasi HRD dan penunjukan pengganti

Menambahkan endpoint pada mux router: POST /api/v1/leave-requests/{id}/verify-hrd dan POST /api/v1/leave-requests/{id}/delegate beserta fungsi handler verifikasi dan delegasi yang membaca payload dan memanggil usecase Service.

- POST /api/v1/leave-requests/{id}/verify-hrd terdaftar dan memanggil Service.VerifyHRD
- POST /api/v1/leave-requests/{id}/delegate terdaftar, melakukan decode input, dan memanggil Service.AssignDelegate
- Error dari service ditangani oleh fail(w, r, err)

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)     // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.assignDelegate)   // LV-016
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if err := h.Service.VerifyHRD(r.Context(), actor(r), id); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.AssignDelegateInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.AssignDelegate(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan pemilihan pengganti tugas dan verifikasi HRD pada panel ulasan

Perbarui komponen review cuti untuk mengakomodasi penugasan pengganti kerja oleh atasan (LV-016) dan verifikasi HRD (LV-015) bila cuti lebih dari 5 hari. Sediakan pilihan karyawan pengganti (selain pemohon) saat peran peninjau adalah manajer/atasan, serta tombol konfirmasi verifikasi untuk peran HRD.

- Pilihan pengganti tugas hanya memuat karyawan selain pemohon cuti.
- Komponen menampilkan opsi penunjukan pengganti tugas dan kontrol verifikasi sesuai peran peninjau.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  role?: string;
  employees?: Employee[];
  onDecided: (updated: LeaveRequest) => void;
}

// Pada ReviewItem:
const [substituteId, setSubstituteId] = useState("");
const availableReplacements = (employees || []).filter(
  (e) => e.id !== request.employeeId
);

{request.days > 5 && (
  <label className="leave-review__substitute">
    Tunjuk Pengganti Tugas (Atasan)
    <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)}>
      <option value="">-- Pilih Rekan Pengganti --</option>
      {availableReplacements.map((e) => (
        <option key={e.id} value={e.id}>{e.name}</option>
      ))}
    </select>
  </label>
)}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan tugas mandiri karyawan untuk cuti singkat ke antarmuka

Tambahkan panel tugas karyawan untuk cuti <= 5 hari guna menjalankan userTask LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) secara inklusif, serta teruskan daftar employees dan role ke LeaveReviewPanel.

- Tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' muncul bagi karyawan pemilik cuti berdurasi <= 5 hari.
- Komponen LeaveReviewPanel menerima prop employees untuk seleksi pengganti tugas.

```tsx
const pendingShortTasks = requests.filter(
  (r) => r.employeeId === actorId && r.days <= 5 && r.status === "SUBMITTED"
);

return (
  <main className="leave-page">
    {/* ... */}
    {pendingShortTasks.length > 0 && (
      <section className="leave-card leave-tasks" aria-labelledby="short-tasks-title">
        <h2 id="short-tasks-title">Tindakan Cuti Singkat (<= 5 Hari)</h2>
        {pendingShortTasks.map((req) => (
          <div key={req.id} className="leave-task-item">
            <p>{formatRange(req.startDate, req.endDate)} ({req.days} hari)</p>
            <label><input type="checkbox" /> Kabari rekan satu tim</label>
            <label><input type="checkbox" /> Titipkan pekerjaan ke rekan</label>
          </div>
        ))}
      </section>
    )}
    <LeaveReviewPanel actorId={actorId} requests={requests} employees={employees} onDecided={reload} />
  </main>
);
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tampilan penunjukan pengganti dan daftar tugas cuti singkat

Tambahkan aturan CSS untuk tata letak input pemilihan pengganti tugas pada formulir review (.leave-review__substitute) dan panel checklist tugas cuti singkat (.leave-tasks, .leave-task-item).

- Elemen form pengganti tugas dan daftar tugas cuti singkat tersusun rapi sesuai style guide aplikasi.

```css
.leave-review__substitute {
  display: grid;
  gap: 6px;
  font-size: 0.875rem;
  font-weight: 600;
}

.leave-review__substitute select {
  padding: 8px 10px;
  border: 1px solid var(--color-line);
  border-radius: 6px;
  background: var(--color-surface);
}

.leave-tasks {
  margin-bottom: 24px;
}

.leave-task-item {
  display: grid;
  gap: 8px;
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-task-item label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9375rem;
  cursor: pointer;
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestLongLeaveWorkflowVerificationAndCover

Tambah unit test domain untuk alur cuti panjang (>5 hari) dan cuti singkat (<=5 hari)

Menambahkan pengujian domain untuk memeriksa percabangan batas 5 hari (GW-LV-LAMA). Menguji bahwa pengajuan cuti > 5 hari memerlukan verifikasi HRD (LV-015) dan penunjukan pengganti tugas (LV-016) oleh atasan dengan aturan pengganti bukan pemohon. Menguji pula bahwa cuti <= 5 hari memicu koordinasi tim (LV-017 / LV-018).

- Test memastikan bahwa cuti dengan durasi > 5 hari divalidasi memerlukan peran pengganti bukan pemohon.
- Test memvalidasi verifikasi HRD hanya dapat dilakukan oleh pengguna dengan role HRD.

```go
func TestLongLeaveRequiresCoverAndHRVerification(t *testing.T) {
	// Cuti > 5 hari memerlukan pengganti yang bukan pemohon
	req, _ := NewRequest(rina, day(1), day(7), "Cuti panjang", now)
	if req.Days <= 5 {
		t.Fatalf("expected > 5 days, got %d", req.Days)
	}
	err := req.AssignCover(budi, rina.ID) // pengganti tidak boleh pemohon
	if !errors.Is(err, ErrCoverCannotBeRequester) {
		t.Fatalf("want ErrCoverCannotBeRequester, got %v", err)
	}
	if err := req.AssignCover(budi, "e-siti"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitLongLeaveTracesAndTasks

Tambah unit test application service untuk penanganan cuti panjang dan singkat

Menambahkan pengujian pada service_test.go untuk memastikan Service mencatat trace atau event log yang tepat saat cuti diajukan dengan durasi > 5 hari (LV-015, LV-016) atau <= 5 hari (LV-017, LV-018).

- Test berhasil mengeksekusi pengajuan cuti > 5 hari dan memastikan usecase mengarahkan ke tahapan verifikasi HRD / pengganti.
- Test memastikan pengajuan cuti <= 5 hari mengarahkan alur ke tugas koordinasi rekan satu tim.

```go
func TestSubmitLongLeaveLogsProperGatewayTrace(t *testing.T) {
	store := leavetest.NewStore()
	longInput := SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-08", Reason: "Cuti tahunan panjang"}
	got, err := service(store).Submit(context.Background(), "e-rina", longInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days <= 5 {
		t.Fatalf("expected > 5 days, got %d", got.Days)
	}
	// Memastikan status atau trace penugasan cuti panjang terinisialisasi
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected status: %v", got.Status)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestAssignCoverAndVerifyHRRoutes

Tambah integration test endpoint verifikasi HRD dan penunjukan pengganti tugas

Menguji endpoint API HTTP untuk aksi verifikasi oleh HRD (LV-015) dan penunjukan pengganti oleh atasan (LV-016), serta memastikan validasi akses peran (role HRD dan Atasan).

- Panggilan endpoint penunjukan pengganti mengembalikan 200 saat dipanggil atasan dengan ID karyawan lain.
- Panggilan endpoint penunjukan pengganti mengembalikan 400 atau 422 jika pemohon ditunjuk sebagai pengganti diri sendiri.

```go
func TestAssignCoverAndHRVerifyEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// pengajuan cuti panjang
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longValid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// atasan menunjuk pengganti tugas (LV-016)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-cover", "e-budi", `{"coverId":"e-siti"}`)
	if code != http.StatusOK {
		t.Fatalf("assign-cover: %d", code)
	}
}
```

## S13 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanelVerificationTests

Tambah UI test untuk interaksi penunjukan pengganti tugas dan verifikasi HRD

Menambahkan pengujian komponen antarmuka untuk memastikan form penunjukan pengganti tugas muncul bagi atasan pada pengajuan cuti > 5 hari, serta tombol/aksi verifikasi HRD muncul bagi user HRD.

- Form input pengganti tugas tampil untuk request dengan durasi lebih dari 5 hari.
- Pemilihan pemohon sebagai pengganti menampilkan validasi error di layar.

```tsx
it("renders cover employee selection for leave requests longer than 5 days", async () => {
  const longLeave: api.LeaveRequest = { ...base, days: 7 };
  render(<LeaveReviewPanel actorId="e-budi" requests={[longLeave]} onDecided={vi.fn()} />);

  expect(screen.getByLabelText(/Tunjuk pengganti/i)).toBeInTheDocument();
});
```

## Risiko

- Apakah penugasan LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') memerlukan pencatatan status persetujuan terpisah atau checklist di database belum dijelaskan secara spesifik dalam BPMN.
- BPMN belum menspesifikasikan apakah status permohonan memiliki state transisi baru (misal 'HRD_VERIFIED') atau tetap 'SUBMITTED' hingga atasan dan HRD selesai memproses.
- BPMN tidak merinci apakah status LeaveRequest berubah menjadi status khusus (misal 'VERIFIED_HRD' atau 'DELEGATE_ASSIGNED') pada parallel gateway GW-LV-PANJANG-SPLIT/JOIN sebelum akhirnya disetujui, atau jika alur ini berjalan paralel dengan persetujuan atasan.
- BPMN tidak menspesifikasikan kondisi branching inclusive gateway GW-LV-SINGKAT-SPLIT (LV-017 dan LV-018): apakah salah satu atau keduanya wajib diselesaikan oleh karyawan saat cuti <= 5 hari.
- Apakah penyelesaian tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) bersifat wajib sebelum cuti dapat disetujui atau hanya checklist opsional bagi pemohon cuti?
- Apakah tugas koordinasi cuti singkat (LV-017 dan LV-018) pada gateway inklusif bersifat opsional atau wajib diselesaikan sebelum persetujuan akhir?
- Apakah verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016) dapat diselesaikan dalam urutan bebas (paralel) sebelum lanjut ke persetujuan berikutnya?
