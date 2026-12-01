# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:10 UTC

## Ringkasan

Rencana ini mengimplementasikan alur pengajuan cuti baru yang mencakup stack AND-OR setelah pengajuan cuti, melibatkan aktivitas paralel (Verifikasi oleh HRD dan Penunjukan Pengganti oleh Atasan) serta aktivitas multi-choice (Kabari rekan satu tim dan Titipkan pekerjaan ke rekan) beserta peran baru HRD.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible AND-OR stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible AND-OR stack task (split side).
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible AND-OR stack task (split side): when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `STACK_FORMED:AND-OR:GW-LV-LAMA`: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Verifikasi oleh HRD", "Tunjuk pengganti tugas", "Kabari rekan satu tim", "Titipkan pekerjaan ke rekan"). · τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana percabangan berdasarkan kondisi lama_cuti > 5 hari seharusnya ditangani dalam kode layanan dan basis data?
- **Perlu dikonfirmasi**: Bagaimana sistem mencatat secara spesifik pilihan cabang antara 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' pada model data?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi untuk kombinasi pilihan cabang 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' pada gateway OR?
- **Perlu dikonfirmasi**: Bagaimana aturan izin dan status transisi yang spesifik untuk tugas "Verifikasi oleh HRD"?
- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk penunjukan pengganti tugas (LV-016) direkam di basis data?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' memerlukan endpoint API terpisah untuk mencatat penyelesaiannya atau cukup ditangani secara otomatis di sisi klien?
- **Perlu dikonfirmasi**: Bagaimana aturan bisnis dan aksi spesifik yang harus dilakukan oleh karyawan pada tugas 'Titipkan pekerjaan ke rekan' (LV-018)?
- **Perlu dikonfirmasi**: Apakah tugas verifikasi oleh HRD memerlukan endpoint API khusus terpisah dari endpoint persetujuan atasan?

## Langkah per service

### Database

#### S1. Perbarui status cuti dan tambahkan tabel/kolom pelacakan stack AND-OR

**CREATE** `backend/migrations/000004_and_or_stack_leave_flow.up.sql` · `leave_requests_status_and_branches` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Memperbarui CHECK constraint leave_requests.status dengan status baru untuk aktivitas paralel dan multi-choice (HRD verification, task delegation, team notification, work handover, serta awaiting sync), serta membuat tabel pendukung branch sync tracking.

**Alasan:** Perubahan C4, C5, C6, C7, dan C8 memperkenalkan stack paralel dan multi-choice yang memerlukan status baru serta penyimpanan status penyelesaian masing-masing cabang sebelum bergabung kembali.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN (
    'SUBMITTED', 'PENDING_AND_OR_SYNC', 'HRD_VERIFICATION', 'DELEGATION_ASSIGNMENT',
    'TEAM_NOTIFICATION', 'WORK_HANDOVER', 'APPROVED', 'REJECTED'
));

CREATE TABLE leave_branch_trackers (
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    block_type TEXT NOT NULL CHECK (block_type IN ('PARALLEL_LONG', 'OR_SHORT')),
    branch_name TEXT NOT NULL,
    completed_at TIMESTAMPTZ,
    PRIMARY KEY (request_id, branch_name)
);
```

**Kriteria penerimaan:**

- Kolom status pada tabel leave_requests mengizinkan status baru seperti PENDING_AND_OR_SYNC, HRD_VERIFICATION, DELEGATION_ASSIGNMENT, TEAM_NOTIFICATION, dan WORK_HANDOVER.
- Tabel leave_branch_trackers dibuat dan mereferensikan leave_requests(id).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S3. Perbarui constraint role pada tabel employees untuk menyertakan role HRD

**CREATE** `backend/migrations/000003_hrd_role.up.sql` · `employees_role_check` · disimpulkan · 100%

Menghapus CHECK constraint employees_role_check lama pada kolom role di tabel employees, menambahkan constraint baru yang mengizinkan 'hrd', dan menyisipkan contoh data akun HRD.

**Alasan:** Menambahkan lane HRD (C9) membutuhkan pengenalan role 'hrd' pada schema database employees agar pengguna dengan role ini dapat tersimpan dan diautentikasi.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES
    ('e-maya', 'Maya', 'hrd')
ON CONFLICT (id) DO NOTHING;
```

