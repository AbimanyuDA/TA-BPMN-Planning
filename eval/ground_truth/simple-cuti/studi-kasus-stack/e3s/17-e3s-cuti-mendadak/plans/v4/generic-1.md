# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:40 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti mendadak dan penunjukan rekan cadangan pada proses permohonan cuti. Perubahan mencakup migrasi database untuk kolom cuti mendadak dan rekan cadangan, validasi domain serta application service, penyesuaian pemetaan error HTTP, pembaruan form frontend, dan serangkaian pengujian integrasi maupun unit.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana kondisi 'mendadak' ditentukan secara spesifik dari data input pengguna pada saat pengajuan cuti?
- **Perlu dikonfirmasi**: Apakah jalur 'Tidak' memerlukan status khusus pada database atau tetap menggunakan status standar SUBMITTED?
- **Perlu dikonfirmasi**: Apakah alasan cuti mendadak bersifat opsional ketika pengajuan tidak ditandai sebagai mendadak?
- **Perlu dikonfirmasi**: Apakah rekan cadangan wajib diisi pada setiap pengajuan cuti atau bersifat opsional?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | - | S10 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6, S7 | S9 | S10 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9 | S11, S12 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9 | S11, S12 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom is_emergency, emergency_reason, dan backup_employee_id pada tabel leave_requests

**CREATE** `backend/migrations/000003_emergency_leave_and_backup.up.sql` · disimpulkan · 100%

Buat migrasi SQL baru 000003_emergency_leave_and_backup.up.sql untuk menambahkan kolom is_emergency, emergency_reason dengan batas maksimal 300 karakter, dan backup_employee_id yang merujuk ke tabel employees dengan batasan bukan pemohon sendiri.

**Alasan:** Sesuai aktivitas LV-023 (Tulis alasan cuti mendadak) dan LV-024 (Tunjuk rekan cadangan), tabel leave_requests membutuhkan kolom pendukung dan batasan integritas data.

```sql
ALTER TABLE leave_requests
    ADD COLUMN is_emergency BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN emergency_reason TEXT CHECK (emergency_reason IS NULL OR char_length(emergency_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom is_emergency bertipe BOOLEAN NOT NULL DEFAULT FALSE berhasil ditambahkan ke leave_requests.
- Kolom emergency_reason dibatasi maksimal 300 karakter atau bernilai NULL.
- Kolom backup_employee_id mereferensikan tabel employees(id) dan memiliki constraint tidak boleh sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat skrip rollback migrasi 000003_emergency_leave_and_backup

**CREATE** `backend/migrations/000003_emergency_leave_and_backup.down.sql` · disimpulkan · 100%

Buat skrip rollback migrasi 000003_emergency_leave_and_backup.down.sql untuk mencabut constraint dan menghapus kolom is_emergency, emergency_reason, serta backup_employee_id dari tabel leave_requests.

**Alasan:** Setiap file migrasi PostgreSQL up harus memiliki padanan down untuk memastikan skema database dapat dikembalikan ke keadaan sebelumnya jika migrasi di-rollback.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS emergency_reason,
    DROP COLUMN IF EXISTS is_emergency;
```

**Kriteria penerimaan:**

- Skrip migrasi down berhasil dijalankan tanpa galat pada skema database.
- Constraint check_backup_not_requester dan kolom-kolom baru berhasil dihapus dari tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui kueri Store.Create untuk menyimpan informasi cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui kueri SQL INSERT INTO leave_requests pada Store.Create untuk menyertakan kolom is_emergency, emergency_reason, dan backup_employee_id yang bersumber dari domain.LeaveRequest.

**Alasan:** Adaptor PostgreSQL harus memetakan dan menyimpan atribut cuti mendadak serta rekan cadangan ke dalam basis data saat entitas leave request dibuat.

