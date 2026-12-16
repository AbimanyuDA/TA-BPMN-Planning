# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:36 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti mendadak melalui percabangan XOR-AND yang mewajibkan pengisian alasan mendadak dan pemilihan rekan cadangan secara bersamaan. Perubahan mencakup penambahan kolom database baru, validasi domain usecase, penyesuaian handler HTTP dan klien API, penambahan input pada form antarmuka pengguna, serta kelengkapan pengujian di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data rekan cadangan pada entitas permintaan cuti?
- **Perlu dikonfirmasi**: Apakah jalur 'Tidak' pada gateway 'Cuti mendadak?' harus langsung mengarah ke proses peninjauan reguler (LV-002) setelah melewati merge?
- **Perlu dikonfirmasi**: Apakah batasan karakter 300 untuk alasan mendadak memerlukan validasi khusus di backend?
- **Perlu dikonfirmasi**: Bagaimana sistem menentukan secara otomatis apakah suatu pengajuan cuti dikategorikan sebagai 'Mendadak' atau 'Tidak' berdasarkan input dari form?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan wajib diisi atau bersifat opsional bagi setiap pengajuan cuti?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S1, S3, S4, S5 | S7 | S8 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S2 | S1, S3, S4 | - | S8 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S2 | S1, S3, S4, S5 | S6, S7 | S9, S10 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S2 | S1, S3, S4, S5 | S6, S7 | S9, S10 |

## Langkah per lapisan

### Database

#### S2. Tambahkan kolom dan constraint untuk cuti mendadak dan rekan cadangan

**CREATE** `backend/migrations/000003_emergency_leave_fields.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat migrasi SQL baru untuk memperluas tabel leave_requests dengan kolom emergency_reason (maksimal 300 karakter), backup_employee_id (foreign key ke employees dengan batasan bukan pemohon), serta memperbarui check constraint status untuk mendukung status transisi paralel jika diperlukan.

**Alasan:** Sesuai kebutuhan C3, C4, dan C5, serta catatan diagram bahwa pengisian alasan mendadak maksimal 300 karakter dan rekan cadangan bukan merupakan pemohon sendiri.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_reason TEXT CHECK (emergency_reason IS NULL OR char_length(emergency_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom emergency_reason menolak string lebih dari 300 karakter
- Kolom backup_employee_id menolak nilai yang sama dengan employee_id pemohon
- Foreign key backup_employee_id memvalidasi id yang ada pada tabel employees

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S1. Sesuaikan fungsi Create pada Postgres store untuk menyimpan field cuti mendadak

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Perbarui fungsi Create di Postgres adapter store.go agar query INSERT menyertakan backup_employee_id dan emergency_reason dari struct domain.

**Alasan:** Memastikan data yang disimpan oleh aktivitas 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' tersimpan secara persisten ke database saat pembuatan permintaan cuti.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, backup_employee_id, emergency_reason)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.BackupEmployeeID, req.EmergencyReason,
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

- Fungsi Create menyimpan data backup_employee_id dan emergency_reason dengan benar
- Event pembuatan tersimpan pada tabel leave_events bersama data permintaan baru

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S3. Perbarui aturan domain LeaveRequest untuk percabangan cuti mendadak dan blok paralel pengisian data

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2

Menambahkan field IsUrgent, UrgentReason, dan BackupEmployeeID pada model domain LeaveRequest. Menambahkan validasi guard dan sinkronisasi bahwa jika isUrgent bernilai true, maka kedua cabang paralel wajib tuntas bersamaan saat diajukan: UrgentReason wajib diisi (maksimal 300 karakter) dan BackupEmployeeID wajib diisi (bukan pemohon sendiri). Jika salah satu cabang paralel belum tuntas/kosong, tolak pembentukan pengajuan dengan error domain.

**Alasan:** Memenuhi aturan C1, C3, C4, dan C5 untuk sinkronisasi paralel stack XOR-AND cuti mendadak (state.guard, state.sync_all, usecase.guard, usecase.after_block). Sesuai E9 dan E17.

```go
var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds 300 characters")
	ErrBackupRequired       = errors.New("backup employee is required")
	ErrBackupSelf           = errors.New("backup employee cannot be self")
)

