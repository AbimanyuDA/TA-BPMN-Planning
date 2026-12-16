# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:44 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan pengajuan cuti mendadak dan non-mendadak ke alur permintaan cuti. Implementasi mencakup migrasi database untuk kolom baru (alasan darurat dan rekan cadangan), pembaruan domain model serta service pengajuan, penyesuaian handler HTTP dan klien API, hingga penambahan input form di antarmuka pengguna beserta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data untuk alasan cuti mendadak dan rekan cadangan pada basis data?
- **Perlu dikonfirmasi**: Apakah jalur skip untuk pilihan 'Tidak' memerlukan status khusus di database atau tetap menggunakan status SUBMITTED seperti alur standar?
- **Perlu dikonfirmasi**: Apakah alasan cuti mendadak wajib diisi pada setiap pengajuan atau hanya ketika jalur mendadak dipilih?
- **Perlu dikonfirmasi**: Apakah rekan cadangan wajib diisi untuk setiap pengajuan cuti atau hanya untuk cuti jenis tertentu?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | - | S12 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6, S7 | S9 | S12 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S10, S11 | S13, S14 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S10 | S13, S14 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk mendukung cuti mendadak dan rekan cadangan

**CREATE** `backend/migrations/000003_emergency_leave.up.sql` · disimpulkan · 95%

Menambahkan kolom is_emergency, emergency_reason, dan backup_employee_id pada tabel leave_requests, serta menambahkan batasan panjang karakter untuk alasan darurat (maksimal 300 karakter), validasi foreign key rekan cadangan yang bukan pemohon, dan konsistensi bahwa emergency_reason serta backup_employee_id wajib ada jika is_emergency bernilai true.

**Alasan:** Sesuai perubahan C3 dan C4 serta migrasi sebelumnya (000001 dan 000002), penambahan fitur cuti mendadak membutuhkan kolom untuk menyimpan alasan darurat (maks 300 karakter) dan rekan cadangan (karyawan lain). Migrasi baru harus dibuat dengan nomor urut berikutnya (000003).

```sql
ALTER TABLE leave_requests
    ADD COLUMN is_emergency BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN emergency_reason TEXT,
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_emergency_reason CHECK (
        (NOT is_emergency AND emergency_reason IS NULL)
        OR (is_emergency AND emergency_reason IS NOT NULL AND char_length(emergency_reason) BETWEEN 1 AND 300)
    ),
    ADD CONSTRAINT chk_backup_colleague CHECK (
        (NOT is_emergency AND backup_employee_id IS NULL)
        OR (is_emergency AND backup_employee_id IS NOT NULL AND backup_employee_id <> employee_id)
    );
```

**Kriteria penerimaan:**

- Kolom is_emergency, emergency_reason, dan backup_employee_id berhasil ditambahkan ke tabel leave_requests.
- Constraint menolak emergency_reason dengan panjang lebih dari 300 karakter atau kosong jika is_emergency = true.
- Constraint menolak backup_employee_id yang bernilai sama dengan pemohon (employee_id) jika is_emergency = true.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback skema cuti mendadak dan rekan cadangan

**CREATE** `backend/migrations/000003_emergency_leave.down.sql` · disimpulkan · 95%

Menghapus constraint dan kolom yang ditambahkan pada migrasi 000003_emergency_leave.up.sql.

**Alasan:** Setiap file migrasi .up.sql memerlukan pasangan .down.sql untuk mengembalikan perubahan skema basis data jika terjadi rollback.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_backup_colleague,
    DROP CONSTRAINT IF EXISTS chk_emergency_reason,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS emergency_reason,
    DROP COLUMN IF EXISTS is_emergency;