```go
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, is_emergency, emergency_reason, backup_employee_id, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.IsEmergency, req.EmergencyReason, req.BackupEmployeeID, req.Status, req.CreatedAt,
).Scan(&created.ID); err != nil {
```

**Kriteria penerimaan:**

- Metode Store.Create berhasil mengeksekusi INSERT dengan nilai IsEmergency, EmergencyReason, dan BackupEmployeeID.
- Data permintaan cuti baru tersimpan dengan atribut rekan cadangan dan alasan mendadak secara persisten.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S4. Definisikan konstanta trace BPMN, status transisi, dan guard error cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta TraceEmergencyReason (LV-023) dan TraceBackupColleague (LV-024) serta sentinel error ErrNotMendadak, ErrEmergencyReasonRequired, ErrEmergencyReasonTooLong, dan ErrBackupColleagueSelf. Jelaskan bahwa status dokumen tetap StatusSubmitted saat melalui aktivitas LV-023 dan LV-024 sebelum ditinjau manajer pada LV-002, dan dokumentasikan transisi status dokumen.

**Alasan:** Karena proyek belum memiliki modul state terpisah, manajemen status dan transisi aktivitas BPMN serta guard logika percabangan diatur pada domain leave_request. Dokumen masuk dengan status SUBMITTED setelah LV-001/LV-023/LV-024 dan bertransisi ke APPROVED atau REJECTED.

```go
const (
	TraceEmergencyReason = "LV-023"
	TraceBackupColleague = "LV-024"
)

var (
	ErrNotMendadak             = errors.New("request is not an emergency leave")
	ErrEmergencyReasonRequired = errors.New("emergency reason is required")
	ErrEmergencyReasonTooLong  = errors.New("emergency reason exceeds 300 characters")
	ErrBackupColleagueRequired = errors.New("backup colleague is required")
	ErrBackupColleagueSelf     = errors.New("backup colleague cannot be the requester")
)
```

**Kriteria penerimaan:**

- Trace konstanta TraceEmergencyReason dan TraceBackupColleague tersedia untuk jejak event migrasi.
- Sentinel error guard untuk kondisi mendadak dan validasi input didefinisikan secara eksplisit.
- Siklus hidup dokumen mempertahankan status SUBMITTED melalui alur LV-023 dan LV-024 hingga diputuskan oleh manajer.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model LeaveRequest dan validasi NewRequest untuk cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Tambahkan error guard terkait validasi cuti mendadak dan rekan cadangan (misalnya ErrMendadakReasonRequired, ErrMendadakReasonTooLong, ErrBackupRequired, ErrBackupSelf). Tambahkan field Mendadak, MendadakReason, dan BackupEmployeeID pada struct LeaveRequest, serta perbarui constructor NewRequest untuk memeriksa aturan bisnis: jika mendadak bernilai true, alasan mendadak wajib diisi maksimal 300 karakter dan rekan cadangan wajib dipilih serta bukan pemohon.

**Alasan:** Sesuai keputusan analis C2, C3, dan C4, aturan bisnis domain terkait pembagian cabang mendadak, validasi alasan cuti mendadak (maks 300 karakter), dan penunjukan rekan cadangan (karyawan lain) dievaluasi dalam domain/leave_request.go.

