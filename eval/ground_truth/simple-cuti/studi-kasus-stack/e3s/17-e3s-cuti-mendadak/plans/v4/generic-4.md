# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:44 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti mendadak pada alur pengajuan cuti. Implementasi mencakup penambahan kolom migrasi database, validasi domain untuk alasan mendadak dan pemilihan rekan cadangan, integrasi use case service, pemetaan error HTTP handler, pembaruan form di frontend, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan wajib dilakukan saat mengajukan cuti mendadak?
- **Perlu dikonfirmasi**: Apakah flag mendadak harus disimpan sebagai kolom baru di tabel leave_requests atau cukup diproses dalam logika service?
- **Perlu dikonfirmasi**: Bagaimana penamaan kolom secara spesifik di database untuk alasan cuti mendadak jika berbeda dengan alasan biasa?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan bersifat wajib atau opsional bagi setiap pengajuan cuti?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S3, S4, S5 | S7, S8 | S9 |
| Ajukan permintaan cuti · `ADD_BRANCH` | S1 | S3, S4, S5 | S7, S8 | S9 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | S10, S11 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7, S8 | S9, S11 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom emergency_reason, backup_colleague_id, dan perbarui batasan status serta pemohon

**CREATE** `backend/migrations/000003_emergency_leave_and_backup.up.sql` · disimpulkan · 95%

Buat migrasi baru untuk menambahkan kolom emergency_reason dan backup_colleague_id ke tabel leave_requests, memperbarui check constraint status bila diperlukan untuk transisi cuti mendadak, serta memastikan backup_colleague_id merujuk ke tabel employees dan bukan pemohon itu sendiri.

**Alasan:** Sesuai aturan bahwa migrasi lama (000001 dan 000002) sudah berjalan dan tidak boleh diubah langsung. Migrasi baru 000003 diperlukan untuk menyimpan data alasan mendadak (maksimal 300 karakter sesuai C3) dan rekan cadangan (karyawan lain, bukan pemohon sesuai C4).

