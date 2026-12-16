# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Tambah kolom dan pembaruan tipe data untuk alur verifikasi cuti baru

Buat migrasi baru (000003_extended_leave_flow.up.sql) untuk menambahkan peran 'hrd' pada tabel employees, serta menambahkan kolom penugasan pengganti (delegate_id) dan status verifikasi baru pada tabel leave_requests.

- Migrasi 000003_extended_leave_flow.up.sql berhasil dieksekusi tanpa error.
- Karyawan dengan role 'hrd' dapat disimpan ke dalam tabel employees.
- Kolom delegate_id ada pada tabel leave_requests dan memiliki constraint yang mencegah pemohon menjadi penggantinya sendiri.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests ADD COLUMN delegate_id TEXT REFERENCES employees (id);
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_delegate_diff CHECK (delegate_id IS NULL OR delegate_id <> employee_id);
```

## S2 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan mapper untuk menyertakan delegate_id

Perbarui konstanta selectRequest di adapter postgres agar mengambil delegate_id dan sesuaikan fungsi pemindaian baris (scan) terkait.

- selectRequest menyertakan COALESCE(r.delegate_id, '') pada urutan kolom yang sesuai.
- Pemindaian hasil kueri ke struct domain.LeaveRequest berjalan dengan sukses saat membaca delegate_id.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, COALESCE(r.delegate_id, ''), r.created_at, r.decided_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S3 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Tambah peran HRD dan trace ID BPMN untuk tugas-tugas baru

Menambahkan konstanta RoleHRD pada tipe Role, konstanta Trace untuk tugas LV-015 (Verifikasi oleh HRD), LV-016 (Tunjuk pengganti tugas), LV-017 (Kabari rekan satu tim), dan LV-018 (Titipkan pekerjaan ke rekan). Menambahkan error baru seperti ErrSubstituteSelf jika pengganti adalah pemohon itu sendiri.

- Konstanta RoleHRD bernilai 'hrd' terdefinisi.
- Konstanta trace BPMN TraceVerifyHRD, TraceAssignSubstitute, TraceNotifyTeam, dan TraceHandoverWork terdefinisi.
- ErrSubstituteSelf terdefinisi untuk validasi penunjukan pengganti.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

var (
	ErrSubstituteSelf = errors.New("substitute cannot be the applicant")
)

const (
	TraceSubmit            = "LV-001"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
	TraceVerifyHRD         = "LV-015"
	TraceAssignSubstitute  = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceHandoverWork      = "LV-018"
)
```

## S4 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Implementasikan logika alur cuti panjang dan singkat pada service aplikasi

Tambahkan method untuk memproses verifikasi HRD (LV-015), penunjukan tugas pengganti (LV-016) yang memvalidasi pengganti bukan pemohon, serta konfirmasi tugas rekan untuk cuti singkat (LV-017 dan LV-018). Tambahkan DTO yang relevan.

- Metode AssignSubstitute menolak pemohon menjadi penggantinya sendiri dengan ErrSubstituteSelf.
- Metode AssignSubstitute hanya dapat dijalankan oleh RoleManager.
- Metode VerifyHRD hanya dapat dijalankan oleh RoleHRD.
- Pencatatan trace BPMN menggunakan id trace yang sesuai.

```go
type AssignSubstituteInput struct {
	SubstituteID string `json:"substitute_id"`
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID string, in AssignSubstituteInput) error {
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
	if in.SubstituteID == req.EmployeeID {
		return domain.ErrSubstituteSelf
	}
	return s.Store.RecordTask(ctx, requestID, domain.TraceAssignSubstitute, actor.ID)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	return s.Store.RecordTask(ctx, requestID, domain.TraceVerifyHRD, actor.ID)
}
```

## S5 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.Register

Daftarkan endpoint baru untuk tugas HRD, pengganti cuti, dan rekan kerja

Menambahkan route HTTP untuk endpoint verifikasi HRD, penunjukan pengganti tugas, notifikasi rekan satu tim, dan penitipan pekerjaan rekan, serta menambahkan mapping error domain baru pada fungsi fail.

