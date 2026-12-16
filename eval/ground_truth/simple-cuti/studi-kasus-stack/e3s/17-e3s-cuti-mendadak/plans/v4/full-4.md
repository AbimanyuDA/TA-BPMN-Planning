# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:38 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti mendadak yang mencakup percabangan XOR-AND untuk mengisi alasan darurat dan menunjuk rekan cadangan. Implementasi meliputi migrasi basis data, penambahan field pada domain dan DTO, penanganan error, serta pembaruan form antarmuka frontend dan pengujian.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist item C1 usecase.branch dan C1 test.branches dikesampingkan dengan alasan kode belum ada / ditangani di perubahan lain. Kode yang dibutuhkan oleh proses baru wajib dibuat pada rencana implementasi, bukan dikesampingkan.
- **Temuan review**: Checklist item C1 ui.decision dikesampingkan padahal BPMN menambahkan percabangan eksplisit ('Mendadak' vs 'Tidak'). Karyawan harus memiliki kontrol/pilihan antarmuka untuk menentukan apakah pengajuan merupakan cuti mendadak atau tidak.
- **Perlu dikonfirmasi**: Bagaimana kondisi 'mendadak' dievaluasi oleh sistem pada gateway GW-LV-MENDADAK?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan memerlukan validasi bahwa rekan tersebut bukan pemohon di tingkat database?
- **Perlu dikonfirmasi**: Bagaimana kriteria pasti untuk menentukan apakah suatu pengajuan cuti dikategorikan sebagai mendadak di antarmuka pengguna?
- **Perlu dikonfirmasi**: Apakah rekan cadangan harus memberikan persetujuan secara sistem sebelum cuti diajukan ke atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1 | S2, S4, S5, S6 | S7 | S11, S12, S13 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5, S6 | S7, S9, S10 | S8, S11, S13 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5, S6 | S7, S9, S10 | S12, S13 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom emergency_reason, backup_employee_id, dan perbarui enum status pada leave_requests