```sql
ALTER TABLE leave_requests
    ADD COLUMN is_emergency BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN emergency_reason TEXT CHECK (emergency_reason IS NULL OR char_length(emergency_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_colleague_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_applicant CHECK (backup_colleague_id IS NULL OR backup_colleague_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom is_emergency, emergency_reason, dan backup_colleague_id berhasil ditambahkan pada tabel leave_requests.
- Panjang emergency_reason dibatasi maksimal 300 karakter jika diisi.
- Constraint memastikan backup_colleague_id tidak sama dengan employee_id pemohon.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

### Backend

#### S2. Perbarui fungsi persistensi store untuk mendukung kolom cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Perbarui query INSERT pada Store.Create dan/atau tambahkan metode persistensi untuk menangani is_emergency, emergency_reason, dan backup_colleague_id pada tabel leave_requests.

**Alasan:** Mendukung penulisan data baru yang diterima dari aktivitas 'Tulis alasan cuti mendadak' (C3) dan 'Tunjuk rekan cadangan' (C4) ke database PostgreSQL.

```go
func (s Store) UpdateEmergencyDetails(ctx context.Context, id string, emergencyReason string, backupID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_reason = $2, backup_colleague_id = $3
WHERE id::text = $1 AND is_emergency = TRUE`,
			id, emergencyReason, backupID)
		if err != nil {
			return fmt.Errorf("update emergency details: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- Store dapat menyimpan emergency_reason dan backup_colleague_id ke database.
- Query memeriksa baris yang terpengaruh dan mengembalikan error bila pembaruan gagal atau data tidak ditemukan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui entitas LeaveRequest dan logika NewRequest dengan guard untuk cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Tambahkan error sentinel ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, dan ErrBackupCannotBeSelf. Perluas struct LeaveRequest dan fungsi NewRequest agar menerima isMendadak (bool), urgentReason (string), serta backupID (string). Jika isMendadak true, pastikan urgentReason tidak kosong dan maksimal 300 karakter, serta backupID tidak kosong dan bukan pemohon sendiri.

**Alasan:** Sesuai aturan gateway BPMN GW-LV-MENDADAK dan aktivitas baru penulisan alasan serta penunjukan rekan cadangan (C1, C2, C3, C4).

```go
var (
	ErrUrgentReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan cuti mendadak maksimal 300 karakter")
	ErrBackupRequired       = errors.New("rekan cadangan wajib dipilih")
	ErrBackupCannotBeSelf   = errors.New("rekan cadangan tidak boleh diri sendiri")
)

func NewRequest(employee Employee, start, end time.Time, reason string, isMendadak bool, urgentReason, backupID string, now time.Time) (LeaveRequest, error) {
	// ... validasi dasar tanggal dan reason ...
	if isMendadak {
		urgentReason = strings.TrimSpace(urgentReason)
		if urgentReason == "" {
			return LeaveRequest{}, ErrUrgentReasonRequired
		}
		if len([]rune(urgentReason)) > 300 {
			return LeaveRequest{}, ErrUrgentReasonTooLong
		}
		backupID = strings.TrimSpace(backupID)
		if backupID == "" {
			return LeaveRequest{}, ErrBackupRequired
		}
		if backupID == employee.ID {
			return LeaveRequest{}, ErrBackupCannotBeSelf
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

- NewRequest menghasilkan ErrUrgentReasonRequired jika isMendadak true dan urgentReason kosong.
- NewRequest menghasilkan ErrUrgentReasonTooLong jika panjang karakter urgentReason melebihi 300.
- NewRequest menghasilkan ErrBackupRequired jika isMendadak true dan backupID kosong.
- NewRequest menghasilkan ErrBackupCannotBeSelf jika backupID sama dengan employee.ID.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Perbarui SubmitInput dan use case Service.Submit untuk percabangan cuti mendadak

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perluas struct SubmitInput dengan field IsMendadak (bool), UrgentReason (string), dan BackupEmployeeID (string). Pada Service.Submit, jika IsMendadak bernilai true dan BackupEmployeeID terisi, verifikasi keberadaan karyawan rekan cadangan melalui s.Store.Employee(ctx, in.BackupEmployeeID) sebelum memanggil domain.NewRequest.

**Alasan:** Menerapkan aturan use case branching untuk cuti mendadak dan memvalidasi eksistensi rekan cadangan di store.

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

- SubmitInput mendukung parsing JSON isMendadak, urgentReason, dan backupEmployeeId.
- Jika in.IsMendadak true dan in.BackupEmployeeID tidak ditemukan di Store, mengembalikan error employee not found.
- Berhasil menyimpan permohonan cuti mendadak beserta alasan dan ID rekan cadangan.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S5. Daftarkan pemetaan status HTTP dan error code API untuk validasi cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Perbarui pemetaan error pada tabel failures di adapter HTTP untuk error domain terkait cuti mendadak (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupCannotBeSelf) menggunakan status 422 Unprocessable Entity (atau 400 Bad Request) secara konsisten dan kode error yang sesuai spesifikasi respon API.

**Alasan:** Menangani checklist api.errors untuk LV-024 (dan LV-001) agar error domain dipetakan secara eksplisit ke status HTTP 422 dan error code standar.

```go
var failures = [...]struct {
	err     error
	status  int
	problem problem
}{
	// ... existing failures ...
	{domain.ErrUrgentReasonRequired, http.StatusUnprocessableEntity, problem{"URGENT_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."}},
	{domain.ErrUrgentReasonTooLong, http.StatusUnprocessableEntity, problem{"URGENT_REASON_TOO_LONG", "Alasan cuti mendadak maksimal 300 karakter."}},
	{domain.ErrBackupRequired, http.StatusUnprocessableEntity, problem{"BACKUP_REQUIRED", "Rekan cadangan wajib dipilih."}},
	{domain.ErrBackupCannotBeSelf, http.StatusUnprocessableEntity, problem{"BACKUP_CANNOT_BE_SELF", "Rekan cadangan tidak boleh diri sendiri."}},
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests mengembalikan status 422 dengan problem URGENT_REASON_REQUIRED jika alasan mendadak tidak diisi pada pengajuan mendadak.
- Endpoint POST /api/v1/leave-requests mengembalikan status 422 dengan problem BACKUP_CANNOT_BE_SELF jika pemohon menunjuk dirinya sendiri.
- Endpoint POST /api/v1/leave-requests mengembalikan status 422 dengan problem BACKUP_REQUIRED jika rekan cadangan kosong pada cuti mendadak.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S6. Perbarui antarmuka LeaveRequestInput dan tipe LeaveRequest pada API client frontend

**MODIFY** `frontend/lib/api.ts` · `LeaveRequestInput` · disimpulkan · 95%

Bergantung pada: S3, S4

Tambahkan atribut isMendadak?: boolean, urgentReason?: string, dan backupEmployeeId?: string pada LeaveRequestInput dan LeaveRequest di frontend/lib/api.ts agar klien dapat mengirim dan menerima data permohonan cuti mendadak.

**Alasan:** Mendukung panggilan klien API untuk penulisan alasan mendadak dan penunjukan rekan cadangan.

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
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  createdAt: string;
}
```

**Kriteria penerimaan:**

- submitLeaveRequest mengirimkan payload JSON yang memuat isMendadak, urgentReason, dan backupEmployeeId.
- Tipe response LeaveRequest menyertakan field permohonan cuti mendadak.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S7. Perbarui LeaveRequestForm dengan input cuti mendadak, alasan mendadak, dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan checkbox/state 'isUrgent' (Cuti mendadak). Jika dicentang, tampilkan input 'urgentReason' dengan validasi wajib diisi dan atribut maxLength 300 sesuai catatan diagram ('Tulis alasan cuti mendadak'). Tampilkan juga dropdown pilihan 'backupEmployeeId' ('Tunjuk rekan cadangan') yang menampilkan daftar karyawan lain selain pemohon (actorId) dan wajib dipilih jika mendadak. Sesuaikan payload pengiriman fungsi submitLeaveRequest.

**Alasan:** Memenuhi aktivitas penanganan cabang XOR GW-LV-MENDADAK untuk keputusan cuti mendadak, tugas C3 ('Tulis alasan cuti mendadak' dengan batasan 300 karakter), dan tugas C4 ('Tunjuk rekan cadangan' bukan pemohon).

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees?: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, employees = [], onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [isUrgent, setIsUrgent] = useState(false);
  const [urgentReason, setUrgentReason] = useState("");
  const [backupEmployeeId, setBackupEmployeeId] = useState("");
  // ...
  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      {/* dates and standard reason */}
      <label className="leave-checkbox">
        <input type="checkbox" checked={isUrgent} onChange={(e) => setIsUrgent(e.target.checked)} /> Cuti mendadak
      </label>
      {isUrgent && (
        <>
          <label>Alasan cuti mendadak
            <textarea required maxLength={300} value={urgentReason} onChange={(e) => setUrgentReason(e.target.value)} />
          </label>
          <label>Rekan cadangan
            <select required value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)}>
              <option value="">Pilih rekan cadangan</option>
              {employees.filter((e) => e.id !== actorId).map((e) => (
                <option key={e.id} value={e.id}>{e.name}</option>
              ))}
            </select>
          </label>
        </>
      )}
      {/* submit button */}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Checkbox 'Cuti mendadak' dapat dicentang atau tidak dicentang.
- Ketika 'Cuti mendadak' aktif, input alasan mendadak tampil dengan batas maksimal 300 karakter dan bersifat required.
- Dropdown rekan cadangan menampilkan daftar karyawan selain pemohon (actorId) dan wajib dipilih saat cuti mendadak.
- Form mengirim data startDate, endDate, reason, isUrgent, urgentReason, dan backupEmployeeId ke fungsi submitLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Teruskan daftar employees ke LeaveRequestForm di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6

Mengoper properti `employees` dari state yang ada di `LeaveWorkspace` ke komponen `LeaveRequestForm` agar form dapat menampilkan opsi rekan cadangan yang bukan pemohon.

**Alasan:** LeaveRequestForm membutuhkan daftar karyawan untuk pemilihan rekan cadangan (C4) sesuai daftar karyawan yang telah dimuat di LeaveWorkspace.

```tsx
<div className="leave-grid">
  {!manager && (
    <LeaveRequestForm
      actorId={actorId}
      employees={employees}
      onSubmitted={() => reload()}
    />
  )}
  <LeaveList title="Riwayat pengajuan" requests={requests} showEmployee={manager} />
</div>
```

**Kriteria penerimaan:**

- LeaveRequestForm menerima prop `employees` dari state `LeaveWorkspace`.
- Daftar karyawan selain `actorId` dapat diteruskan dan dirender dalam form pengajuan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S9. Tambah unit test untuk percabangan cuti mendadak dan validasi rekan cadangan pada service submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan kasus uji di backend/internal/leave/application/service_test.go untuk memverifikasi alur pengajuan cuti mendadak (dengan alasan cuti mendadak dan rekan cadangan yang valid), alur cuti normal (bukan mendadak), serta penolakan jika rekan cadangan adalah pemohon sendiri.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C4, service layer perlu memverifikasi transisi branch 'Mendadak' dan 'Tidak' serta aturan bahwa rekan cadangan tidak boleh merupakan pemohon sendiri.

```go
func TestSubmitMendadakBranchAndBackup(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Rekan cadangan sama dengan pemohon harus ditolak
	_, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		IsMendadak: true, AlasanMendadak: "Darurat keluarga", BackupEmployeeID: "e-rina",
	})
	if !errors.Is(err, ErrInvalidBackup) {
		t.Fatalf("want ErrInvalidBackup, got %v", err)
	}

	// Kasus sukses cuti mendadak dengan rekan cadangan yang valid
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		IsMendadak: true, AlasanMendadak: "Darurat keluarga", BackupEmployeeID: "e-dimas",
	})
	if err != nil || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected submit: %v, got %+v", err, got)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti mendadak dengan rekan cadangan sama dengan pemohon mengembalikan ErrInvalidBackup.
- Pengajuan cuti mendadak dengan data valid berhasil tersimpan beserta ID rekan cadangan dan alasan mendadak.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S10. Tambah skenario uji HTTP handler untuk validasi panjang alasan cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan skenario uji dalam tabel kasus TestErrorsMapToStatusAndCode untuk memastikan bahwa alasan cuti mendadak yang melebihi batas 300 karakter atau kosong saat mendadak bernilai true akan menghasilkan status 422 Unprocessable Entity.

**Alasan:** Menguji kontrak API HTTP sesuai catatan BPMN pada aktivitas 'Tulis alasan cuti mendadak': 'Alasan mendadak wajib diisi, paling banyak 300 karakter.'

```go
func TestSubmitMendadakValidation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	longReason := strings.Repeat("a", 301)
	bodyJSON := fmt.Sprintf(`{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","isMendadak":true,"alasanMendadak":"%s","backupEmployeeId":"e-dimas"}`, longReason)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_REASON" {
		t.Fatalf("want 422 INVALID_REASON, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests dengan alasan cuti mendadak > 300 karakter menghasilkan respons HTTP 422 Unprocessable Entity dan kode INVALID_REASON.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S11. Tambah uji komponen frontend untuk input alasan cuti mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan pengujian komponen React di leave-request-form.test.tsx untuk memvalidasi tampilan bidang input alasan cuti mendadak dan rekan cadangan saat opsi mendadak dipilih, validasi batas panjang karakter 300, serta payload yang dikirim saat tombol submit diklik.

**Alasan:** Sesuai keputusan analis untuk C3 dan C4, UI component test harus memverifikasi apa yang ditampilkan dan apa yang dikirim ke API submitLeaveRequest.

```tsx
it("submits mendadak leave request with backup and mendadak reason", async () => {
  const user = userEvent.setup();
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText("Cuti mendadak"));
  await user.type(screen.getByLabelText("Alasan mendadak"), "Urusan darurat");
  await user.selectOptions(screen.getByLabelText("Rekan cadangan"), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    isMendadak: true,
    alasanMendadak: "Urusan darurat",
    backupEmployeeId: "e-dimas",
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Komponen menampilkan kolom alasan mendadak dan pemilihan rekan cadangan ketika checkbox cuti mendadak diaktifkan.
- submitLeaveRequest dipanggil dengan data isMendadak, alasanMendadak, dan backupEmployeeId yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S9)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `style.screen`: tidak berlaku (Styling yang ada sudah mencukupi komponen form dan tidak memerlukan token atau kelas CSS baru.)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan pada proses ini.)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S11)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-024` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan token atau kelas gaya khusus di luar kelas tata letak leave.css yang sudah ada.)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan oleh penambahan tugas Tunjuk rekan cadangan.)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S11)