```go
var (
	ErrMendadakReasonRequired = errors.New("emergency reason is required")
	ErrMendadakReasonTooLong  = errors.New("emergency reason exceeds 300 characters")
	ErrBackupRequired         = errors.New("backup employee is required")
	ErrBackupSelf             = errors.New("backup employee cannot be requester")
)

func NewRequest(employee Employee, start, end time.Time, reason string, mendadak bool, mendadakReason, backupID string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	if mendadak {
		mendadakReason = strings.TrimSpace(mendadakReason)
		if mendadakReason == "" {
			return LeaveRequest{}, ErrMendadakReasonRequired
		}
		if len([]rune(mendadakReason)) > 300 {
			return LeaveRequest{}, ErrMendadakReasonTooLong
		}
		if backupID == "" {
			return LeaveRequest{}, ErrBackupRequired
		}
		if backupID == employee.ID {
			return LeaveRequest{}, ErrBackupSelf
		}
	}
	// return LeaveRequest with Mendadak, MendadakReason, BackupEmployeeID
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrMendadakReasonRequired jika mendadak true tetapi mendadakReason kosong.
- NewRequest menghasilkan ErrMendadakReasonTooLong jika mendadakReason melebihi 300 karakter.
- NewRequest menghasilkan ErrBackupSelf jika backupID sama dengan ID pemohon.
- NewRequest berhasil jika mendadak false meskipun mendadakReason atau backupID kosong.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Perbarui SubmitInput dan implementasi Service.Submit untuk parameter cuti mendadak

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Tambahkan field Mendadak, MendadakReason, dan BackupEmployeeID pada SubmitInput. Di dalam method Submit, jika mendadak bernilai true, validasi keberadaan backup employee melalui Store.Employee(ctx, in.BackupEmployeeID) sebelum memanggil domain.NewRequest.

**Alasan:** Sesuai keputusan analis C1, C2, C3, dan C4, application service memproses cabang keputusan mendadak serta meneruskan input ke domain dan store.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	Mendadak         bool   `json:"mendadak"`
	MendadakReason   string `json:"mendadakReason"`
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
	if in.Mendadak && in.BackupEmployeeID != "" {
		if _, err := s.Store.Employee(ctx, in.BackupEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.Mendadak, in.MendadakReason, in.BackupEmployeeID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- SubmitInput dapat menerima field mendadak, mendadakReason, dan backupEmployeeId.
- Service.Submit memanggil Store.Employee untuk memverifikasi rekan cadangan ketika mendadak bernilai true.
- Service.Submit mengembalikan domain error jika validasi di domain.NewRequest gagal.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Daftarkan pemetaan domain error baru ke respons HTTP problem

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 90%

Bergantung pada: S5, S6

Tambahkan pemetaan error ErrMendadakReasonRequired, ErrMendadakReasonTooLong, ErrBackupRequired, dan ErrBackupSelf ke slice failures di adapter http agar mengembalikan status HTTP 400 Bad Request beserta kode error yang sesuai.

**Alasan:** Sesuai keputusan analis C2 dan C3, error dari aturan baru perlu dipetakan ke kode error dan status HTTP yang seragam dengan helper fail.

```go
// In failures slice definition
var failures = []failure{
	// existing failures...
	{domain.ErrMendadakReasonRequired, http.StatusBadRequest, problem{"MENDADAK_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."}},
	{domain.ErrMendadakReasonTooLong, http.StatusBadRequest, problem{"MENDADAK_REASON_TOO_LONG", "Alasan mendadak maksimal 300 karakter."}},
	{domain.ErrBackupRequired, http.StatusBadRequest, problem{"BACKUP_REQUIRED", "Rekan cadangan wajib dipilih."}},
	{domain.ErrBackupSelf, http.StatusBadRequest, problem{"BACKUP_SELF", "Rekan cadangan tidak boleh diri sendiri."}},
}
```

**Kriteria penerimaan:**

- Request dengan mendadak=true tanpa mendadakReason menerima status HTTP 400 dan error code MENDADAK_REASON_REQUIRED.
- Request dengan rekan cadangan diri sendiri menerima status HTTP 400 dan error code BACKUP_SELF.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Perbarui tipe LeaveRequestInput dan fungsi submitLeaveRequest

**MODIFY** `frontend/lib/api.ts` · `LeaveRequestInput` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui interface LeaveRequestInput pada client frontend untuk menyertakan field opsional mendadak, mendadakReason, dan backupEmployeeId.

**Alasan:** Sesuai keputusan analis C3 dan C4 pada layer api.client, frontend client harus dapat mengirimkan alasan cuti mendadak dan rekan cadangan.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  mendadak?: boolean;
  mendadakReason?: string;
  backupEmployeeId?: string;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequestInput mencakup field mendadak, mendadakReason, dan backupEmployeeId.
- Fungsi submitLeaveRequest mengirimkan payload dengan field mendadak, mendadakReason, dan backupEmployeeId ke endpoint /api/v1/leave-requests.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Perbarui formulir pengajuan cuti dengan opsi cuti mendadak, alasan mendadak, dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Menambahkan state dan kontrol input untuk opsi 'Cuti mendadak?' (C2 ui.decision), input textarea 'Alasan cuti mendadak' dengan validasi maksimal 300 karakter dan required jika opsi mendadak dipilih (C3 ui.screen), serta pemilih 'Rekan cadangan' yang memuat karyawan lain bukan pemohon (C4 ui.screen) ke dalam payload submitLeaveRequest.

**Alasan:** Sesuai perubahan BPMN pada gateway GW-LV-MENDADAK dan aktivitas baru 'Tulis alasan cuti mendadak' (maksimal 300 karakter) serta 'Tunjuk rekan cadangan' (karyawan lain, bukan pemohon). Analis memutuskan C2, C3, dan C4 diimplementasikan pada formulir pengajuan cuti LeaveRequestForm.

```tsx
const [isMendadak, setIsMendadak] = useState(false);
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

