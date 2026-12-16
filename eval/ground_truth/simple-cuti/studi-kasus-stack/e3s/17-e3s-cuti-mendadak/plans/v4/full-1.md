# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:35 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti mendadak yang mencakup percabangan paralel untuk mengisi alasan mendadak dan menunjuk rekan cadangan. Perubahan meliputi skema database, aturan domain dan validasi usecase, handler API, form input UI di frontend, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah rekan cadangan harus divalidasi keberadaannya di dalam database saat pengajuan cuti mendadak dilakukan?
- **Perlu dikonfirmasi**: Apakah jalur 'Tidak' pada gateway Cuti mendadak memerlukan penanganan khusus di antarmuka pengguna atau cukup melanjutkan ke alur normal?
- **Perlu dikonfirmasi**: Bagaimana batasan karakter untuk alasan cuti mendadak divalidasi di sisi antarmuka?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan memerlukan penyimpanan data relasional tambahan ke tabel lain atau cukup dicatat dalam bentuk teks?
- **Perlu dikonfirmasi**: Bagaimana sistem harus memvalidasi agar rekan cadangan yang dipilih benar-benar bukan pemohon itu sendiri secara spesifik di level backend?
- **Perlu dikonfirmasi**: Apakah ada batasan khusus untuk pemilihan rekan cadangan berdasarkan departemen atau tim yang sama?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4, S5 | S8 | S12 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1 | S3, S4 | S6 | S12, S13 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S9, S10, S11 | S7, S13, S14 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S9 | S12, S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk field cuti mendadak dan rekan cadangan

**CREATE** `backend/migrations/000003_emergency_leave.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Menambahkan kolom emergency_reason dan backup_colleague_id pada tabel leave_requests, memperbarui batasan status jika diperlukan untuk mendukung alur cuti mendadak, serta menambahkan foreign key dan check constraint agar rekan cadangan bukan pemohon itu sendiri.

**Alasan:** Sesuai keputusan analis untuk C4 dan C5 serta diagram alur, cuti mendadak memerlukan penyimpanan alasan mendadak (maksimal 300 karakter) dan rekan cadangan (karyawan lain). Migrasi baru 000003 dibuat mengikuti nomor urut migrasi terakhir (000002).

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_reason TEXT CHECK (emergency_reason IS NULL OR char_length(emergency_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_colleague_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_backup_not_requester CHECK (backup_colleague_id IS NULL OR backup_colleague_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_leave.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom emergency_reason menolak teks dengan panjang lebih dari 300 karakter.
- Kolom backup_colleague_id memvalidasi relasi ke tabel employees dan gagal jika bernilai sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

### Backend

#### S2. Perbarui Store PostgreSQL untuk menyimpan field cuti mendadak

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sesuaikan query insert pada metode Create (dan query pembacaan/pembaruan terkait) di postgres adapter untuk menyertakan emergency_reason dan backup_colleague_id.

**Alasan:** Setelah skema tabel diubah pada migrasi 000003, adapter database Store harus menyelaraskan pemetaan struct domain ke query SQL agar data alasan mendadak dan rekan cadangan tersimpan ke basis data.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, emergency_reason, backup_colleague_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.EmergencyReason, req.BackupColleagueID,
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

- Metode Store.Create berhasil mengeksekusi query dengan nilai emergency_reason dan backup_colleague_id.
- ID permintaan cuti yang baru tetap dikembalikan dengan benar beserta event yang tersimpan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui entitas domain dan fungsi NewRequest untuk cabang cuti mendadak dan validasi blok paralel

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2

Menambahkan atribut IsMendadak, UrgentReason, dan BackupEmployeeID pada struct LeaveRequest. Menambahkan konstanta batas karakter MaxUrgentReasonLength (300) dan error domain ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrSelfBackup. Memperbarui NewRequest agar memvalidasi kedua tugas paralel (alasan mendadak dan rekan cadangan) harus lengkap jika IsMendadak bernilai true sebelum pengajuan dapat dilanjutkan (after_block guard).

**Alasan:** Sesuai keputusan analis C1, C3, C4, dan C5, ketika jalur cuti mendadak dipilih, dua tugas paralel ('Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan') harus diselesaikan dan divalidasi secara ketat sebelum status SUBMITTED terbentuk dan proses menuju tahap berikutnya.

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired = errors.New("urgent reason required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds max length")
	ErrBackupRequired       = errors.New("backup employee required")
	ErrSelfBackup           = errors.New("backup employee cannot be applicant")
)

func NewRequest(employee Employee, start, end time.Time, reason string, isMendadak bool, urgentReason, backupID string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrTooLong
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	if len([]rune(reason)) > MaxReasonLength {
		return LeaveRequest{}, ErrReasonTooLong
	}
	if isMendadak {
		urgentReason = strings.TrimSpace(urgentReason)
		if urgentReason == "" {
			return LeaveRequest{}, ErrUrgentReasonRequired
		}
	if len([]rune(urgentReason)) > MaxUrgentReasonLength {
			return LeaveRequest{}, ErrUrgentReasonTooLong
		}
		backupID = strings.TrimSpace(backupID)
		if backupID == "" {
			return LeaveRequest{}, ErrBackupRequired
		}
	if backupID == employee.ID {
			return LeaveRequest{}, ErrSelfBackup
		}
	}
	return LeaveRequest{
		EmployeeID:       employee.ID,
		EmployeeName:     employee.Name,
		StartDate:        start,
		EndDate:          end,
		Days:             days,
		Reason:           reason,
		IsMendadak:       isMendadak,
		UrgentReason:     urgentReason,
		BackupEmployeeID: backupID,
		Status:           StatusSubmitted,
		CreatedAt:        now,
	}, nil
}
```