- Route POST /api/v1/leave-requests/{id}/verify-hrd terdaftar dan memanggil service VerifyHRD.
- Route POST /api/v1/leave-requests/{id}/assign-substitute terdaftar, memparsing body JSON, dan memanggil service AssignSubstitute.
- Route POST /api/v1/leave-requests/{id}/notify-team dan handover terdaftar.
- ErrSubstituteSelf mengembalikan respons HTTP 400 Bad Request.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverWork)
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in application.AssignSubstituteInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

## S6 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui panel review untuk mendukung penunjukan pengganti tugas dan verifikasi HRD

Sesuaikan komponen antarmuka panel review agar menampilkan opsi penunjukan pengganti tugas (LV-016) jika pengajuan cuti lebih dari 5 hari saat ditinjau atasan, serta tombol/tindakan verifikasi untuk peran HRD (LV-015).

- Jika request.days > 5, pilihan pengganti tugas ditampilkan pada review item atasan.
- Pemohon tidak muncul dalam daftar opsi karyawan pengganti.
- Komponen review panel menangani alur aksi verifikasi HRD.

```tsx
export function ReviewItem({ actorId, request, onDecided, employees }: ReviewItemProps) {
  const [substituteId, setSubstituteId] = useState("");
  const isLongLeave = request.days > 5;
  const eligibleSubstitutes = (employees || []).filter(e => e.id !== request.employeeId);

  return (
    <li className="leave-review__item">
      {/* ... existing details ... */}
      {isLongLeave && (
        <label className="leave-review__substitute">
          Tunjuk Pengganti Tugas (LV-016)
          <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
            <option value="">Pilih pengganti...</option>
            {eligibleSubstitutes.map(e => (
              <option key={e.id} value={e.id}>{e.name}</option>
            ))}
          </select>
        </label>
      )}
    </li>
  );
}
```

## S7 [ui] CREATE frontend/features/leave/leave-handover-tasks.tsx · LeaveHandoverTasks

Buat komponen tugas serah terima dan pemberitahuan rekan untuk cuti singkat

Buat komponen UI untuk menyelesaikan task cuti singkat (<= 5 hari): 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) pada lane Karyawan.

- Tersedia antarmuka untuk mencentang/menjalankan 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'.
- Dapat digunakan pemohon saat pengajuan cuti tidak lebih dari 5 hari sesuai alur inclusive gateway.