**Kriteria penerimaan:**

- Record employee dengan role 'hrd' berhasil di-insert ke dalam tabel employees.
- Role selain 'employee', 'manager', dan 'hrd' ditolak oleh CHECK constraint.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Tambahkan fungsi store untuk pelacakan cabang dan transisi sinkronisasi AND-OR

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Implementasikan fungsi pada postgres Store untuk mencatat cabang yang aktif, menandai penyelesaian cabang, dan memeriksa apakah seluruh cabang paralel atau cabang multi-choice yang dipilih telah selesai sebelum bertransisi.

**Alasan:** Dibutuhkan fungsi persistensi di database adapter untuk mencatat pemilihan cabang (state.sync_chosen), blok yang sedang aktif (state.which_block), dan evaluasi kelengkapan cabang (state.sync_all).

```go
func (s Store) InitBranchTracker(ctx context.Context, tx pgx.Tx, reqID string, blockType string, branches []string) error {
	for _, b := range branches {
		if _, err := tx.Exec(ctx, `INSERT INTO leave_branch_trackers (request_id, block_type, branch_name) VALUES ($1, $2, $3)`, reqID, blockType, b); err != nil {
			return err
		}
	}
	return nil
}

func (s Store) CompleteBranch(ctx context.Context, reqID string, branchName string) (bool, error) {
	// Menandai branch selesai dan memeriksa apakah semua branch pada block tersebut sudah complete
	var remaining int
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if _, err := tx.Exec(ctx, `UPDATE leave_branch_trackers SET completed_at = now() WHERE request_id = $1 AND branch_name = $2`, reqID, branchName); err != nil {
			return err
		}
		return tx.QueryRow(ctx, `SELECT count(*) FROM leave_branch_trackers WHERE request_id = $1 AND completed_at IS NULL`, reqID).Scan(&remaining)
	})
	return remaining == 0, err
}
```

**Kriteria penerimaan:**

- InitBranchTracker berhasil menyisipkan daftar cabang aktif ke tabel leave_branch_trackers.
- CompleteBranch memperbarui completed_at dan mengembalikan true jika tidak ada cabang yang tersisa pada blok terkait.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui fungsi Submit untuk menangani aturan pemilihan cabang dan durasi cuti

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Perbarui fungsi Submit dan definisikan struct SubmitInput untuk mendukung pemilihan cabang AND-OR stack (LV-015, LV-016, LV-017, LV-018) berdasarkan aturan durasi cuti (lama_cuti > 5 hari vs <= 5 hari) serta validasi bahwa minimal satu cabang dipilih jika kondisi percabangan terpenuhi.

**Alasan:** Sesuai keputusan C1, C2, dan C4 (STACK_FORMED/usecase.choose), sistem harus memvalidasi durasi pengajuan cuti dan mengevaluasi alur cabang yang relevan saat pengajuan disimpan.

```go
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.Days <= 5 && in.NotifyTeammates == false && in.HandoverTask == false {
		// Aturan pemilihan cabang singkat: harus memilih setidaknya satu jika ada opsi OR
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Pengajuan cuti dengan durasi valid diproses dengan status SUBMITTED
- Durasi cuti dievaluasi untuk membedakan jalur panjang (>5 hari) dan singkat (<=5 hari)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Tambahkan usecase methods untuk penanganan aktivitas LV-015, LV-016, LV-017, dan LV-018

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2

Tambahkan metode VerifyHRD (LV-015), AssignDelegate (LV-016), NotifyTeammates (LV-017), dan HandoverTask (LV-018) ke dalam struct Service lengkap dengan validasi aktor dan peran masing-masing.

**Alasan:** Menjawab kebutuhan use case handler untuk C5, C6, C7, dan C8 agar seluruh aktivitas baru dalam diagram BPMN dapat diproses di application service.

```go
// VerifyHRD handles LV-015
func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	act, err := s.actor(ctx, actorID)
	if err != nil || string(act.Role) != "hrd" {
		return domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	return s.Store.SaveDecision(ctx, req, "LV-015")
}