**Kriteria penerimaan:**

- Fungsi NewRequest mengembalikan ErrUrgentReasonRequired jika isMendadak=true dan urgentReason kosong.
- Fungsi NewRequest mengembalikan ErrUrgentReasonTooLong jika urgentReason lebih dari 300 karakter.
- Fungsi NewRequest mengembalikan ErrBackupRequired jika isMendadak=true dan backupID kosong.
- Fungsi NewRequest mengembalikan ErrSelfBackup jika backupID sama dengan employee.ID pemohon.
- Jika isMendadak=false, nilai urgentReason dan backupID diabaikan dan pengajuan tetap valid.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Perbarui SubmitInput dan Service.Submit untuk mengeksekusi cabang cuti mendadak dan validasi rekan cadangan

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2

Menambahkan IsMendadak, UrgentReason, dan BackupEmployeeID pada struct SubmitInput. Pada method Submit, jika IsMendadak=true, pastikan rekan cadangan diverifikasi keberadaannya via s.Store.Employee dan tolak jika salah satu cabang paralel belum valid melalui domain.NewRequest sebelum menyimpan data.

**Alasan:** Memenuhi aturan usecase untuk cabang cuti mendadak, penyelesaian blok paralel dalam satu transaksi pengajuan, serta memastikan rekan cadangan terdaftar dan valid di sistem.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	IsMendadak       bool   `json:"isMendadak"`
	UrgentReason     string `json:"urgentReason"`
	BackupEmployeeID string `json:"backupEmployeeId"`
}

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
	if in.IsMendadak && in.BackupEmployeeID != "" {
		if _, err := s.Store.Employee(ctx, in.BackupEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.IsMendadak, in.UrgentReason, in.BackupEmployeeID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Method Service.Submit mem-parsing field IsMendadak, UrgentReason, dan BackupEmployeeID dari SubmitInput.
- Jika IsMendadak=true dan BackupEmployeeID tidak ditemukan pada Store.Employee, pengembalian error diteruskan.
- Jika salah satu dari alasan mendadak atau rekan cadangan tidak valid, blok menolak pengajuan (after_block guarantee).
- Data permintaan cuti tersimpan dengan status SUBMITTED setelah seluruh syarat cabang terpenuhi.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui pemetaan error HTTP handler untuk error domain cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 100%

Bergantung pada: S3, S4

Menambahkan entri mapping error domain baru (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrSelfBackup) ke slice failures pada handler.go dengan status HTTP 422 Unprocessable Entity dan kode problem sesuai konvensi.

**Alasan:** Handler HTTP menerjemahkan error domain dari use case pengajuan cuti mendadak menjadi kode HTTP 422 dan respon JSON problem yang dapat dikonsumsi frontend.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{domain.ErrUrgentReasonRequired, http.StatusUnprocessableEntity, problem{"URGENT_REASON_REQUIRED", "Alasan mendadak wajib diisi."}},
	{domain.ErrUrgentReasonTooLong, http.StatusUnprocessableEntity, problem{"URGENT_REASON_TOO_LONG", "Alasan mendadak paling banyak 300 karakter."}},
	{domain.ErrBackupRequired, http.StatusUnprocessableEntity, problem{"BACKUP_REQUIRED", "Rekan cadangan wajib dipilih."}},
	{domain.ErrSelfBackup, http.StatusUnprocessableEntity, problem{"SELF_BACKUP", "Rekan cadangan harus karyawan lain, bukan pemohon."}},
}
```

**Kriteria penerimaan:**

- ErrUrgentReasonRequired menghasilkan respons HTTP 422 dengan code 'URGENT_REASON_REQUIRED'.
- ErrUrgentReasonTooLong menghasilkan respons HTTP 422 dengan code 'URGENT_REASON_TOO_LONG'.
- ErrBackupRequired menghasilkan respons HTTP 422 dengan code 'BACKUP_REQUIRED'.
- ErrSelfBackup menghasilkan respons HTTP 422 dengan code 'SELF_BACKUP'.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S6. Perbarui interface LeaveRequestInput, LeaveRequest, dan fungsi submitLeaveRequest di client frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S3, S4

Menambahkan field opsional isMendadak?: boolean, urgentReason?: string, dan backupEmployeeId?: string pada interface LeaveRequestInput dan tipe LeaveRequest. Memastikan fungsi submitLeaveRequest meneruskan parameter tersebut dalam body JSON.

**Alasan:** Memungkinkan layar UI pengajuan cuti mengirimkan data alasan cuti mendadak dan rekan cadangan secara terintegrasi ke backend API.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  isMendadak?: boolean;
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
  isMendadak?: boolean;
  urgentReason?: string;
  backupEmployeeId?: string;
  status: string;
  createdAt: string;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequestInput dan LeaveRequest memiliki field isMendadak, urgentReason, dan backupEmployeeId.
- Fungsi submitLeaveRequest mengirimkan JSON payload dengan field-field baru tersebut ke endpoint POST /api/v1/leave-requests.

**Bukti:**

- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Teruskan daftar karyawan ke LeaveRequestForm untuk pemilihan rekan cadangan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Mengoper prop employees ke komponen LeaveRequestForm di dalam LeaveWorkspace agar form dapat menampilkan opsi pemilihan rekan cadangan selain pemohon yang sedang aktif.

**Alasan:** Sesuai keputusan analis C1 [ui.decision] dan exemplar LeaveWorkspace, form pengajuan membutuhkan daftar karyawan untuk validasi dan pemilihan rekan cadangan saat pengajuan cuti mendadak.

```tsx
<LeaveRequestForm
  actorId={actorId}
  employees={employees.filter((e) => e.id !== actorId)}
  onSubmitted={() => reload()}
/>
```

**Kriteria penerimaan:**

- LeaveRequestForm menerima daftar karyawan selain aktor yang sedang aktif.
- Komponen LeaveWorkspace tetap berhasil memuat dan menampilkan form tanpa error.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambahkan opsi cuti mendadak, input alasan mendadak, dan dropdown rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5, S6, S7

Menambahkan checkbox 'Cuti mendadak?', input textarea alasan cuti mendadak (wajib diisi, maxLength 300), serta select dropdown untuk rekan cadangan (karyawan lain, bukan pemohon). Menambahkan validasi saat pengiriman formulir.

**Alasan:** Sesuai C4 dan C5 serta diagram BPMN, pemohon yang memilih cuti mendadak wajib mengisi alasan mendadak maksimal 300 karakter dan menunjuk rekan cadangan yang bukan dirinya sendiri.

```tsx
const [isMendadak, setIsMendadak] = useState(false);
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

// di dalam submit:
if (isMendadak && (!urgentReason.trim() || !backupEmployeeId)) {
  setError("Alasan mendadak dan rekan cadangan wajib diisi.");
  return;
}

// di dalam JSX form:
<label className="leave-checkbox">
  <input type="checkbox" checked={isMendadak} onChange={(e) => setIsMendadak(e.target.checked)} />
  Cuti mendadak
</label>
{isMendadak && (
  <>
    <label>
      Alasan Cuti Mendadak
      <textarea required maxLength={300} value={urgentReason} onChange={(e) => setUrgentReason(e.target.value)} />
    </label>
    <label>
      Rekan Cadangan
      <select required value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)}>
        <option value="">Pilih rekan cadangan</option>
        {employees?.map((emp) => (
          <option key={emp.id} value={emp.id}>{emp.name}</option>
        ))}
      </select>
    </label>
  </>
)}
```

**Kriteria penerimaan:**

- Checkbox 'Cuti mendadak' dapat dicentang/diaktifkan.
- Input alasan mendadak memiliki atribut maxLength=300 dan wajib diisi saat opsi mendadak aktif.
- Dropdown rekan cadangan hanya menampilkan rekan kerja lain dan wajib dipilih saat opsi mendadak aktif.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Perbarui mapping status untuk mendukung alur cuti mendadak jika diperlukan

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 90%

Bergantung pada: S5, S6, S7

Memastikan konstanta STATUS_LABEL di frontend/features/leave/status.ts mendefinisikan label status yang relevan untuk alur pengajuan dan tampilan daftar cuti.

**Alasan:** Sesuai keputusan analis pada C4 [ui.status_label], memastikan tabel dan panel status pada antarmuka dapat menampilkan status yang valid sesuai alur pengajuan cuti.

```typescript
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Diajukan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL mengekspor semua label status yang ditampilkan pada leave-list.
- Tidak ada error rendering status pada tabel riwayat cuti.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tambahkan gaya tampilan untuk checkbox dan textarea cuti mendadak

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Menambahkan styling CSS untuk `.leave-checkbox` dan field form tambahan agar konsisten dengan tema layout leave.css.