```

**Kriteria penerimaan:**

- Migrasi rollback berhasil dieksekusi tanpa error.
- Kolom is_emergency, emergency_reason, dan backup_employee_id dihapus dari tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi Create pada store PostgreSQL untuk menyimpan field cuti mendadak

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Memperbarui query INSERT pada fungsi Create untuk menyertakan kolom is_emergency, emergency_reason, dan backup_employee_id dari domain.LeaveRequest ke tabel leave_requests.

**Alasan:** Agar data alasan mendadak dan rekan cadangan yang divalidasi pada domain tersimpan dengan benar di basis data sesuai perubahan skema.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, is_emergency, emergency_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.IsEmergency, req.EmergencyReason, req.BackupEmployeeID,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Query INSERT mencakup is_emergency, emergency_reason, dan backup_employee_id.
- Fungsi Create menyimpan data mendadak ke database dan mencatat leave_event dengan sukses.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Tambahkan validasi guard dan field cuti mendadak pada domain permintaan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 90%

Bergantung pada: S1, S2, S3

Menambahkan field IsEmergency, EmergencyReason, dan BackupEmployeeID pada struct LeaveRequest, mendefinisikan konstanta MaxEmergencyReasonLength = 300, serta menambahkan guard error jika cuti mendadak tidak melengkapi alasan (wajib <= 300 karakter) atau tidak menunjuk rekan cadangan yang valid (bukan diri sendiri).

**Alasan:** Sesuai keputusan analis untuk C2 (state.guard) dan aturan diagram C3 serta C4, proses bisnis membutuhkan pengecekan guard kondisi cuti mendadak dan bukan mendadak sebelum entitas masuk ke status awal.

```go
var (
	ErrEmergencyReasonRequired = errors.New("emergency reason is required")
	ErrEmergencyReasonTooLong  = errors.New("emergency reason is too long")
	ErrBackupRequired          = errors.New("backup colleague is required")
	ErrInvalidBackupColleague  = errors.New("backup colleague cannot be the applicant")
)

const MaxEmergencyReasonLength = 300

// Update in struct LeaveRequest and NewRequest validation:
// if isEmergency {
//     if strings.TrimSpace(emergencyReason) == "" { return LeaveRequest{}, ErrEmergencyReasonRequired }
//     if len([]rune(strings.TrimSpace(emergencyReason))) > MaxEmergencyReasonLength { return LeaveRequest{}, ErrEmergencyReasonTooLong }
//     if strings.TrimSpace(backupEmployeeID) == "" { return LeaveRequest{}, ErrBackupRequired }
//     if backupEmployeeID == employee.ID { return LeaveRequest{}, ErrInvalidBackupColleague }
// }
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrEmergencyReasonRequired jika isEmergency true dan emergencyReason kosong.
- NewRequest menghasilkan ErrEmergencyReasonTooLong jika alasan mendadak lebih dari 300 karakter.
- NewRequest menghasilkan ErrInvalidBackupColleague jika backupEmployeeID sama dengan ID pemohon cuti.
- NewRequest berjalan normal jika isEmergency false tanpa memerlukan emergencyReason dan backupEmployeeID.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui domain model LeaveRequest dan fungsi NewRequest untuk mendukung cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Tambahkan definisi error domain baru (ErrReasonRequired, ErrReasonTooLong, ErrBackupRequired, ErrSelfBackup), konstanta batasan karakter alasan mendadak (MaxMendadakReasonLength = 300), serta perbarui struktur LeaveRequest dan fungsi konstruktor NewRequest dengan field Mendadak, MendadakReason, dan BackupEmployeeID beserta validasinya.

**Alasan:** Diagram proses menambahkan percabangan cuti mendadak (GW-LV-MENDADAK), aktivitas penulisan alasan cuti mendadak (maks 300 karakter), dan penunjukan rekan cadangan yang harus berupa karyawan lain bukan pemohon.

```go
var (
	ErrMendadakReasonRequired = errors.New("alasan mendadak wajib diisi")
	ErrMendadakReasonTooLong  = errors.New("alasan mendadak maksimal 300 karakter")
	ErrBackupRequired         = errors.New("rekan cadangan wajib diisi")
	ErrSelfBackup             = errors.New("rekan cadangan tidak boleh diri sendiri")
)

const MaxMendadakReasonLength = 300

type LeaveRequest struct {
	ID               string
	EmployeeID       string
	EmployeeName     string
	StartDate        time.Time
	EndDate          time.Time
	Days             int
	Reason           string
	Mendadak         bool
	MendadakReason   string
	BackupEmployeeID string
	Status           Status
	CreatedAt        time.Time
}
```