## Asumsi

- Kondisi 'mendadak' dikirimkan sebagai bagian dari input pengajuan cuti dari antarmuka pengguna.
- Validasi alasan mendadak mengikuti aturan maksimal 300 karakter sesuai catatan pada diagram.
- Kondisi cuti mendadak dikirimkan sebagai bagian dari input payload saat pengajuan cuti dilakukan.
- Alasan cuti mendadak wajib diisi jika alur mendadak dipilih oleh karyawan.
- Batas maksimal 300 karakter divalidasi baik pada sisi frontend maupun backend.
- Rekan cadangan dipilih dari daftar karyawan aktif yang bukan pemohon cuti.
- ID rekan cadangan disimpan sebagai kolom referensi ke tabel employees.

## Risiko

- Apakah transisi pengisian alasan mendadak dan penunjukan rekan cadangan memerlukan status baru dalam enum status cuti (misalnya 'PENDING_EMERGENCY_DETAILS'), atau tetap menggunakan status 'SUBMITTED' dengan flag status internal?
- Apakah penunjukan rekan cadangan memerlukan konfirmasi/persetujuan dari rekan cadangan yang bersangkutan sebelum pengajuan diproses lebih lanjut, ataukah murni bersifat penugasan sepihak saat pengajuan?
- Apakah rekan cadangan harus memiliki peran (Role) tertentu selain bukan pemohon, atau departemen/divisi yang sama dengan pemohon?
- Penetapan limit 300 karakter pada alasan darurat berpotensi menolak input pengguna jika pemangku kepentingan menginginkan panjang karakter yang berbeda.

## Temuan reviewer lain

- **medium** (S3, S7, S10, S11): Pada S3, aturan panjang maksimal 300 karakter untuk alasan cuti mendadak ditetapkan tanpa adanya ketentuan eksplisit pada diagram BPMN atau kontrak bisnis.
- **low** (S3, S4, S6, S7): Nama atribut antara frontend dan backend sedikit berbeda (isUrgent vs isMendadak), disarankan diseragamkan agar konsisten di seluruh lapisan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- item: a db step cannot address this checklist item (`state.guard`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::failures`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 11 calls · 73479 tokens · 65 s