**Alasan:** Elemen checkbox dan textarea baru membutuhkan pengaturan margin, display, dan alignment agar selaras dengan input form yang sudah ada.

```css
.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9375rem;
  cursor: pointer;
}

.leave-checkbox input[type="checkbox"] {
  width: auto;
  margin: 0;
  cursor: pointer;
}
```

**Kriteria penerimaan:**

- Elemen checkbox cuti mendadak tampil rapi dan sejajar dengan label teks.
- Gaya input textarea dan select konsisten dengan elemen input tanggal dan form di leave.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S7. Tambahkan pengujian pemetaan error HTTP untuk validasi cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 100%

Bergantung pada: S3, S4

Menambahkan test case pada TestErrorsMapToStatusAndCode untuk memverifikasi respon error HTTP saat pengajuan cuti mendadak tidak menyertakan alasan mendadak, alasan melebihi batas karakter, rekan cadangan kosong, atau rekan cadangan adalah pemohon sendiri.

**Alasan:** Menjamin bahwa endpoint pengajuan cuti memberikan error status 422 dan kode error yang sesuai spesifikasi untuk aturan pengajuan mendadak.

```go
		{"urgent reason missing", "POST", "/api/v1/leave-requests", "e-rina",
			`{"startDate":"2026-11-20","endDate":"2026-11-21","reason":"Cuti","isMendadak":true,"backupEmployeeId":"e-dimas"}`,
			http.StatusUnprocessableEntity, "URGENT_REASON_REQUIRED"},
		{"self backup", "POST", "/api/v1/leave-requests", "e-rina",
			`{"startDate":"2026-11-20","endDate":"2026-11-21","reason":"Cuti","isMendadak":true,"urgentReason":"Darurat","backupEmployeeId":"e-rina"}`,
			http.StatusUnprocessableEntity, "SELF_BACKUP"},
```