**CREATE** `backend/migrations/000003_emergency_leave.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat migrasi SQL baru (000003_emergency_leave.up.sql) untuk memperbarui CHECK constraint status agar mencakup status baru ('PENDING_EMERGENCY_DETAILS', 'EMERGENCY_DETAILS_SUBMITTED'), menambahkan kolom emergency_reason (teks 1-300 karakter), menambahkan backup_employee_id dengan relasi ke employees, serta memastikan backup_employee_id tidak sama dengan employee_id pemohon.

**Alasan:** Mendukung penulisan alasan mendadak (C4) dan penunjukan rekan cadangan (C5) dalam blok paralel stack XOR-AND (C3) yang membutuhkan pelacakan status transisi dan penyatuan (sync) sebelum review manager.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_EMERGENCY_DETAILS', 'EMERGENCY_DETAILS_SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN emergency_reason TEXT CHECK (emergency_reason IS NULL OR char_length(emergency_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_leave.up.sql dapat dieksekusi tanpa error.
- Status 'PENDING_EMERGENCY_DETAILS' dan 'EMERGENCY_DETAILS_SUBMITTED' dapat disimpan pada tabel leave_requests.
- Kolom emergency_reason menolak nilai teks kosong atau lebih dari 300 karakter jika diisi.
- Kolom backup_employee_id menolak ID karyawan yang sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Implementasikan Store.SaveEmergencyDetails untuk memperbarui detail dan transisi sinkronisasi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Tambahkan method Store.SaveEmergencyDetails untuk memperbarui kolom emergency_reason dan/atau backup_employee_id secara atomik. Jika kedua atribut telah lengkap (emergency_reason IS NOT NULL AND backup_employee_id IS NOT NULL), transisikan status dari 'PENDING_EMERGENCY_DETAILS' ke 'EMERGENCY_DETAILS_SUBMITTED' (atau langsung SUBMITTED untuk diteruskan ke peninjauan manager).

**Alasan:** Menangani kebutuhan transisi status aktivitas LV-023 dan LV-024 serta sinkronisasi seluruh cabang paralel (sync_all) sebelum cuti dapat ditinjau.

```go
func (s Store) SaveEmergencyDetails(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_reason = COALESCE($2, emergency_reason),
    backup_employee_id = COALESCE($3, backup_employee_id),
    status = CASE 
        WHEN COALESCE($2, emergency_reason) IS NOT NULL AND COALESCE($3, backup_employee_id) IS NOT NULL THEN 'SUBMITTED'
        ELSE status
    END
WHERE id::text = $1 AND status IN ('PENDING_EMERGENCY_DETAILS', 'SUBMITTED')`,
			req.ID, req.EmergencyReason, req.BackupEmployeeID)
		if err != nil {
			return fmt.Errorf("save emergency details: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveEmergencyDetails memperbarui emergency_reason dan backup_employee_id.
- Status berubah menjadi SUBMITTED saat kedua cabang paralel selesai diisi.
- Mengembalikan domain.ErrConflict jika id atau status tidak sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S3. Perbarui Store.Create untuk mendukung penyimpanan kolom darurat awal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Modifikasi fungsi Store.Create di postgres store agar memasukkan kolom emergency_reason dan backup_employee_id saat proses INSERT jika telah diisi pada saat inisiasi permintaan.

**Alasan:** Memastikan data atribut yang ada di domain.LeaveRequest tersimpan ke kolom baru pada tabel leave_requests.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, emergency_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.EmergencyReason, req.BackupEmployeeID,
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

- Fungsi Store.Create berhasil menyertakan emergency_reason dan backup_employee_id ke dalam kueri INSERT.
- Event dicatat dengan benar ke dalam leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui domain LeaveRequest dan guard untuk cabang mendadak serta sinkronisasi sebelum review

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan field UrgentReason dan BackupEmployeeID pada LeaveRequest, konstanta MaxUrgentReasonLength = 300, error sentinel domain baru (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrSelfBackup, ErrUrgentTasksIncomplete). Perbarui NewRequest untuk memvalidasi syarat cuti mendadak saat pembuatan pengajuan. Tambahkan validasi pada domain Decide (usecase.after_block) agar permintaan cuti mendadak tidak dapat ditinjau/diputuskan (Review) jika data alasan mendadak atau rekan cadangan belum lengkap.

**Alasan:** Sesuai aturan bisnis C3, C4, dan C5, saat pemohon memilih jalur cuti mendadak, kedua cabang paralel (alasan cuti mendadak maksimal 300 karakter dan rekan cadangan selain pemohon) harus dipenuhi. Selain itu, langkah peninjauan (after_block) menolak proses jika kedua prasyarat paralel ini belum lengkap.

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired   = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong    = errors.New("alasan cuti mendadak paling banyak 300 karakter")
	ErrBackupRequired         = errors.New("rekan cadangan wajib diisi")
	ErrSelfBackup             = errors.New("rekan cadangan tidak boleh diri sendiri")
	ErrUrgentTasksIncomplete  = errors.New("tugas paralel cuti mendadak belum lengkap")
)

func NewRequest(employee Employee, start, end time.Time, reason string, isUrgent bool, urgentReason string, backupID string, now time.Time) (LeaveRequest, error) {
	// ... validasi dasar tanggal dan kuota ...
	if isUrgent {
		urb := strings.TrimSpace(urgentReason)
		if urb == "" { return LeaveRequest{}, ErrUrgentReasonRequired }
		if len([]rune(urb)) > MaxUrgentReasonLength { return LeaveRequest{}, ErrUrgentReasonTooLong }
		if strings.TrimSpace(backupID) == "" { return LeaveRequest{}, ErrBackupRequired }
		if backupID == employee.ID { return LeaveRequest{}, ErrSelfBackup }
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name,
		StartDate: start, EndDate: end, Days: days, Reason: reason,
		IsUrgent: isUrgent, UrgentReason: strings.TrimSpace(urgentReason),
		BackupEmployeeID: backupID, Status: StatusSubmitted, CreatedAt: now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrUrgentReasonRequired jika isUrgent true namun alasan mendadak kosong
- NewRequest menghasilkan ErrUrgentReasonTooLong jika alasan mendadak melebihi 300 karakter
- NewRequest menghasilkan ErrBackupRequired jika isUrgent true namun backupEmployeeId kosong
- NewRequest menghasilkan ErrSelfBackup jika backupEmployeeId sama dengan pemohon
- Decide menolak permintaan jika isUrgent bernilai true namun UrgentReason atau BackupEmployeeID tidak terisi lengkap

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Perbarui DTO SubmitInput dan integrasikan validasi cuti mendadak pada application service

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan field IsUrgent, UrgentReason, dan BackupEmployeeID pada SubmitInput. Teruskan nilai-nilai ini ke domain.NewRequest saat memproses pembuatan pengajuan cuti.

**Alasan:** Application service memfasilitasi eksekusi langkah pengajuan permintaan cuti (LV-001) yang menampung cabang cuti mendadak dengan tugas paralel pengisian alasan dan penunjukan rekan cadangan.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	IsUrgent         bool   `json:"isUrgent"`
	UrgentReason     string `json:"urgentReason"`
	BackupEmployeeID string `json:"backupEmployeeId"`
}

// Pada Submit(ctx context.Context, actorID string, in SubmitInput):
req, err := domain.NewRequest(actor, start, end, in.Reason, in.IsUrgent, in.UrgentReason, in.BackupEmployeeID, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
return s.Store.Create(ctx, req, domain.TraceSubmit)
```

**Kriteria penerimaan:**

- Submit menerima IsUrgent, UrgentReason, dan BackupEmployeeID dari DTO input
- Pemanggilan domain.NewRequest menerima parameter cabang cuti mendadak dengan benar

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui pemetaan error domain cuti mendadak ke HTTP problem responses

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Tambahkan mapping untuk ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrSelfBackup, dan ErrUrgentTasksIncomplete pada slice failures di handler HTTP.

**Alasan:** Handler HTTP menerjemahkan error aturan bisnis use case ke kode status HTTP dan kode error terstruktur untuk API klien.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// failure sebelumnya ...
	{domain.ErrUrgentReasonRequired, http.StatusUnprocessableEntity, problem{"URGENT_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."}},
	{domain.ErrUrgentReasonTooLong, http.StatusUnprocessableEntity, problem{"URGENT_REASON_TOO_LONG", "Alasan cuti mendadak paling banyak 300 karakter."}},
	{domain.ErrBackupRequired, http.StatusUnprocessableEntity, problem{"BACKUP_REQUIRED", "Rekan cadangan wajib diisi."}},
	{domain.ErrSelfBackup, http.StatusUnprocessableEntity, problem{"SELF_BACKUP", "Rekan cadangan tidak boleh diri sendiri."}},
	{domain.ErrUrgentTasksIncomplete, http.StatusUnprocessableEntity, problem{"URGENT_TASKS_INCOMPLETE", "Tugas cuti mendadak belum selesai."}},
}
```

**Kriteria penerimaan:**

- Request dengan alasan mendadak kosong mengembalikan status 422 dan error code URGENT_REASON_REQUIRED
- Request dengan alasan mendadak lebih dari 300 karakter mengembalikan status 422 dan error code URGENT_REASON_TOO_LONG
- Request tanpa rekan cadangan saat mendadak mengembalikan status 422 dan error code BACKUP_REQUIRED
- Request dengan rekan cadangan sama dengan pemohon mengembalikan status 422 dan error code SELF_BACKUP

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui interface klien frontend untuk input cuti mendadak

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Perbarui tipe LeaveRequestInput dan LeaveRequest di frontend/lib/api.ts untuk menyertakan properti isUrgent, urgentReason, dan backupEmployeeId.

**Alasan:** Komponen UI frontend memerlukan kontrak tipe data API klien yang sesuai saat mengirimkan data cuti mendadak.

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  isUrgent?: boolean;
  urgentReason?: string;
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
  isUrgent?: boolean;
  urgentReason?: string;
  backupEmployeeId?: string;
  status: string;
  createdAt: string;
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mendukung field opsional isUrgent, urgentReason, dan backupEmployeeId
- submitLeaveRequest mengirimkan payload yang mencakup field baru ke endpoint /api/v1/leave-requests

**Bukti:**

- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Tambah input alasan cuti mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7, S8

Perbarui formulir pengajuan cuti untuk mendukung input kondisi cuti mendadak: input alasan mendadak dengan batas maksimal 300 karakter serta input/pilihan rekan cadangan yang bukan pemohon.

**Alasan:** Sesuai aktivitas baru C4 ('Tulis alasan cuti mendadak') dan C5 ('Tunjuk rekan cadangan'), formulir pengajuan cuti perlu menyediakan kontrol input terkait disertai validasi karakter dan rekan pengganti.

```tsx
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