// di dalam submit:
if (isMendadak && !urgentReason.trim()) {
  setError("Alasan cuti mendadak wajib diisi.");
  return;
}
if (isMendadak && urgentReason.length > 300) {
  setError("Alasan cuti mendadak paling banyak 300 karakter.");
  return;
}
const payload = { startDate, endDate, reason, isMendadak, urgentReason: isMendadak ? urgentReason : undefined, backupEmployeeId: isMendadak ? backupEmployeeId : undefined };
const created = await submitLeaveRequest(actorId, payload);

// di dalam JSX return:
<label className="leave-form__checkbox">
  <input type="checkbox" checked={isMendadak} onChange={(e) => setIsMendadak(e.target.checked)} />
  Cuti mendadak
</label>
{isMendadak && (
  <>
    <label>
      Alasan cuti mendadak
      <textarea required maxLength={300} value={urgentReason} onChange={(e) => setUrgentReason(e.target.value)} />
    </label>
    <label>
      Rekan cadangan
      <select value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)} required>
        <option value="">Pilih rekan cadangan...</option>
        {colleagues.filter((c) => c.id !== actorId).map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
    </label>
  </>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih atau tidak memilih opsi cuti mendadak melalui input formulir.
- Ketika opsi cuti mendadak dipilih, input alasan cuti mendadak dan rekan cadangan muncul.
- Alasan cuti mendadak memiliki validasi wajib diisi dan maksimal 300 karakter.
- Pilihan rekan cadangan hanya menampilkan rekan kerja selain pemohon (actorId).

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S10. Tambah pengujian percabangan cuti mendadak dan reguler pada service.Submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui TestSubmitStoresTheRequestWithItsTrace dan tambahkan kasus pengujian untuk memverifikasi apakah alur cuti mendadak dan cuti reguler (tidak mendadak) mencatat event/trace dan status yang diharapkan secara tepat.

**Alasan:** Perubahan C1 dan C2 memperkenalkan percabangan XOR GW-LV-MENDADAK dengan outcome Mendadak dan Tidak. Unit test pada application service perlu memastikan percabangan tersebut berjalan dan terekam dengan benar.

```go
func TestSubmitBranchesEmergencyAndRegular(t *testing.T) {
	cases := []struct {
		name        string
		isEmergency bool
		reason      string
		backupID    string
		wantTrace   string
	}{
		{"regular leave", false, "Acara keluarga", "", domain.TraceSubmit},
		{"emergency leave", true, "Keperluan mendadak keluarga", "e-dimas", domain.TraceSubmit},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			inp := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: tc.reason, IsEmergency: tc.isEmergency, BackupEmployeeID: tc.backupID}
			got, err := service(store).Submit(context.Background(), "e-rina", inp)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted || store.Log[0].Trace != tc.wantTrace {
				t.Fatalf("got status %v trace %v", got.Status, store.Log[0].Trace)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur pengajuan cuti reguler (tidak mendadak) berhasil tersimpan dengan trace yang sesuai.
- Pengujian memverifikasi alur pengajuan cuti mendadak berhasil tersimpan dengan trace dan atribut terkait.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S11. Tambah pengujian HTTP handler untuk pengajuan cuti mendadak dan validasi input

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui file handler_test.go untuk menguji endpoint POST /api/v1/leave-requests dengan parameter cuti mendadak, validasi panjang alasan mendadak (maksimal 300 karakter), dan penunjukan rekan cadangan yang bukan pemohon.

**Alasan:** C3 menetapkan alasan mendadak wajib dan maksimal 300 karakter, sementara C4 menetapkan rekan cadangan bukan pemohon. HTTP handler test harus memvalidasi payload valid dan skenario penolakan validasi.

```go
func TestSubmitEmergencyLeaveValidation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	longReason := strings.Repeat("a", 301)

	cases := []struct {
		name, body string
		status     int
		code       string
	}{
		{"valid emergency", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Mendadak sakit","isEmergency":true,"backupEmployeeId":"e-dimas"}`, http.StatusCreated, ""},
		{"reason too long", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"` + longReason + `","isEmergency":true,"backupEmployeeId":"e-dimas"}`, http.StatusUnprocessableEntity, "VALIDATION_ERROR"},
		{"backup cannot be self", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Mendadak","isEmergency":true,"backupEmployeeId":"e-rina"}`, http.StatusUnprocessableEntity, "VALIDATION_ERROR"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", c.body)
			if code != c.status {
				t.Fatalf("want status %d, got %d (%v)", c.status, code, body)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti mendadak dengan data valid berhasil mengembalikan HTTP 201 Created.
- Pengajuan dengan alasan cuti mendadak lebih dari 300 karakter mengembalikan HTTP 422.
- Pengajuan dengan rekan cadangan sama dengan pemohon mengembalikan HTTP 422.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Tambah pengujian komponen LeaveRequestForm untuk input cuti mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui leave-request-form.test.tsx untuk memvalidasi interaksi UI: memilih toggle/checkbox cuti mendadak, mengisi alasan cuti mendadak (termasuk batas karakter 300), dan memilih rekan cadangan bukan diri sendiri.

**Alasan:** C3 dan C4 menambahkan input alasan cuti mendadak dan rekan cadangan pada form pengajuan cuti Karyawan, sehingga komponen UI harus diuji terkait rendering dan nilai yang dikirim ke API.

```tsx
it("validates emergency reason and submits emergency leave", async () => {
  const user = userEvent.setup();
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.click(screen.getByLabelText("Cuti Mendadak"));
  await user.type(screen.getByLabelText("Alasan Mendadak"), "Keperluan keluarga mendadak");
  await user.selectOptions(screen.getByLabelText("Rekan Cadangan"), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", {
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Keperluan keluarga mendadak",
    isEmergency: true,
    backupEmployeeId: "e-dimas"
  });
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Form menampilkan input alasan mendadak dan rekan cadangan saat opsi cuti mendadak dipilih.
- Submit memanggil API submitLeaveRequest dengan payload cuti mendadak dan rekan cadangan yang tepat.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini berada di sisi backend/usecase terkait penanganan percabangan jalur proses, belum memerlukan penambahan elemen UI baru untuk keputusan gateway pada tahap ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Endpoint API saat ini belum memerlukan perubahan nilai yang diizinkan untuk keputusan karena penanganan jalur mendadak diproses secara internal melalui service.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-023` `style.screen`: tidak berlaku (Komponen visual menggunakan token dan kelas CSS yang sudah ada tanpa memerlukan perubahan gaya baru.)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `api.errors`: tidak berlaku (Penanganan error menggunakan kode status HTTP dan format error umum yang sudah ada di aplikasi.)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: tidak berlaku (Tidak ada penambahan status baru yang memerlukan label status baru.)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-024` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan token dan komponen yang sesuai dengan layout formulir.)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-024` `api.errors`: tidak berlaku (Aturan validasi untuk rekan cadangan mengikuti penanganan error yang sudah ada.)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Tidak ada status baru yang ditambahkan ke dalam proses.)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S12)

## Asumsi

- Kondisi cuti mendadak dievaluasi berdasarkan input atau parameter yang dikirimkan saat pengajuan permintaan cuti.
- Jalur 'Tidak' pada gateway Cuti mendadak mengarah ke jalur lewati (skip path) tanpa proses tambahan.
- Perubahan ini diasumsikan berjalan berdampingan dengan penambahan tugas terkait cuti mendadak.
- Alasan cuti mendadak disimpan di dalam entitas pengajuan cuti yang ada atau sebagai bagian dari atribut pengajuan.
- Batas maksimal 300 karakter divalidasi baik di sisi frontend maupun backend.
- Rekan cadangan dipilih dari daftar karyawan aktif selain pemohon.
- Kolom untuk rekan cadangan pada database bersifat opsional atau wajib sesuai ketentuan diagram.

## Risiko

- Apakah pengajuan cuti mendadak memerlukan status terpisah (misalnya 'SUBMITTED_EMERGENCY') atau tetap berstatus 'SUBMITTED' seperti cuti biasa perlu dikonfirmasi pada spesifikasi BPMN.
- Apakah cuti mendadak tetap memerlukan persetujuan manajer di proses selanjutnya setelah penggabungan cabang, mengingat C5 menghapus alur langsung ke peninjauan cuti?
- Apakah daftar rekan cadangan perlu memvalidasi kesediaan/kehadiran rekan yang bersangkutan di tanggal cuti, atau cukup memastikan bukan pemohon sendiri?
- Apakah cuti mendadak melewati tahap persetujuan manajer secara otomatis atau tetap memerlukan persetujuan manajer setelah tugas paralel (stack task/split) selesai? Perlu konfirmasi definisi BPMN untuk alur lanjutan.
- Apakah penunjukan rekan cadangan (LV-024) dan pengisian alasan mendadak (LV-023) dijalankan secara sekuensial atau paralel dalam alur diagram BPMN sebelum transisi status SUBMITTED selesai?
- Jika data karyawan cadangan (backup employee) tidak valid atau dinonaktifkan, permohonan cuti mendadak dapat tertolak pada level verifikasi service.

## Temuan reviewer lain

- **medium** (S1, S3, S5, S6, S8): Terdapat inkonsistensi penamaan field antara lapisan database dan domain/usecase/frontend. Di database (S1, S2, S3) digunakan nama 'is_emergency' dan 'emergency_reason', sedangkan di domain, service, dan frontend (S5, S6, S8, S9) digunakan 'mendadak' dan 'mendadakReason'. Disarankan untuk menyelaraskan penamaan (misalnya konsisten menggunakan istilah emergency atau mendadak di seluruh lapisan).
- **low** (S4, S5, S7): Pada S4 didefinisikan sentinel error ErrNotMendadak, ErrEmergencyReasonRequired, ErrEmergencyReasonTooLong, dan ErrBackupColleagueSelf, sedangkan pada S5 dan S7 menggunakan nama error yang berbeda seperti ErrMendadakReasonRequired, ErrMendadakReasonTooLong, ErrBackupRequired, dan ErrBackupSelf. Pastikan nama sentinel error konsisten antara definisi domain dan handler.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::failures`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 11 calls · 70673 tokens · 64 s