**Kriteria penerimaan:**

- TestErrorsMapToStatusAndCode lulus pengujian saat menguji payload cuti mendadak tanpa alasan mendadak dengan kode 'URGENT_REASON_REQUIRED'.
- TestErrorsMapToStatusAndCode lulus pengujian saat pemohon menunjuk dirinya sendiri sebagai rekan cadangan dengan kode 'SELF_BACKUP'.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Perbarui unit test pengajuan cuti untuk mendukung alur cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8, S9

Tambahkan pengujian kasus pengajuan cuti reguler dan cuti mendadak. Pada pengajuan cuti mendadak, verifikasi pencatatan data alasan cuti mendadak dan rekan cadangan serta eksekusi trace/event yang sesuai. Sertakan juga uji validasi penolakan jika pemohon menunjuk dirinya sendiri sebagai rekan cadangan.

**Alasan:** Sesuai keputusan analis pada C1, C3, dan C5 untuk menguji percabangan cuti mendadak, pemenuhan blok paralel, serta penunjukan rekan cadangan pada application service.

```go
func TestSubmitMendadakStoresBackupAndReason(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inputMendadak := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Darurat",
		IsMendadak: true, UrgentReason: "Keluarga sakit", BackupEmployeeID: "e-dimas",
	}
	got, err := svc.Submit(context.Background(), "e-rina", inputMendadak)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.UrgentReason != "Keluarga sakit" || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected mendadak fields: %+v", got)
	}
	// Validasi pemohon tidak boleh menunjuk diri sendiri
	badInput := inputMendadak
	badInput.BackupEmployeeID = "e-rina"
	if _, err := svc.Submit(context.Background(), "e-rina", badInput); err == nil {
		t.Fatal("expected error when backup employee is the requester")
	}
}
```