**Kriteria penerimaan:**

- Jika Mendadak bernilai true, MendadakReason yang kosong mengembalikan domain.ErrMendadakReasonRequired
- Jika Mendadak bernilai true, MendadakReason lebih dari 300 karakter mengembalikan domain.ErrMendadakReasonTooLong
- Jika Mendadak bernilai true, BackupEmployeeID sama dengan EmployeeID mengembalikan domain.ErrSelfBackup
- Jika Mendadak bernilai false, pengajuan tidak mewajibkan MendadakReason maupun BackupEmployeeID

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Perbarui SubmitInput dan implementasi Service.Submit untuk memproses percabangan cuti mendadak

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Perluas struct SubmitInput dengan field Mendadak (bool), MendadakReason (string), dan BackupEmployeeID (string). Validasi keberadaan rekan cadangan jika diisi melalui s.Store.Employee, serta teruskan data ke pembuatan request domain.

**Alasan:** Sesuai keputusan usecase.branch dan usecase.handler untuk C1, C2, C3, dan C4, lapisan usecase service harus menerima data input baru, memvalidasi dependensi karyawan rekan cadangan, dan menangani alur eksekusi.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	Mendadak         bool   `json:"mendadak"`
	MendadakReason   string `json:"mendadakReason"`
	BackupEmployeeID string `json:"backupEmployeeID"`
}

// Di dalam Service.Submit:
if in.Mendadak && in.BackupEmployeeID != "" {
	if _, err := s.Store.Employee(ctx, in.BackupEmployeeID); err != nil {
		return domain.LeaveRequest{}, err
	}
}
```

**Kriteria penerimaan:**

- SubmitInput berhasil men-decode field mendadak, mendadakReason, dan backupEmployeeID
- Service.Submit memvalidasi rekan cadangan terdaftar di Store jika cuti mendadak diajukan
- LeaveRequest yang tersimpan memuat nilai cabang mendadak, alasan cuti mendadak, dan rekan cadangan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Tambahkan pemetaan error HTTP untuk validasi cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `fail` · baseline terkonfirmasi · 90%

Bergantung pada: S5, S6

Tambahkan entri mapping pada daftar `failures` untuk error domain baru (ErrMendadakReasonRequired, ErrMendadakReasonTooLong, ErrBackupRequired, ErrSelfBackup) ke status HTTP 422 Unprocessable Entity beserta kode respons yang sesuai.

**Alasan:** Handler memerlukan pemetaan error eksplisit di helper fail agar mengembalikan status HTTP dan kode error yang konsisten ke klien frontend.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	{domain.ErrMendadakReasonRequired, http.StatusUnprocessableEntity, problem{"MENDADAK_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."}},
	{domain.ErrMendadakReasonTooLong, http.StatusUnprocessableEntity, problem{"MENDADAK_REASON_TOO_LONG", "Alasan cuti mendadak maksimal 300 karakter."}},
	{domain.ErrBackupRequired, http.StatusUnprocessableEntity, problem{"BACKUP_REQUIRED", "Rekan cadangan wajib dipilih."}},
	{domain.ErrSelfBackup, http.StatusUnprocessableEntity, problem{"SELF_BACKUP", "Rekan cadangan harus karyawan lain, bukan pemohon."}},
	// entri lainnya tetap ada
}
```

**Kriteria penerimaan:**

- Request dengan alasan mendadak melebihi 300 karakter menghasilkan respons HTTP 422 dengan code 'MENDADAK_REASON_TOO_LONG'
- Request dengan rekan cadangan sama dengan pemohon menghasilkan respons HTTP 422 dengan code 'SELF_BACKUP'

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Perbarui interface LeaveRequestInput dan fungsi submitLeaveRequest di klien API frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui type LeaveRequestInput untuk menyertakan `mendadak?: boolean`, `mendadakReason?: string`, dan `backupEmployeeId?: string`. Perbarui juga antarmuka `LeaveRequest` agar mencakup field baru dari API response.