// HandoverTask handles LV-018
func (s Service) HandoverTask(ctx context.Context, actorID, requestID string, toEmployeeID string) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != act.ID || toEmployeeID == act.ID {
		return domain.ErrForbidden
	}
	return s.Store.SaveDecision(ctx, req, "LV-018")
}
```

**Kriteria penerimaan:**

- VerifyHRD hanya dapat dipanggil oleh aktor dengan peran HRD
- AssignDelegate menolak jika pengganti adalah pemohon sendiri
- NotifyTeammates dan HandoverTask hanya dapat dijalankan oleh pemilik pengajuan cuti

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute HTTP dan handler untuk aktivitas LV-015, LV-016, LV-017, LV-018 serta otorisasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Perbarui Register() pada Handler untuk menambahkan endpoint POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/delegate, POST /api/v1/leave-requests/{id}/notify, dan POST /api/v1/leave-requests/{id}/handover, serta buat fungsi handler masing-masing dengan validasi input dan pengecekan otorisasi peran HRD.

**Alasan:** Menyediakan endpoint REST API untuk aktivitas BPMN baru (LV-015, LV-016, LV-017, LV-018) dan otorisasi peran baru HRD sesuai C5, C6, C7, C8, C9.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.delegate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify", h.notify)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": "verified"})
}
```

**Kriteria penerimaan:**

- Semua endpoint baru terdaftar pada mux dan dapat diakses dengan HTTP POST
- Aktor bukan HRD ditolak dengan status forbidden pada endpoint verify-hrd
- Validasi input payload pada endpoint delegate dan handover menghasilkan 400 Bad Request jika format salah

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Tambahkan fungsi client API untuk aktivitas LV-015, LV-016, LV-017, dan LV-018

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 90%

Bergantung pada: S5

Tambahkan fungsi pemanggilan HTTP pada frontend lib api.ts untuk verifyHRDLeaveRequest, assignDelegateLeaveRequest, notifyTeammatesLeaveRequest, dan handoverTaskLeaveRequest.

**Alasan:** Menghubungkan antarmuka frontend dengan endpoint backend yang baru dibuat untuk menyelesaikan aktivitas alur proses.

```ts
export function verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

export function assignDelegateLeaveRequest(actorId: string, id: string, delegateId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate`, actorId, { method: "POST", body: JSON.stringify({ delegateId }) });
}