// di dalam submit:
if (urgentReason.length > 300) {
  setError("Alasan cuti mendadak maksimal 300 karakter.");
  return;
}
if (backupEmployeeId && backupEmployeeId === actorId) {
  setError("Rekan cadangan harus karyawan lain, bukan pemohon.");
  return;
}

// di dalam form JSX:
<label>
  Alasan Cuti Mendadak
  <textarea
    maxLength={300}
    value={urgentReason}
    onChange={(e) => setUrgentReason(e.target.value)}
    placeholder="Tulis alasan jika cuti mendadak (maks. 300 karakter)"
  />
</label>
<label>
  Rekan Cadangan
  <input
    type="text"
    value={backupEmployeeId}
    onChange={(e) => setBackupEmployeeId(e.target.value)}
    placeholder="ID rekan cadangan"
  />
</label>
```

**Kriteria penerimaan:**

- Form menampilkan input untuk alasan cuti mendadak dan rekan cadangan.
- Input alasan mendadak dibatasi maksimal 300 karakter.
- Validasi form menolak submit jika rekan cadangan sama dengan actorId.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambahkan gaya tampilan untuk input cuti mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan styling CSS untuk field textarea alasan mendadak dan input rekan cadangan pada kartu formulir cuti.

**Alasan:** Elemen formulir baru untuk C4 dan C5 memerlukan perataan tata letak serta konsistensi visual dengan form kontrol yang sudah ada di leave.css.

```css
.leave-form textarea {
  width: 100%;
  min-height: 80px;
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font: inherit;
  resize: vertical;
}