**Alasan:** Klien frontend perlu mengirimkan data tambahan terkait cabang cuti mendadak dan rekan cadangan ke endpoint backend.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  mendadak?: boolean;
  mendadakReason?: string;
  backupEmployeeId?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  mendadak: boolean;
  mendadakReason?: string;
  backupEmployeeId?: string;
  status: string;
  createdAt: string;
}
```

**Kriteria penerimaan:**

- Fungsi submitLeaveRequest dapat menerima objek LeaveRequestInput dengan field mendadak, mendadakReason, dan backupEmployeeId
- Payload JSON yang dikirimkan ke `/api/v1/leave-requests` menyertakan atribut mendadak, mendadakReason, dan backupEmployeeId

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Meneruskan daftar karyawan untuk pemilihan rekan cadangan di form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7

Perbarui pemanggilan komponen LeaveRequestForm di dalam LeaveWorkspace agar meneruskan daftar karyawan (employees) sehingga form dapat menampilkan opsi pemilihan rekan cadangan selain pemohon serta menangani alur percabangan cuti.

**Alasan:** Sesuai keputusan analis untuk C2 (ui.decision), LeaveWorkspace mengelola data karyawan yang dibutuhkan oleh form cuti untuk memilih rekan cadangan dan menentukan alur pengajuan.

```tsx
          {!manager && (
            <LeaveRequestForm
              actorId={actorId}
              employees={employees.filter((e) => e.id !== actorId)}
              onSubmitted={reload}
            />
          )}
```

**Kriteria penerimaan:**

- LeaveWorkspace meneruskan prop daftar karyawan yang bukan actorId ke komponen LeaveRequestForm
- Form pengajuan cuti berhasil dimuat ulang setelah pengajuan cuti berhasil

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambahkan input cuti mendadak dan pilihan rekan cadangan pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Tambahkan checkbox isMendadak, textarea alasan cuti mendadak dengan validasi maksimal 300 karakter (C3), dan select input untuk memilih rekan cadangan (C4) dari daftar karyawan yang bukan pemohon.

**Alasan:** Memenuhi spesifikasi BPMN untuk aktivitas 'Tulis alasan cuti mendadak' (maksimal 300 karakter) dan 'Tunjuk rekan cadangan' (karyawan lain, bukan pemohon).

```tsx
  const [isMendadak, setIsMendadak] = useState(false);
  const [urgentReason, setUrgentReason] = useState("");
  const [backupEmployeeId, setBackupEmployeeId] = useState("");
  // Di dalam JSX form:
  <label className="leave-checkbox">
    <input type="checkbox" checked={isMendadak} onChange={(e) => setIsMendadak(e.target.checked)} />
    Cuti mendadak
  </label>
  {isMendadak && (
    <label>
      Alasan cuti mendadak (wajib, maks 300 karakter)
      <textarea required maxLength={300} value={urgentReason} onChange={(e) => setUrgentReason(e.target.value)} />
    </label>
  )}
  <label>
    Rekan cadangan
    <select required value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)}>
      <option value="">Pilih rekan cadangan</option>
      {employees.map((emp) => (<option key={emp.id} value={emp.id}>{emp.name}</option>))}
    </select>
  </label>
```

**Kriteria penerimaan:**

- Input alasan cuti mendadak muncul saat opsi cuti mendadak dipilih
- Field alasan cuti mendadak memiliki atribut maxLength 300 dan wajib diisi saat mode mendadak aktif
- Pilihan rekan cadangan menampilkan daftar karyawan selain pemohon cuti

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan styling untuk input checkbox cuti mendadak dan area textarea

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Tambahkan kelas styling .leave-checkbox dan penyesuaian textarea pada komponen form cuti agar sejajar dan konsisten dengan tata letak leave-form yang ada.

**Alasan:** Sesuai keputusan analis C3 (style.screen) untuk menyesuaikan tata letak dan gaya komponen input alasan cuti mendadak agar konsisten dengan desain form.

```css
.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.95rem;
  cursor: pointer;
}