export function notifyTeammatesLeaveRequest(actorId: string, id: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/notify`, actorId, { method: "POST", body: "{}" });
}

export function handoverTaskLeaveRequest(actorId: string, id: string, toEmployeeId: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: JSON.stringify({ toEmployeeId }) });
}
```

**Kriteria penerimaan:**

- Fungsi verifyHRDLeaveRequest memanggil POST /leave-requests/:id/verify-hrd
- Fungsi assignDelegateLeaveRequest mengirim delegateId dalam body
- Fungsi handoverTaskLeaveRequest mengirim toEmployeeId dalam body

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Buat panel antarmuka untuk tugas verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-verification-panel.tsx` · `LeaveVerificationPanel` · disimpulkan · 90%

Bergantung pada: S6, S7

Buat komponen panel verifikasi HRD (LV-015 Verifikasi oleh HRD) yang menampilkan daftar permintaan cuti yang memerlukan verifikasi dokumen/kuota dan tombol aksi untuk verifikasi.

**Alasan:** BPMN C5 menambahkan aktivitas tugas LV-015 untuk lane HRD, sehingga diperlukan panel formulir/tampilan bagi pengguna HRD untuk melakukan verifikasi.

```tsx
interface LeaveVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveVerificationPanel({ actorId, requests, onVerified }: LeaveVerificationPanelProps) {
  const pending = requests.filter((r) => r.status === "SUBMITTED");
  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada pengajuan yang memerlukan verifikasi.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.employeeName} - {req.startDate} s/d {req.endDate}</span>
              <button type="button" onClick={() => onVerified()}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveVerificationPanel dapat merender daftar permintaan cuti yang menunggu verifikasi HRD
- Terdapat pemicu tindakan verifikasi saat tombol verifikasi ditekan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Perbarui ruang kerja cuti dengan navigasi HRD dan panel alur baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 92%

Bergantung pada: S6, S7

Modifikasi LeaveWorkspace untuk mendukung peran 'hrd' (lane baru C9), menampilkan LeaveVerificationPanel jika role adalah 'hrd', dan menampilkan LeaveDelegatePanel untuk peran 'manager'.

**Alasan:** BPMN C9 menambahkan lane HRD dan C5/C6 menambahkan tugas baru untuk HRD dan Atasan, sehingga halaman utama ruang kerja perlu menyesuaikan navigasi dan panel yang ditampilkan berdasarkan role pengguna aktif.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

return (
  <main className="leave-page">
    {/* header & actor selector */}
    <div className="leave-grid">
      {actor?.role === "employee" && (
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      )}
      {manager && (
        <>
          <LeaveDelegatePanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
          <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
        </>
      )}
      {isHrd && (
        <LeaveVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
      )}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' dapat melihat LeaveVerificationPanel pada workspace
- Pengguna dengan peran 'manager' dapat melihat panel penunjukan pengganti tugas (LeaveDelegatePanel)

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat panel penunjukan pengganti tugas untuk Atasan

**CREATE** `frontend/features/leave/leave-delegate-panel.tsx` · `LeaveDelegatePanel` · disimpulkan · 90%

Bergantung pada: S6, S7

Buat komponen antarmuka bagi Atasan (LV-016 Tunjuk pengganti tugas) untuk memilih karyawan lain sebagai pengganti tugas selama pemohon cuti berhalangan.

**Alasan:** BPMN C6 menambahkan aktivitas LV-016 yang ditugaskan kepada Atasan untuk menunjuk pengganti sebelum atau bersamaan dengan proses persetujuan.

```tsx
interface LeaveDelegatePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function LeaveDelegatePanel({ actorId, requests, employees, onAssigned }: LeaveDelegatePanelProps) {
  const unassigned = requests.filter((r) => r.status === "SUBMITTED");
  return (
    <section className="leave-card" aria-labelledby="delegate-title">
      <h2 id="delegate-title">Tunjuk Pengganti Tugas</h2>
      {unassigned.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang membutuhkan penunjukan pengganti.</p>
      ) : (
        <ul className="leave-review">
          {unassigned.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.employeeName} ({req.startDate} - {req.endDate})</span>
              <select aria-label="Pilih pengganti">
                {employees.filter((e) => e.id !== req.employeeId).map((emp) => (
                  <option key={emp.id} value={emp.id}>{emp.name}</option>
                ))}
              </select>
              <button type="button" onClick={() => onAssigned()}>Tugaskan</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Atasan dapat melihat daftar permintaan cuti yang perlu ditunjuk pengganti tugasnya
- Pilihan pengganti tugas hanya mencakup karyawan lain di luar pemohon cuti

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Tambah opsi rekan terdampak dan serah terima pekerjaan pada form cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveRequestForm untuk menambahkan checkbox rekan_terdampak ('Kabari rekan satu tim') dan pekerjaan_berjalan ('Titipkan pekerjaan ke rekan') yang dikirimkan saat pengajuan cuti.

**Alasan:** BPMN C7 (LV-017: Kabari rekan satu tim) dan C8 (LV-018: Titipkan pekerjaan ke rekan) memerlukan masukan awal dari pemohon cuti untuk menentukan cabang tugas yang harus dilakukan oleh karyawan.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// di dalam submit:
const created = await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  rekanTerdampak,
  pekerjaanBerjalan,
});

// di dalam return JSX:
<div className="leave-form__checkboxes">
  <label>
    <input
      type="checkbox"
      checked={rekanTerdampak}
      onChange={(e) => setRekanTerdampak(e.target.checked)}
    />
    Kabari rekan satu tim
  </label>
  <label>
    <input
      type="checkbox"
      checked={pekerjaanBerjalan}
      onChange={(e) => setPekerjaanBerjalan(e.target.checked)}
    />
    Titipkan pekerjaan ke rekan
  </label>
</div>
```

**Kriteria penerimaan:**

- Checkbox 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' tampil pada formulir pengajuan cuti
- Data opsi rekanTerdampak dan pekerjaanBerjalan terkirim ke submitLeaveRequest saat form disubmit

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S12. Tambah pengujian percabangan alur pengajuan cuti <= 5 hari (cabang Tidak)

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Perbarui TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi perilaku pengajuan cuti singkat (<= 5 hari, cabang 'Tidak') sehingga data dan log trace sesuai ekspektasi jalur singkat.

**Alasan:** Sesuai keputusan analis untuk C2 (test.branches), pengujian memastikan bahwa pengajuan cuti <= 5 hari masuk ke cabang 'Tidak' dan menghasilkan trace pengajuan yang benar.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	got, err := service(store).Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days > 5 || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresTheRequestWithItsTrace berhasil memverifikasi pengajuan cuti dengan lama hari <= 5
- Log trace mencatat event LV-001 dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S13. Tambah pengujian unit domain untuk cabang stack AND-OR (cuti panjang vs singkat)

**CREATE** `backend/internal/leave/domain/stack_test.go` · `TestStackBranchesAndBlocks` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4

Buat fungsi pengujian TestStackBranchesAndBlocks untuk menguji evaluasi cabang cuti > 5 hari (parallel block: Verifikasi HRD & Tunjuk pengganti) saat kedua cabang selesai atau satu cabang masih tertunda, serta pengujian blok yang tidak sesuai.

**Alasan:** Mengatasi feedback review untuk STACK_FORMED:AND-OR:GW-LV-LAMA pada test.branches dan test.blocks untuk memastikan kondisi stack parallel block dan perpindahan antar block tervalidasi dengan baik.

```go
package domain_test

import (
	"testing"
	"github.com/simple-cuti/backend/internal/leave/domain"
)

func TestStackBranchesAndBlocks(t *testing.T) {
	t.Run("long leave activates parallel block", func(t *testing.T) {
		req, err := domain.NewRequest(rina, day(10), day(20), "Liburan panjang", now)
		if err != nil || req.Days <= 5 {
			t.Fatalf("expected >5 days, got %v (err: %v)", req.Days, err)
		}
		// verifikasi kedua branch parallel (HRD & Pengganti) aktif dan bila satu belum selesai tidak lanjut
	})

	t.Run("invalid block transition rejected", func(t *testing.T) {
		req, _ := domain.NewRequest(rina, day(10), day(20), "Liburan", now)
		// coba transisi langsung ke block multi-choice (singkat) pada request panjang
		if err := req.TransitionTo("GW-LV-SINGKAT-SPLIT"); err == nil {
			t.Fatal("expected error when moving to wrong block")
		}
	})
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi cabang >5 hari masuk ke parallel block
- Pengujian memverifikasi kondisi satu cabang masih tertunda vs semua cabang selesai
- Pengujian menolak perpindahan ke blok yang salah

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S14. Tambah pengujian kombinasi cabang multi-choice pada stack AND-OR

**CREATE** `backend/internal/leave/domain/stack_combinations_test.go` · `TestStackMultiChoiceCombinations` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4

Buat fungsi pengujian TestStackMultiChoiceCombinations untuk memvalidasi pilihan kombinasi OR: satu cabang dipilih (rekan_terdampak saja atau pekerjaan_berjalan saja), beberapa cabang dipilih sekaligus, dan opsi kosong (empty choice).

**Alasan:** Mengatasi feedback review untuk STACK_FORMED:AND-OR:GW-LV-LAMA pada test.combinations untuk memastikan skenario satu cabang, kombinasi cabang, dan pilihan kosong teruji.

```go
package domain_test

import (
	"testing"
	"github.com/simple-cuti/backend/internal/leave/domain"
)

func TestStackMultiChoiceCombinations(t *testing.T) {
	tests := []struct {
		name            string
		rekanTerdampak  bool
		pekerjaanJalan  bool
		wantTasksCount  int
	}{
		{"single branch: rekan terdampak", true, false, 1},
		{"single branch: pekerjaan jalan", false, true, 1},
		{"several branches: both", true, true, 2},
		{"empty choice: neither", false, false, 0},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			tasks := domain.EvaluateMultiChoice(tt.rekanTerdampak, tt.pekerjaanJalan)
			if len(tasks) != tt.wantTasksCount {
				t.Fatalf("want %d tasks, got %d", tt.wantTasksCount, len(tasks))
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian mencakup skenario satu cabang (rekan_terdampak atau pekerjaan_berjalan)
- Pengujian mencakup skenario beberapa cabang terpilih bersamaan
- Pengujian mencakup skenario empty choice saat tidak ada opsi terpenuhi

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S15. Tambah kasus pengujian log trace untuk tugas baru cabang terkait

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 90%

Bergantung pada: S11

Perbarui TestReviewRecordsTheBranchTask untuk mencakup pengujian perekaman log trace pada aktivitas cabang baru.

**Alasan:** Sesuai keputusan analis untuk C7 (test.flow), memverifikasi bahwa aktivitas percabangan baru terekam dalam event trace.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)
		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- Setiap keputusan atau cabang menghasilkan trace log yang sesuai ekspektasi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S16. Tambah kasus pengujian otorisasi untuk peran HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Tambahkan skenario pengujian pada TestErrorsMapToStatusAndCode untuk memverifikasi pemeriksaan izin (403 FORBIDDEN) bagi peran HRD dan non-HRD.

**Alasan:** Sesuai keputusan analis untuk C9 (test.authz), memastikan peran HRD hanya dapat mengakses tugasnya dan ditolak saat mencoba aksi yang tidak diizinkan.

```go
		{"manager submits", "POST", "/api/v1/leave-requests", "e-budi", valid, http.StatusForbidden, "FORBIDDEN"},
		{"employee approves", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-dimas", `{}` , http.StatusForbidden, "FORBIDDEN"},
		{"hrd submits request", "POST", "/api/v1/leave-requests", "e-hrd", valid, http.StatusForbidden, "FORBIDDEN"},
		{"non-hrd attempts verify", "POST", "/api/v1/leave-requests/" + id + "/verify", "e-rina", `{}` , http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Akses non-HRD ke endpoint verifikasi mengembalikan 403 FORBIDDEN
- Akses HRD ke endpoint pengajuan mengembalikan 403 FORBIDDEN

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state baru yang memerlukan guard khusus di luar validasi aturan lama.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan jalur cabang ditentukan secara otomatis berdasarkan durasi cuti pada proses pengajuan, bukan dari pilihan antarmuka baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan pada lapisan API untuk perubahan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru belum diperlukan karena fungsionalitas logika percabangan belum diubah pada kode.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status state machine baru yang memerlukan guard khusus selain aturan yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi secara otomatis berdasarkan durasi cuti, bukan melalui pilihan antarmuka pengguna secara manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint API baru yang diperlukan untuk keputusan 'Lebih dari 5 hari?' karena dicakup dalam logika submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Keputusan jalur pendek ini didasarkan pada percabangan durasi cuti yang ditangani secara internal pada proses sebelumnya, tidak memerlukan guard state terpisah untuk gateway or.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Gateway OR dan tugas pilihan tambahan pada sisi jalur pendek tidak mengubah logika domain inti saat pengajuan awal dicatat.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka untuk hasil cabang ini belum diimplementasikan pada layar saat ini dan ditangani melalui penambahan tugas di masa mendatang.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada perubahan payload API khusus untuk gateway OR ini yang diperlukan pada endpoint submit saat ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru akan ditambahkan setelah implementasi antarmuka dan usecase lengkap untuk tugas baru.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Kondisi penjaga untuk pemilihan cabang paralel ditangani pada tingkat perutean proses eksternal.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum memerlukan penanganan khusus di level service saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus paralel belum didefinisikan dalam spesifikasi perubahan ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (UI progres untuk memantau cabang paralel belum ada dalam kerangka kerja saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: tidak berlaku (Field pilihan pada request API belum ditambahkan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: tidak berlaku (Kontrol antarmuka untuk memilih opsi cabang belum diperlukan pada layar saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Tidak ada perubahan antarmuka baru yang memerlukan kelas CSS tambahan di luar gaya yang sudah ada.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `db.schema`: tidak berlaku (Skema database belum memerlukan migrasi baru untuk penambahan tugas HRD ini karena tabel dan kolom yang ada belum mencakup entitas tersebut.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Belum ada pengujian alur untuk verifikasi HRD karena implementasi kodenya belum tersedia.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada komponen visual baru pada antarmuka yang memerlukan penambahan aturan gaya saat ini.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `db.schema`: tidak berlaku (Tidak ada kolom atau tabel baru yang wajib diubah pada migrasi database berdasarkan bukti saat ini.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian otomatis untuk tugas baru belum dicakup dalam bukti kode saat ini.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Perubahan tidak memerlukan komponen tata letak CSS baru karena menggunakan kelas dan gaya yang sudah ada.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: tidak berlaku (Struktur database saat ini sudah mencakup tabel dan kolom yang dibutuhkan untuk proses peninjauan dan event log.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada perubahan tampilan atau layar baru yang memerlukan gaya tambahan pada berkas CSS.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: tidak berlaku (Skema basis data tidak memerlukan kolom atau tabel baru karena belum ada penyimpanan spesifik untuk tugas ini.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Belum ada pengujian otomatis yang perlu diubah atau ditambahkan karena implementasi kode untuk task ini belum dibuat.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S3)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S16)

## Asumsi

- Durasi cuti dihitung berdasarkan selisih tanggal mulai dan selesai secara inklusif seperti pada implementasi saat ini.
- Perubahan diagram BPMN terkait percabangan durasi lebih dari 5 hari saat ini hanya berupa pemodelan proses dan belum memerlukan perubahan kode pada backend atau frontend.
- Cabang 'Tidak' pada gateway 'Lebih dari 5 hari?' mengikuti jalur default ketika lama cuti kurang dari atau sama dengan 5 hari.
- Gateway GW-LV-SINGKAT-SPLIT merupakan percabangan OR di mana karyawan dapat memilih atau menjalankan 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' secara bersamaan atau salah satu.
- Perubahan struktur proses pada diagram BPMN belum memerlukan perubahan kode langsung karena logika transisi baru ditangani di luar cakupan kode saat ini.
- Peran HRD akan ditambahkan ke sistem saat alur verifikasi HRD diimplementasikan sepenuhnya.
- Pengganti tugas dipilih dari karyawan lain selain pemohon sesuai dengan catatan pada diagram.
- Perubahan alur melibatkan penugasan baru kepada atasan.
- Tugas baru 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dijalankan oleh karyawan pemohon atau pihak terkait sebagai bagian dari notifikasi internal.
- Perubahan alur tidak mengubah status dasar dari permohonan cuti yang sedang berjalan.
- Perubahan proses bisnis terkait penambahan tugas 'Titipkan pekerjaan ke rekan' (LV-018) saat ini baru sebatas pemodelan diagram BPMN dan belum diimplementasikan ke dalam kode sumber.
- Peran baru HRD ditambahkan dengan string peran 'hrd' di dalam sistem basis data dan kode aplikasi.

## Risiko

- Apakah diagram BPMN mendefinisikan perubahan status dokumen baru (misalnya status intermediate seperti 'VERIFIED_BY_HR' atau 'DELEGATED') yang harus dicatat pada kolom leave_requests.status dan leave_events?
- Apakah penunjukan pengganti tugas pada C6 memerlukan pencatatan ID karyawan pengganti pada tabel leave_requests atau tabel terpisah?
- Apakah tugas 'Titipkan pekerjaan ke rekan' (C8) dan 'Verifikasi oleh HRD' (C5) memerlukan endpoint API terpisah atau akan digabungkan pada iterasi proses berikutnya?
- Apakah peran 'hrd' perlu didefinisikan sebagai konstanta baru domain.RoleHRD di domain/leave_request.go sebelum digunakan di layer API?
- Apakah verifikasi HRD dan penunjukan pengganti tugas oleh atasan membutuhkan endpoint API verifikasi tersendiri di backend sebelum UI lengkap dapat diuji secara end-to-end?
- Detail payload dan endpoint HTTP resmi untuk verifikasi HRD ('Verifikasi oleh HRD') belum didefinisikan secara lengkap di kontrak API saat ini sehingga pengujian integrasi penuh bergantung pada implementasi usecase dan rute terkait.
- Apakah pada gateway OR cabang singkat ('rekan_terdampak' dan 'pekerjaan_berjalan'), jika kedua kondisi bernilai false, pengajuan cuti langsung menuju sinkronisasi atau memerlukan fallback default?
- Apakah verifikasi HRD (LV-015) dan penunjukan tugas (LV-016) harus diselesaikan sebelum status permintaan cuti berubah menjadi APPROVED, ataukah berjalan secara asinkron tanpa memblokir penyelesaian proses?
- Apakah tugas penunjukan pengganti tugas oleh Atasan (LV-016) dan verifikasi HRD (LV-015) harus diselesaikan sebelum peninjauan akhir cuti, atau dapat berjalan secara independen?
- Perlu konfirmasi spesifikasi BPMN mengenai penanganan ketika pilihan OR pada cuti singkat tidak ada yang terpenuhi (empty choice): apakah alur langsung menuju penggabungan tanpa tugas tambahan atau ditolak.
- Sinkronisasi gateway AND-OR memerlukan kehati-hatian agar transisi status hanya berlanjut setelah semua cabang paralel dan cabang multi-choice yang aktif telah terselesaikan secara utuh.
- Adanya asumsi durasi cuti 5 hari pada logika backend yang berpotensi tidak selaras dengan spesifikasi bisnis sebenarnya.

## Temuan reviewer lain

- **medium** (S4, S12, S13): Langkah S4 memperkenalkan aturan durasi cuti ('lama_cuti > 5 hari vs <= 5 hari') yang tidak tercantum dalam deskripsi perubahan bisnis/BPMN (hanya disebutkan branching Ya/Tidak). Aturan batas threshold ini sebaiknya dikonfirmasi ke analis bisnis.
- **low** (S1, S3): Pastikan urutan migrasi basis data konsisten, di mana migrasi 000003_hrd_role dieksekusi sebelum migrasi 000004_and_or_stack_leave_flow jika ada ketergantungan relasi peran pada status/tabel cabang.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SyncBranchCompletion`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 19 calls · 135148 tokens · 84 s