**Kriteria penerimaan:**

- TestSubmitMendadakStoresBackupAndReason berhasil lolos saat data cuti mendadak valid diberikan.
- Error terjadi saat pemohon menunjuk dirinya sendiri sebagai rekan cadangan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Perbarui unit test komponen LeaveRequestForm untuk input cuti mendadak

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S11

Perbarui suite pengujian frontend LeaveRequestForm untuk memverifikasi toggle/checkbox Cuti Mendadak, input teks alasan cuti mendadak (dengan validasi batas 300 karakter dan keharusan isi), serta pemilihan rekan cadangan sebelum tombol submit ditekan.

**Alasan:** Sesuai keputusan analis pada C3, C4, dan C5 untuk memastikan interaksi UI formulir pengajuan cuti menangani input tambahan untuk cuti mendadak dan mengirimkannya ke API.

```tsx
it("submits mendadak leave with reason and backup employee", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText("Cuti mendadak"));
  await user.type(screen.getByLabelText("Alasan mendadak"), "Urusan mendesak keluarga");
  await user.selectOptions(screen.getByLabelText("Rekan cadangan"), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    isMendadak: true,
    urgentReason: "Urusan mendesak keluarga",
    backupEmployeeId: "e-dimas",
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Pengujian formulir memverifikasi pengiriman payload mendadak ke fungsi API saat opsi cuti mendadak dicentang.
- Formulir memvalidasi kewajiban mengisi alasan mendadak dan rekan cadangan jika opsi mendadak aktif.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

#### S14. Perbarui HTTP handler test untuk alur pengajuan cuti mendadak beserta validasinya

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S11

Tambahkan test case pada TestErrorsMapToStatusAndCode atau uji alur pengajuan cuti mendadak di endpoint POST /api/v1/leave-requests untuk memastikan request cuti mendadak tanpa alasan mendadak atau alasan lebih dari 300 karakter ditolak dengan status unprocessable entity / bad request.

**Alasan:** Sesuai keputusan analis pada C4 untuk menguji transisi dan validasi input HTTP handler cuti mendadak.

```go
func TestSubmitMendadakValidation(t *testing.T) {
	h := server(leavetest.NewStore())
	longReason := strings.Repeat("a", 301)
	badPayload := fmt.Sprintf(`{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","isMendadak":true,"urgentReason":"%s","backupEmployeeId":"e-dimas"}`, longReason)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", badPayload)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_URGENT_REASON" {
		t.Fatalf("want 422 INVALID_URGENT_REASON, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memastikan HTTP handler mengembalikan HTTP 422 jika alasan cuti mendadak melebihi 300 karakter atau kosong saat isMendadak bernilai true.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Perubahan ini tidak melibatkan perubahan state/status baru pada data cuti; 'Tidak' hanya melewati jalur skip yang kembali ke alur normal tanpa menambah status baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan jalur (gateway Cuti mendadak?) belum memerlukan elemen UI tambahan dalam bukti yang ada karena perubahan ini baru sebatas penambahan jalur skip/tidak mendadak.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang terpengaruh langsung oleh jalur 'Tidak' pada gateway cuti mendadak.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: tidak berlaku (Logika cabang untuk jalur 'Tidak' (skip path) tidak mengubah aturan domain inti dari pengajuan cuti yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: tidak berlaku (Pengujian cabang untuk jalur skip belum memerlukan file uji khusus tambahan pada tahap ini.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: tidak berlaku (Tidak diperlukan endpoint terpisah per cabang karena pengajuan diproses dalam satu payload.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: tidak berlaku (Kemajuan cabang paralel diselesaikan dalam satu alur layar pengajuan tanpa indikator terpisah.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-024` `style.screen`: tidak berlaku (Gaya tampilan yang ada pada leave.css dan globals.css sudah mencukupi untuk komponen form tambahan.)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.errors`: tidak berlaku (Aturan error baru ditangani menggunakan mekanisme validasi standar yang sudah ada pada handler.)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan oleh penambahan tugas "Tunjuk rekan cadangan".)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S13)

## Asumsi

- Atribut tambahan untuk alasan cuti mendadak dan rekan cadangan akan dikirimkan melalui payload submit yang sama dengan batasan panjang alasan maksimal 300 karakter.
- Jalur 'Tidak' pada gateway Cuti mendadak mengarah ke jalur skip yang tidak memerlukan perubahan logika penyimpanan data cuti dasar.
- Tidak ada perubahan pada struktur tabel database yang dibutuhkan untuk menangani jalur skip ini.
- Kondisi cuti mendadak dikirimkan sebagai flag tambahan pada saat pengajuan.
- Alasan cuti mendadak disimpan langsung sebagai bagian dari entitas permintaan cuti di basis data.
- Batas karakter paling banyak 300 karakter divalidasi baik di sisi klien maupun di sisi peladen.
- Rekan cadangan dipilih dari daftar karyawan aktif selain pemohon.
- Alasan cuti mendadak dan penunjukan rekan cadangan wajib diisi ketika pengajuan ditandai sebagai mendadak.

## Risiko

- Apakah proses paralel (Tulis alasan cuti mendadak dan Tunjuk rekan cadangan) memerlukan status intermediate terpisah dalam kolom status leave_requests sebelum mencapai status SUBMITTED atau evaluasi manager?
- Apakah rekan cadangan harus memiliki peran (role) tertentu selain bukan pemohon sendiri?
- Apakah rekan cadangan memerlukan tahap konfirmasi persetujuan tersendiri pada diagram BPMN sebelum diteruskan ke peninjauan?
- Apakah penolakan atau validasi batas kuota cuti mendadak memerlukan aturan bisnis tambahan di BPMN saat pemohon mengajukan di luar hari kerja?
- Format payload enum atau penamaan field untuk cuti mendadak (misal isMendadak vs mendadak) perlu dipastikan sinkron dengan kontrak domain/API.
- Jika rekan cadangan yang dipilih berstatus cuti atau tidak aktif, pengajuan cuti mendadak dapat menyebabkan kekosongan operasional jika validasi status rekan tidak dilakukan di usecase.

## Temuan reviewer lain

- **medium** (S3, S9, S13, S14): Aturan batas panjang alasan cuti mendadak sebanyak 300 karakter (MaxUrgentReasonLength) ditentukan sendiri dalam rencana tanpa referensi dari BPMN atau spesifikasi kontrak bisnis.
- **medium** (S12, S14): Pengecualian checklist C2 test.branches tidak tepat karena penambahan jalur skip ('Tidak') tetap merupakan jalur keputusan yang memerlukan pengujian percabangan guna memverifikasi alur tanpa cuti mendadak.
- **low** (S1, S10): Langkah S1 dan S10 menyebutkan pembaruan status cuti jika diperlukan, namun perubahan proses ini tidak memperkenalkan status baru sehingga modifikasi status redundan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 12 calls · 88997 tokens · 73 s