.leave-form textarea {
  width: 100%;
  min-height: 80px;
  resize: vertical;
  font-family: inherit;
}
```

**Kriteria penerimaan:**

- Checkbox cuti mendadak dan labelnya tersusun sejajar secara horizontal dengan jarak yang rapi
- Textarea alasan cuti mendadak memenuhi lebar wadah form dan menggunakan tipografi yang serasi

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Uji percabangan pengajuan cuti untuk jalur mendadak dan tidak mendadak

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui unit test pengajuan cuti di layer application untuk menguji skenario cuti mendadak (Mendadak = true) dan cuti reguler (Mendadak = false), serta memastikan event dan status tersimpan dengan benar sesuai percabangan.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2 pada TestSubmitStoresTheRequestWithItsTrace, pengujian diperlukan guna memvalidasi branching gateway GW-LV-MENDADAK.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	for _, c := range []struct {
		name     string
		mendadak bool
	}{
		{"regular leave", false},
		{"urgent leave", true},
	} {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			inp := input
			inp.IsMendadak = c.mendadak
			got, err := service(store).Submit(context.Background(), "e-rina", inp)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted {
				t.Fatalf("unexpected status: %v", got.Status)
			}
			if len(store.Log) < 1 || store.Log[0].Trace != domain.TraceSubmit {
				t.Fatalf("want LV-001 event, got %+v", store.Log)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian Service.Submit berhasil lolos untuk input cuti mendadak dan cuti reguler
- Trace log mencatat event LV-001 pada kedua skenario

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S13. Uji alur dan transisi pengisian alasan cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Tambahkan skenario pengujian alur untuk memvalidasi transisi aktivitas cuti mendadak, mencakup batas maksimum 300 karakter pada alasan mendadak serta validasi rekan cadangan tidak boleh diri sendiri.

**Alasan:** Sesuai keputusan analis dan checklist test.flow untuk C3 dan C4, perlu diuji alur transisi aktivitas baru beserta aturan bisnis validasinya.

```go
func TestSubmitUrgentLeaveValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	// Rekan cadangan tidak boleh diri sendiri
	_, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19",
		Reason: "Acara", IsMendadak: true, BackupEmployeeID: "e-rina",
		UrgentReason: "Keluarga sakit",
	})
	if err == nil {
		t.Fatalf("expected error when backup employee is the requester")
	}

	// Alasan mendadak melebihi 300 karakter
	longReason := strings.Repeat("a", 301)
	_, err = svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19",
		Reason: "Acara", IsMendadak: true, BackupEmployeeID: "e-budi",
		UrgentReason: longReason,
	})
	if err == nil {
		t.Fatalf("expected error when urgent reason exceeds 300 chars")
	}
}
```

**Kriteria penerimaan:**

- Submit mengembalikan error jika rekan cadangan sama dengan pemohon
- Submit mengembalikan error jika alasan cuti mendadak lebih dari 300 karakter

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S14. Uji komponen UI formulir pengajuan cuti untuk field cuti mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui unit test LeaveRequestForm untuk memverifikasi penampilan field alasan mendadak dan pilihan rekan cadangan saat opsi cuti mendadak diaktifkan, serta memastikan data yang dikirim ke API memuat informasi tersebut.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.ui, komponen form harus diuji tampilan dan payload yang dikirim.

```tsx
it("submits urgent leave fields when mendadak is checked", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText("Cuti Mendadak"));
  await user.type(screen.getByLabelText("Alasan Mendadak"), "Keperluan darurat");
  await user.type(screen.getByLabelText("Rekan Cadangan"), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    isMendadak: true,
    urgentReason: "Keperluan darurat",
    backupEmployeeId: "e-dimas",
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Field Alasan Mendadak dan Rekan Cadangan tampil ketika checkbox Cuti Mendadak dipilih
- Fungsi submitLeaveRequest dipanggil dengan data isMendadak, urgentReason, dan backupEmployeeId

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan dan input terkait cuti mendadak ditangani melalui form pengajuan di antarmuka pengguna tanpa komponen keputusan terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk pengajuan tetap menggunakan struktur input submit yang ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S12)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: tidak berlaku (Tidak ada penambahan status baru pada proses ini, hanya penambahan task pengisian alasan.)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `style.screen`: tidak berlaku (Gaya tampilan untuk elemen input baru dapat menggunakan kelas dan token CSS yang sudah ada.)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Penambahan tugas Tunjuk rekan cadangan tidak mengubah status dokumen atau menambah status baru.)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S14)