```tsx
import { useState } from "react";

interface HandoverTasksProps {
  requestId: string;
  onComplete: () => void;
}

export function LeaveHandoverTasks({ requestId, onComplete }: HandoverTasksProps) {
  const [notified, setNotified] = useState(false);
  const [delegated, setDelegated] = useState(false);

  return (
    <section className="leave-card leave-handover">
      <h3>Persiapan Cuti Singkat</h3>
      <label className="leave-handover__item">
        <input type="checkbox" checked={notified} onChange={e => setNotified(e.target.checked)} />
        Kabari rekan satu tim (LV-017)
      </label>
      <label className="leave-handover__item">
        <input type="checkbox" checked={delegated} onChange={e => setDelegated(e.target.checked)} />
        Titipkan pekerjaan ke rekan (LV-018)
      </label>
      <button type="button" disabled={!notified && !delegated} onClick={onComplete}>
        Konfirmasi Persiapan
      </button>
    </section>
  );
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-review__substitute

Tambahkan aturan CSS untuk seleksi pengganti dan penugasan cuti singkat

Menambahkan style untuk elemen select pengganti tugas (.leave-review__substitute) dan styling kotak tugas cuti singkat (.leave-handover).

- Elemen input/select pengganti dan checkbox task tampil rapi dengan margin dan font yang konsisten.

```css
.leave-review__substitute {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-handover {
  display: grid;
  gap: 12px;
  margin-top: 16px;
}

.leave-handover__item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9375rem;
}
```

## S9 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestLongLeaveWorkflowVerificationAndSubstitute

Tambah unit test domain untuk alur cuti panjang (>5 hari) dan cuti singkat

Menambahkan pengujian domain untuk memastikan fungsi verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016) berlaku ketika cuti > 5 hari, serta validasi bahwa pengganti tugas tidak boleh pemohon sendiri.

- Test gagal jika pemohon ditunjuk sebagai pengganti tugasnya sendiri
- Test berhasil jika atasan menunjuk karyawan lain sebagai pengganti tugas untuk cuti > 5 hari

```go
func TestAssignSubstituteRejectsSelf(t *testing.T) {
	req := &LeaveRequest{ID: "req-1", EmployeeID: "e-rina", Days: 6, Status: StatusSubmitted}
	err := req.AssignSubstitute(budi, "e-rina")
	if !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
	err = req.AssignSubstitute(budi, "e-dani")
	if err != nil || req.SubstituteID != "e-dani" {
		t.Fatalf("unexpected assign substitute result: %v", err)
	}
}
```

## S10 [test] MODIFY backend/internal/leave/application/service_test.go · TestVerifyHRDAndAssignSubstituteService

Tambah unit test application service untuk aksi HRD dan Atasan

Menambahkan pengujian service layer untuk VerifyHRD (LV-015) dan AssignSubstitute (LV-016) pada permohonan cuti lebih dari 5 hari, memverifikasi pencatatan event dan transisi state.

- Panggilan service VerifyHRD dan AssignSubstitute mencatat log event trace LV-015 dan LV-016
- Cuti yang diproses berhasil memperbarui data di store

```go
func TestHRDVerificationAndSubstituteFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// submit cuti 6 hari
	req, err := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-06", Reason: "Libur panjang"})
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}
	err = svc.VerifyHRD(context.Background(), "e-hrd", req.ID)
	if err != nil {
		t.Fatalf("verify HRD failed: %v", err)
	}
	err = svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-dani")
	if err != nil {
		t.Fatalf("assign substitute failed: %v", err)
	}
	if len(store.Log) < 3 || store.Log[1].Trace != "LV-015" || store.Log[2].Trace != "LV-016" {
		t.Fatalf("traces LV-015 and LV-016 not recorded properly: %+v", store.Log)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestVerifyHRDAndAssignSubstituteEndpoint

Tambah integration test HTTP handler untuk verifikasi HRD dan penunjukan pengganti

Menguji endpoint API HTTP untuk verifikasi HRD (/api/v1/leave-requests/:id/verify-hrd) dan penunjukan pengganti tugas (/api/v1/leave-requests/:id/assign-substitute) memastikan status code dan respons sesuai.

- Endpoint verify-hrd mengembalikan status 200 OK saat diakses oleh HRD
- Endpoint assign-substitute mengembalikan status 200 OK saat atasan menunjuk pengganti valid

```go
func TestVerifyHRDAndAssignSubstituteHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-01","endDate":"2026-11-07","reason":"Cuti panjang"}`)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify hrd expected 200, got %d", code)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-dani"}`)
	if code != http.StatusOK {
		t.Fatalf("assign substitute expected 200, got %d", code)
	}
}
```

## Risiko

- BPMN tidak menjelaskan secara rinci apakah status cuti perantara (misalnya VERIFIED_BY_HRD atau DELEGATED) disimpan ke kolom status leave_requests atau hanya dicatat sebagai leave_events.
- Apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) pada gateway inklusif bersifat opsional atau keduanya wajib diselesaikan sebelum permintaan cuti berlanjut?
- Apakah verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016) harus diselesaikan sebelum atau sesudah persetujuan manajer (LV-002)?
- Apakah tugas LV-017 dan LV-018 pada inclusive gateway bersifat opsional keduanya atau minimal salah satu harus selesai sebelum merge?
- Apakah verifikasi HRD (LV-015) dan penunjukan pengganti tugas (LV-016) harus dilakukan secara sekuensial atau benar-benar paralel sebelum persetujuan akhir?
- Kriteria evaluasi dan prasyarat percabangan pada inclusive gateway GW-LV-SINGKAT-SPLIT (LV-017 dan LV-018) belum didefinisikan secara spesifik dalam BPMN apakah keduanya opsional, salah satu wajib, atau selalu kedua-duanya dieksekusi.