func NewRequestWithUrgent(employee Employee, start, end time.Time, reason string, isUrgent bool, urgentReason, backupID string, now time.Time) (LeaveRequest, error) {
	req, err := NewRequest(employee, start, end, reason, now)
	if err != nil {
		return LeaveRequest{}, err
	}
	if isUrgent {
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
			return LeaveRequest{}, ErrBackupSelf
		}
		req.IsUrgent = true
		req.UrgentReason = urgentReason
		req.BackupEmployeeID = backupID
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- NewRequestWithUrgent mengembalikan ErrUrgentReasonRequired jika isUrgent=true dan urgentReason kosong.
- NewRequestWithUrgent mengembalikan ErrUrgentReasonTooLong jika urgentReason > 300 karakter.
- NewRequestWithUrgent mengembalikan ErrBackupRequired jika isUrgent=true dan backupID kosong.
- NewRequestWithUrgent mengembalikan ErrBackupSelf jika backupID sama dengan actor employee.ID.
- NewRequestWithUrgent berhasil membentuk struct LeaveRequest dengan field cuti mendadak terisi lengkap.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Perbarui SubmitInput dan implementasi Service.Submit untuk alur cuti mendadak

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2

Menambahkan IsUrgent, UrgentReason, dan BackupEmployeeID pada SubmitInput. Di fungsi Submit, gunakan NewRequestWithUrgent untuk memvalidasi kelengkapan blok paralel cuti mendadak (alasan dan rekan cadangan) sebelum request disimpan ke Store. Jika salah satu cabang dari blok paralel belum lengkap, UseCase menolak proses lanjut ke penyimpanan atau tahap review.

**Alasan:** Memenuhi alur usecase.branch, usecase.handler, dan usecase.after_block sehingga langkah setelah paralel block menolak berjalan bila cabang paralel belum selesai. Mengikuti konvensi E6, E19, E34.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	IsUrgent         bool   `json:"isUrgent"`
	UrgentReason     string `json:"urgentReason"`
	BackupEmployeeID string `json:"backupEmployeeId"`
}

// Submit is LV-001 (Ajukan permintaan cuti).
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
	req, err := domain.NewRequestWithUrgent(actor, start, end, in.Reason, in.IsUrgent, in.UrgentReason, in.BackupEmployeeID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Service.Submit mem-parsing payload cuti mendadak dan meneruskannya ke NewRequestWithUrgent.
- Service.Submit mengembalikan error domain jika salah satu cabang dalam blok paralel tidak valid atau belum lengkap (usecase.after_block).
- Penyimpanan ke Store hanya terjadi jika seluruh prasyarat cuti mendadak terpenuhi.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan pemetaan error domain cuti mendadak dan rekan cadangan pada failures handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan mapping domain error (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupSelf) ke status BadRequest (400) dengan kode error dan pesan masalah yang tepat pada variabel failures di package http.

**Alasan:** Menjawab checklist api.errors dan api.endpoint untuk error handling C4 dan C5 serta keputusan C1 sesuai konvensi E3, E32, E37.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{domain.ErrUrgentReasonRequired, http.StatusBadRequest, problem{"URGENT_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."}},
	{domain.ErrUrgentReasonTooLong, http.StatusBadRequest, problem{"URGENT_REASON_TOO_LONG", "Alasan cuti mendadak maksimal 300 karakter."}},
	{domain.ErrBackupRequired, http.StatusBadRequest, problem{"BACKUP_REQUIRED", "Rekan cadangan wajib dipilih."}},
	{domain.ErrBackupSelf, http.StatusBadRequest, problem{"BACKUP_CANNOT_BE_SELF", "Rekan cadangan tidak boleh diri sendiri."}},
}
```

**Kriteria penerimaan:**

- Respons HTTP bernilai 400 Bad Request dengan code URGENT_REASON_REQUIRED saat alasan cuti mendadak kosong.
- Respons HTTP bernilai 400 Bad Request dengan code URGENT_REASON_TOO_LONG saat alasan cuti mendadak melebihi 300 karakter.
- Respons HTTP bernilai 400 Bad Request dengan code BACKUP_REQUIRED saat rekan cadangan tidak dipilih.
- Respons HTTP bernilai 400 Bad Request dengan code BACKUP_CANNOT_BE_SELF saat rekan cadangan adalah pemohon sendiri.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S6. Perbarui interface LeaveRequestInput pada klien API frontend

**MODIFY** `frontend/lib/api.ts` · `LeaveRequestInput` · disimpulkan · 95%

Bergantung pada: S3, S4

Memperbarui interface LeaveRequestInput dengan field isUrgent (boolean), urgentReason (string), dan backupEmployeeId (string) opsional agar pemanggil submitLeaveRequest dapat mengirimkan input blok cuti mendadak.

**Alasan:** Menjawab kebutuhan api.client pada C4 dan C5 sesuai pola pemanggilan fungsi klien di E21 dan E31.

```typescript
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  isUrgent?: boolean;
  urgentReason?: string;
  backupEmployeeId?: string;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput menerima field isUrgent, urgentReason, dan backupEmployeeId.