## Asumsi

- Kondisi cuti mendadak dievaluasi dari parameter atau flag yang dikirimkan saat pengajuan cuti.
- Catatan dan penunjukan rekan cadangan pada tugas tambahan akan diintegrasikan ke dalam struktur data permintaan cuti.
- Jalur skip untuk pilihan 'Tidak' pada keputusan cuti mendadak tidak mengubah status awal pengajuan cuti.
- Data input tambahan untuk cuti mendadak akan ditangani sesuai perubahan terkait di luar cakupan tugas ini.
- Alasan cuti mendadak disimpan di dalam entitas permintaan cuti yang ada atau sebagai bagian dari input pengajuan.
- Batas maksimal 300 karakter divalidasi baik di sisi frontend maupun backend.
- Rekan cadangan dipilih dari daftar karyawan aktif yang bukan pemohon.
- ID rekan cadangan dikirimkan sebagai bagian dari input saat membuat permintaan cuti.

## Risiko

- Apakah pengajuan cuti yang mendadak membutuhkan status baru pada siklus hidup pengajuan (misal: 'SUBMITTED_EMERGENCY') atau tetap mempertahankan status 'SUBMITTED' seperti alur reguler? Saat ini status tetap dipertahankan sebagai 'SUBMITTED' sesuai kontrak skema yang ada.
- Apakah pengajuan cuti mendadak (Mendadak = true) memerlukan alur persetujuan manajer selanjutnya atau langsung dialihkan ke stack tugas lain tanpa melewati Tinjau Permintaan Cuti?
- Apakah rekan cadangan wajib divalidasi harus berasal dari departemen/divisi yang sama dengan pemohon cuti?
- Apakah rekan cadangan harus memberikan konfirmasi penerimaan tugas sebelum cuti diajukan ke manajer atau diverifikasi otomatis?
- Perbedaan penamaan field antara lapisan database/domain (emergency vs mendadak) berisiko menimbulkan kegagalan parsing data serialisasi JSON pada API request/response.

## Temuan reviewer lain

- **medium** (S1, S3, S4, S5, S6, S7, S8, S10): Terdapat ketidakkonsistenan penamaan field dan error antara langkah backend dan frontend. S1, S3, dan S4 menggunakan 'is_emergency', 'EmergencyReason', dan 'IsEmergency', sedangkan S5, S6, S7, S8, dan S10 menggunakan istilah 'Mendadak'/'isMendadak' (misalnya ErrMendadakReasonRequired vs ErrReasonRequired). Samakan terminologi secara menyeluruh.
- **medium** (S4, S5): Langkah S4 dan S5 memodifikasi file dan fungsi yang sama (backend/internal/leave/domain/leave_request.go::NewRequest) dengan definisi konstanta dan nama struct field yang berbenturan (MaxEmergencyReasonLength vs MaxMendadakReasonLength). Gabungkan kedua langkah ini agar tidak tumpang tindih.
- **low** (S1, S4, S5, S10, S13): Batasan panjang teks alasan maksimal 300 karakter (MaxEmergencyReasonLength) ditentukan di rencana tanpa ada spesifikasi eksplisit dari BPMN atau aturan bisnis yang dinyatakan. Pastikan batasan karakter ini dikonfirmasi dengan kebutuhan bisnis.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 9 calls · 63013 tokens · 43 s