.leave-form__urgent-section {
  display: grid;
  gap: 12px;
  margin-top: 8px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}
```

**Kriteria penerimaan:**

- Textarea alasan mendadak dan field rekan cadangan tersusun rapi mengikuti layout form cuti.
- Menggunakan token warna dan border-radius yang selaras dengan tema sistem.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S8. Tambahkan pengujian penanganan error API untuk aturan cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Tambahkan test case pada TestErrorsMapToStatusAndCode untuk memverifikasi respon error URGENT_REASON_REQUIRED, URGENT_REASON_TOO_LONG, BACKUP_REQUIRED, dan SELF_BACKUP.

**Alasan:** Memastikan kepatuhan API handler terhadap kontrak error bisnis cuti mendadak.

```go
{"urgent reason missing", "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-19","endDate":"2026-11-20","reason":"x","isUrgent":true,"backupEmployeeId":"e-dimas"}`, http.StatusUnprocessableEntity, "URGENT_REASON_REQUIRED"},
{"urgent reason too long", "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-19","endDate":"2026-11-20","reason":"x","isUrgent":true,"urgentReason":"` + strings.Repeat("a", 301) + `","backupEmployeeId":"e-dimas"}`, http.StatusUnprocessableEntity, "URGENT_REASON_TOO_LONG"},
{"backup self", "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-19","endDate":"2026-11-20","reason":"x","isUrgent":true,"urgentReason":"banjir","backupEmployeeId":"e-rina"}`, http.StatusUnprocessableEntity, "SELF_BACKUP"},
```

**Kriteria penerimaan:**

- Semua test case baru untuk validasi cuti mendadak lulus saat handler_test dijalankan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S11. Tambah pengujian unit untuk alur pengajuan cuti mendadak dan validasinya

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S10

Perbarui file backend/internal/leave/application/service_test.go dengan menambahkan pengujian untuk pengajuan cuti biasa vs mendadak, termasuk validasi alasan cuti mendadak (wajib diisi, maksimal 300 karakter) dan pengecekan rekan cadangan.

**Alasan:** Sesuai keputusan analis pada C3 dan C4, perluasan alur mendadak (LV-001 -> GW-LV-MENDADAK) memerlukan pengujian trace dan validasi data alasan mendadak serta rekan cadangan di service.