- submitLeaveRequest mengirimkan JSON body dengan atribut baru ke POST /api/v1/leave-requests.

**Bukti:**

- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Perbarui formulir pengajuan cuti dengan opsi cuti mendadak, alasan mendadak, dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Tambahkan state dan input untuk opsi cuti mendadak (checkbox atau toggle 'Cuti mendadak?'). Jika dipilih, tampilkan input alasan cuti mendadak ('Alasan mendadak', required, maxLength 300) dan input rekan cadangan ('Rekan cadangan', required). Validasi bahwa rekan cadangan bukan diri pemohon (actorId) sebelum mengirimkan payload ke fungsi submitLeaveRequest.

**Alasan:** Sesuai keputusan analis untuk perubahan C1, C4, dan C5, proses pengajuan cuti sekarang memiliki cabang cuti mendadak yang memerlukan input alasan mendadak (maksimal 300 karakter) dan penunjukan rekan cadangan yang bukan pemohon.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [isUrgent, setIsUrgent] = useState(false);
  const [urgentReason, setUrgentReason] = useState("");
  const [backupEmployeeId, setBackupEmployeeId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (isUrgent && backupEmployeeId === actorId) {
      setError("Rekan cadangan harus karyawan lain, bukan pemohon.");
      return;
    }
    setSending(true);
    try {
      const payload = {
        startDate,
        endDate,
        reason,
        isUrgent,
        urgentReason: isUrgent ? urgentReason : undefined,
        backupEmployeeId: isUrgent ? backupEmployeeId : undefined,
      };
      const created = await submitLeaveRequest(actorId, payload);
      setStartDate("");
      setEndDate("");
      setReason("");
      setIsUrgent(false);
      setUrgentReason("");
      setBackupEmployeeId("");
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

**Kriteria penerimaan:**

- Formulir menampilkan checkbox atau opsi 'Cuti mendadak?'
- Jika 'Cuti mendadak?' diaktifkan, field 'Alasan mendadak' muncul dengan atribut maxLength 300 dan wajib diisi
- Jika 'Cuti mendadak?' diaktifkan, field 'Rekan cadangan' muncul dan menampilkan pesan kesalahan jika pemohon memilih dirinya sendiri
- Fungsi submitLeaveRequest dipanggil dengan data pengajuan lengkap beserta isUrgent, urgentReason, dan backupEmployeeId jika opsi cuti mendadak dipilih

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S8. Tambah pengujian percabangan cuti mendadak dan penyelesaian stack paralel pada service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S7

Menambahkan sub-test pada service_test.go untuk menguji: (1) percabangan cuti mendadak saat kedua aktivitas paralel (alasan mendadak dan rekan cadangan) terpenuhi, (2) penolakan saat salah satu field wajib pada blok paralel tidak terisi atau tidak valid, dan (3) alur normal (tidak mendadak) tetap berjalan dengan benar.

**Alasan:** Menjawab checklist test.branches untuk C1 dan C3 (stack XOR-AND). Blok paralel mewajibkan pengisian alasan mendadak dan penunjukan rekan cadangan; pengujian harus memverifikasi ketika seluruh cabang selesai, saat salah satu belum lengkap/valid, serta jalur alternatif (tidak mendadak).

```go
func TestSubmitMendadakStackValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Kasus lengkap: kedua cabang terpenuhi
	validIn := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		IsMendadak: true, UrgentReason: "Keluarga sakit", BackupEmployeeID: "e-dimas",
	}
	got, err := svc.Submit(context.Background(), "e-rina", validIn)
	if err != nil || !got.IsMendadak || got.UrgentReason != validIn.UrgentReason {
		t.Fatalf("unexpected error or payload: %v, %+v", err, got)
	}

	// Kasus cabang terbuka: alasan mendadak kosong
	inMissingReason := validIn
	inMissingReason.UrgentReason = ""
	if _, err := svc.Submit(context.Background(), "e-rina", inMissingReason); err == nil {
		t.Fatal("want error when urgent reason is missing in mendadak branch, got nil")
	}

	// Kasus cabang terbuka: rekan cadangan kosong
	inMissingBackup := validIn
	inMissingBackup.BackupEmployeeID = ""
	if _, err := svc.Submit(context.Background(), "e-rina", inMissingBackup); err == nil {
		t.Fatal("want error when backup employee is missing in mendadak branch, got nil")
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti dengan IsMendadak true berhasil jika alasan mendadak dan rekan cadangan diisi lengkap dan valid.
- Pengajuan cuti ditolak jika IsMendadak bernilai true tetapi alasan mendadak kosong.
- Pengajuan cuti ditolak jika IsMendadak bernilai true tetapi rekan cadangan kosong.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S9. Tambah skenario pengujian penolakan batas alasan mendadak dan rekan cadangan pada HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan baris uji pada tabel TestErrorsMapToStatusAndCode untuk memastikan penolakan pengajuan mendadak yang melanggar aturan panjang karakter alasan (lebih dari 300 karakter) dan jika rekan cadangan diisi dengan ID pemohon sendiri.

**Alasan:** Menjawab checklist test.flow untuk C4 dan C5 dengan memverifikasi penolakan (rejected path) dan pemetaan kode HTTP/error code pada adapter HTTP sesuai spesifikasi diagram.

```go
{"urgent reason exceeds 300 chars", "POST", "/api/v1/leave-requests", "e-rina",
	`{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","isMendadak":true,"urgentReason":"` + strings.Repeat("a", 301) + `","backupEmployeeId":"e-dimas"}`,
	http.StatusUnprocessableEntity, "VALIDATION_ERROR"},
{"backup cannot be self", "POST", "/api/v1/leave-requests", "e-rina",
	`{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","isMendadak":true,"urgentReason":"Urgent","backupEmployeeId":"e-rina"}`,
	http.StatusUnprocessableEntity, "INVALID_BACKUP"},
```

**Kriteria penerimaan:**

- Request POST pengajuan cuti mendadak dengan urgentReason > 300 karakter mengembalikan status 422 dan code VALIDATION_ERROR.
- Request POST pengajuan cuti mendadak dengan backupEmployeeId sama dengan actorId mengembalikan status 422 dan code INVALID_BACKUP.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S10. Tambah uji validasi komponen form untuk alasan mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan test case komponen pada leave-request-form.test.tsx yang memverifikasi form saat checkbox cuti mendadak dicentang: menampilkan field alasan mendadak dan pilihan rekan cadangan, memblokir pengajuan jika alasan melebihi 300 karakter atau rekan cadangan adalah pemohon sendiri, dan mengirim payload mendadak saat valid.

**Alasan:** Menjawab checklist test.ui untuk C4 dan C5 dengan memverifikasi perilaku komponen form terhadap field baru, batasan input, dan pengiriman payload API.

```tsx
it("validates urgent reason length and backup employee when urgent leave is selected", async () => {
  const user = userEvent.setup();
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  await user.click(screen.getByLabelText(/cuti mendadak/i));
  await user.type(screen.getByLabelText(/alasan mendadak/i), "a".repeat(301));
  await user.selectOptions(screen.getByLabelText(/rekan cadangan/i), "e-rina");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent(/maksimal 300 karakter/i);
  expect(submit).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Komponen menampilkan pesan error ketika alasan cuti mendadak melebihi 300 karakter.
- Komponen mencegah submit API dipanggil jika rekan cadangan yang dipilih adalah pemohon sendiri.
- Komponen memanggil API submitLeaveRequest dengan payload isMendadak, urgentReason, dan backupEmployeeId yang benar jika valid.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Tidak ada state baru yang memerlukan guard tambahan karena jalur lompatan langsung mengabaikan proses tanpa mengubah status state dasar.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' ditangani oleh komponen baru yang dicakup oleh tugas lain dalam stack XOR-AND, bukan pada layar keputusan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan perubahan nilai keputusan karena percabangan 'Tidak' mengarah ke jalur lewati yang tidak mengubah endpoint pengajuan utama.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: tidak berlaku (Logika percabangan untuk 'Tidak' merupakan jalur lewati kosong (skip path) yang tidak memerlukan pemrosesan khusus di usecase.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: tidak berlaku (Pengujian cabang baru untuk jalur 'Tidak' ditangani melalui pengujian integrasi terkait perubahan stack XOR-AND yang direncanakan oleh analis lain.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: tidak berlaku (Tidak ada penyelesaian tugas paralel independen yang memerlukan endpoint atau use case terpisah.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: tidak berlaku (Endpoint paralel tidak diperlukan karena alur tetap berjalan melalui submit standar.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: tidak berlaku (Progres cabang paralel tidak ditampilkan pada antarmuka saat ini.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: tidak berlaku (Klien frontend menggunakan fungsi submit yang sudah ada.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: tidak berlaku (Komponen UI form pengajuan cuti tidak memerlukan perubahan struktur utama.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: tidak berlaku (Tes yang ada sudah mencakup alur pengajuan cuti dasar.)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan komponen dan token CSS yang memadai tanpa memerlukan berkas atau kelas gaya baru.)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: tidak berlaku (Tidak ada penambahan status baru pada proses ini, status yang ada tetap SUBMITTED, APPROVED, dan REJECTED.)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `style.screen`: tidak berlaku (Styling form yang ada sudah mencukupi dan menggunakan token CSS yang sama tanpa perlu file style baru.)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan oleh penambahan tugas Tunjuk rekan cadangan ini.)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S10)

## Asumsi

- Karyawan dapat memilih apakah cuti yang diajukan bersifat mendadak melalui antarmuka pengguna.
- Panjang alasan mendadak dibatasi maksimal 300 karakter sesuai catatan pada diagram.
- Jalur 'Tidak' pada gateway 'Cuti mendadak?' mengarah ke jalur lewati (skip path) yang melewati tugas-tugas mendadak dan langsung menuju akhir proses atau penggabungan.
- Perubahan terkait tampilan form dan tugas mendadak ditangani sepenuhnya oleh item perubahan C1, C3, C4, dan C5.
- Perubahan struktur stack XOR-AND ditangani oleh pembaruan model proses BPMN tanpa mengubah API utama.
- Validasi alasan cuti mendadak dan rekan cadangan sudah tercakup dalam aturan domain yang ada.
- Pengisian alasan cuti mendadak bersifat wajib hanya ketika alur cuti dikategorikan sebagai mendadak.
- Batas maksimal 300 karakter divalidasi baik di sisi frontend maupun backend.
- Rekan cadangan dipilih dari daftar karyawan aktif yang ada di sistem.
- Validasi bahwa rekan cadangan bukan pemohon dilakukan pada level usecase.

## Risiko

- Apakah pengisian alasan cuti mendadak dan penunjukan rekan cadangan dilakukan dalam transaksi pengajuan yang sama (saat submit form pengajuan pertama kali) atau sebagai update bertahap setelah pengajuan berstatus tertentu? Perlu konfirmasi alur interaksi pengguna dari BPMN.
- Apakah rekan cadangan harus berstatus aktif atau berada dalam departemen yang sama belum dispesifikasikan dalam diagram BPMN selain batasan bukan diri pemohon.
- Apakah rekan cadangan harus dipilih dari dropdown daftar karyawan aktif yang disediakan API atau diinput melalui teks ID/nama karyawan?
- Apakah stack paralel 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' diselesaikan sekaligus saat pengajuan (SUBMITTED) atau memerlukan state intermediate terpisah (misalnya DRAFT/PENDING_EMERGENCY_DETAILS) sebelum siap ditinjau?
- Apakah transisi dan guard status untuk percabangan 'Mendadak' vs 'Tidak' perlu dimodelkan ke dalam state machine terpisah di backend atau cukup dievaluasi di usecase layer saat submit pengajuan?
- Apakah rekan cadangan harus berstatus aktif atau berada dalam satu departemen yang sama dengan pemohon, ataukah cukup validasi bahwa rekan cadangan bukan diri sendiri?
- Apakah rekan cadangan harus berstatus aktif/tersedia saat tanggal cuti diajukan, atau cukup sekadar karyawan yang berbeda dari pemohon?
- Jika data karyawan untuk pemilihan rekan cadangan tidak divalidasi status keaktifannya, ada kemungkinan rekan cadangan yang dipilih tidak dapat menggantikan tugas pemohon cuti.

## Temuan reviewer lain

- **low** (S2, S3, S7, S9, S10): Batasan panjang karakter alasan cuti mendadak (maksimal 300 karakter) didefinisikan pada rencana kerja tanpa disebutkan eksplisit dalam spesifikasi perubahan proses bisnis BPMN. Pastikan batasan ini telah disepakati bersama pihak bisnis.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::NewRequestWithUrgent`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::failures`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 14 calls · 95868 tokens · 59 s