```go
func TestSubmitMendadakValidationAndTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Rekan cadangan tidak boleh diri sendiri
	_, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		IsMendadak: true, EmergencyReason: "Keperluan mendadak", BackupEmployeeID: "e-rina",
	})
	if !errors.Is(err, ErrInvalidBackupEmployee) {
		t.Fatalf("want ErrInvalidBackupEmployee, got %v", err)
	}
	// Pengajuan valid
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		IsMendadak: true, EmergencyReason: "Keluarga sakit", BackupEmployeeID: "e-dimas",
	})
	if err != nil || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected submit mendadak: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi error ketika backupEmployeeID sama dengan actor pemohon
- Pengujian memverifikasi error jika emergencyReason kosong atau melebihi 300 karakter
- Pengujian memverifikasi pengajuan cuti mendadak yang valid tersimpan dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Perbarui dan tambah pengujian endpoint HTTP untuk pengajuan cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S10

Perbarui backend/internal/leave/adapter/http/handler_test.go untuk menguji pengiriman payload cuti mendadak melalui HTTP handler beserta penolakan jika rekan cadangan adalah diri sendiri atau alasan mendadak tidak valid.

**Alasan:** Memenuhi checklist test.existing dan test.flow untuk menguji transisi endpoint HTTP pengajuan cuti yang melibatkan field cuti mendadak dan rekan cadangan.

```go
func TestSubmitMendadakThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Cuti biasa","isMendadak":true,"emergencyReason":"Ada musibah","backupEmployeeId":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit mendadak: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("approve mendadak: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- call POST /api/v1/leave-requests dengan isMendadak: true, emergencyReason, dan backupEmployeeId mengembalikan status 201 Created
- Alur persetujuan selanjutnya untuk cuti mendadak berjalan tanpa galat

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S13. Perbarui pengujian komponen form pengajuan cuti dengan pilihan mendadak

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S10

Perbarui frontend/features/leave/leave-request-form.test.tsx untuk memvalidasi interaksi UI: memilih opsi cuti mendadak, mengisi alasan cuti mendadak, memilih rekan cadangan, serta memastikan validasi form berjalan ketika input tidak sesuai aturan.

**Alasan:** Sesuai keputusan analis pada C3, C4, dan C5 untuk checklist test.ui, komponen form harus diuji kemampuannya menampilkan input kondisional cuti mendadak dan mengirim data yang relevan ke API.

```tsx
it("submits mendadak leave with emergency reason and backup peer", async () => {
  const user = userEvent.setup();
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara penting");
  await user.click(screen.getByLabelText("Cuti mendadak"));
  await user.type(screen.getByLabelText("Alasan cuti mendadak"), "Keluarga sakit");
  await user.selectOptions(screen.getByLabelText("Rekan cadangan"), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", {
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Acara penting",
    isMendadak: true,
    emergencyReason: "Keluarga sakit",
    backupEmployeeId: "e-dimas",
  });
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Form menampilkan input alasan mendadak dan rekan cadangan ketika opsi cuti mendadak diaktifkan
- Memanggil API submitLeaveRequest dengan payload lengkap termasuk emergencyReason dan backupEmployeeId
- Menampilkan pesan error jika alasan mendadak kosong saat opsi cuti mendadak dicentang

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: tidak berlaku (Tidak ada state baru di basis data atau state machine yang memerlukan guard khusus untuk outcome ini pada level penyimpanan, karena status permintaan cuti tetap SUBMITTED saat diajukan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan jalur mendadak dipicu dari percabangan proses BPMN (gateway GW-LV-MENDADAK) yang belum memerlukan komponen pilihan antarmuka terpisah pada form pengajuan saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan karena penambahan cabang ini merupakan bagian dari alur pengajuan awal (LV-001).)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis penanganan cabang mendadak belum diimplementasikan pada usecase karena detail struktur paralel (C3, C4, C5) ditangani dalam perubahan terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang belum diperlukan sampai implementasi logika usecase dan antarmuka untuk tugas paralel selesai.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Tidak ada state baru yang memerlukan guard khusus di database untuk jalur skip ini karena jalur skip langsung menuju ke merge tanpa mengubah status entitas.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Penambahan jalur skip 'Tidak' pada gateway 'Cuti mendadak?' merupakan jalur tak kasat mata (invisible skip path) yang berjalan di latar belakang tanpa memerlukan kontrol keputusan antarmuka tambahan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan karena jalur 'Tidak' mengarah langsung ke skip path tanpa memerlukan input API tambahan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: tidak berlaku (Jalur skip 'Tidak' tidak mengubah logika use case utama penyerahan cuti yang sudah ada pada service.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: tidak berlaku (Pengujian untuk cabang tambahan ini ditangani bersama dengan alur proses cuti umum yang ada.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: tidak berlaku (Kemajuan cabang paralel ditangani langsung melalui status form tanpa komponen progress khusus tambahan.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6, S8)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: tidak berlaku (Label status tidak berubah karena status dokumen yang terlibat tetap sama.)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Perubahan ini tidak menambah status baru pada dokumen cuti, melainkan hanya menambah data tambahan (rekan cadangan dan alasan mendadak) pada saat pengajuan.)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S13)

## Asumsi

- Perubahan alur mendadak pada gateway GW-LV-MENDADAK saat ini hanya dicatat sebagai perluasan model proses BPMN dan belum berdampak pada perubahan skema basis data atau API di iterasi ini.
- Jalur skip 'Tidak' pada gateway 'Cuti mendadak?' tidak mengubah status atau memerlukan logika baru yang mempengaruhi penyimpanan data.
- Kondisi cuti mendadak ditentukan berdasarkan input dari form pengajuan.
- Validasi karakter alasan cuti mendadak maksimal 300 karakter sesuai catatan pada diagram.
- Alasan cuti mendadak wajib diisi ketika pengajuan ditandai sebagai cuti mendadak.
- Batas maksimal 300 karakter untuk alasan cuti mendadak divalidasi baik di sisi frontend maupun database.
- Rekan cadangan dipilih dari daftar karyawan aktif selain pemohon.
- Alasan cuti mendadak wajib diisi jika alur mendadak dipilih, dengan batas maksimal 300 karakter.

## Risiko

- Apakah cuti mendadak memerlukan status terpisah di state machine/database (misal: 'EMERGENCY_SUBMITTED') sebelum ditinjau, atau tetap menggunakan status 'SUBMITTED' seperti alur standar?
- Apakah rekan cadangan harus berstatus aktif atau berada di departemen yang sama belum didefinisikan dalam BPMN contract.
- Apakah ketersediaan daftar pilihan rekan cadangan harus memuat dropdown karyawan aktif dari listEmployees alih-alih text input bebas?
- Apakah rekan cadangan harus melakukan konfirmasi persetujuan kesediaan terlebih dahulu sebelum manajer meninjau cuti mendadak?
- Apakah pengisian alasan mendadak dan rekan cadangan dilakukan dalam dua transaksi terpisah atau sekaligus dalam satu form pada implementasi UI/usecase?
- Jika pengajuan biasa tidak divalidasi secara terpisah dari pengajuan mendadak di usecase/handler, permintaan cuti non-darurat dapat salah memicu validasi alasan darurat atau rekan cadangan.
- Perbedaan status transisi di Store.SaveEmergencyDetails (apakah menuju EMERGENCY_DETAILS_SUBMITTED atau langsung SUBMITTED) dapat menyebabkan inkonsistensi state machine.

## Temuan reviewer lain

- **medium** (S1, S2): Inkonsistensi antara langkah S1 dan alasan ruled-out C1 state.guard / C5 ui.status_label: S1 menambahkan status baru 'PENDING_EMERGENCY_DETAILS' dan 'EMERGENCY_DETAILS_SUBMITTED', sedangkan checklist ruled-out menyatakan tidak ada status baru dan dokumen tetap berstatus SUBMITTED.
- **low** (S1, S4, S8, S9, S11): Batasan panjang teks alasan cuti mendadak sebanyak 300 karakter (MaxUrgentReasonLength = 300) ditentukan dalam rencana tanpa disebutkan dalam kontrak bisnis atau diagram proses BPMN.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveEmergencyDetails`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::failures`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 13 calls · 90468 tokens · 67 s
