# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Tambah kolom dan peran HRD serta pengganti pada migrasi database

Buat migrasi SQL baru untuk mendukung peran 'hrd' pada tabel employees, serta menambahkan kolom 'delegate_id' (merujuk ke employees) dan status-status baru bila diperlukan oleh tahapan verifikasi HRD dan penunjukan pengganti tugas.

- Migrasi 000003_extended_leave_flow.up.sql dapat dijalankan tanpa error pada skema postgres yang ada.
- Role 'hrd' diizinkan masuk ke tabel employees.
- Kolom delegate_id terpasang pada leave_requests dan memvalidasi bahwa pemohon tidak boleh menjadi pengganti dirinya sendiri.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests ADD COLUMN delegate_id TEXT REFERENCES employees (id);
ALTER TABLE leave_requests ADD CONSTRAINT check_delegate_not_applicant CHECK (delegate_id IS NULL OR delegate_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Buat migrasi down untuk rollback perubahan alur cuti baru

Buat script rollback migrasi untuk menghapus kolom delegate_id dan mengembalikan constraint role employees.

- Migrasi 000003_extended_leave_flow.down.sql dapat dieksekusi untuk membatalkan perubahan skema secara bersih.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_delegate_not_applicant;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS delegate_id;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan store mapping untuk kolom delegate_id

Ubah konstanta selectRequest di adapter postgres untuk menyertakan field delegate_id, dan sesuaikan pemindaian (Scan) pada query-query terkait di Store.

- Query selectRequest menyertakan field delegate_id dengan fallback string kosong jika bernilai NULL.
- Store dapat membaca record yang memiliki nilai delegate_id maupun yang bernilai NULL tanpa error.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, COALESCE(r.delegate_id, ''), r.created_at, r.decided_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Tambah peran HRD dan konstanta trace BPMN baru

Tambahkan RoleHRD ("hrd") ke tipe Role, konstanta trace untuk tugas-tugas baru BPMN (TraceVerifyHRD = "LV-015", TraceAssignSubstitute = "LV-016", TraceNotifyTeam = "LV-017", TraceHandoverWork = "LV-018"), serta error domain yang relevan seperti ErrSelfSubstitute.

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace LV-015, LV-016, LV-017, LV-018 terdefinisi
- ErrSelfSubstitute tersedia di package domain

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverWork     = "LV-018"
)

var ErrSelfSubstitute = errors.New("substitute cannot be the applicant")
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method usecase verifikasi HRD dan penunjukan pengganti

Tambahkan method VerifyHRD untuk mengeksekusi verifikasi cuti oleh HRD (LV-015) dan AssignSubstitute untuk menunjuk rekan pengganti oleh Atasan (LV-016) dengan validasi pengganti bukan pemohon.

- AssignSubstitute menolak jika aktor bukan manajer
- AssignSubstitute mengembalikan ErrSelfSubstitute jika ID pengganti sama dengan pemohon cuti
- Trace yang disimpan ke event sesuai dengan TraceAssignSubstitute

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID string, leaveID string, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	req, err := s.Store.Get(ctx, leaveID)
	if err != nil {
		return err
	}
	if req.EmployeeID == substituteID {
		return domain.ErrSelfSubstitute
	}
	return s.Store.UpdateSubstitute(ctx, leaveID, substituteID, domain.TraceAssignSubstitute)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.Register

Daftarkan endpoint baru untuk verifikasi HRD dan penunjukan pengganti tugas

Tambahkan rute HTTP baru pada Handler.Register untuk endpoint POST /api/v1/leave-requests/{id}/verify-hrd dan POST /api/v1/leave-requests/{id}/substitute beserta fungsi handler yang sesuai.

- Endpoint POST /api/v1/leave-requests/{id}/substitute menerima payload JSON berisi substitute_id
- Mengembalikan status 200 OK saat berhasil dan error mapping standar saat gagal

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in struct{ SubstituteID string `json:"substitute_id"` }
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.AssignSubstitute(r.Context(), actor(r), id, in.SubstituteID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui panel review untuk mendukung penunjukan pengganti tugas dan verifikasi HRD

Sesuaikan form review pengajuan cuti. Jika pengajuan cuti lebih dari 5 hari, tampilkan input pemilihan karyawan pengganti tugas (LV-016) untuk role Atasan/Manager dengan memvalidasi bahwa pengganti bukan pemohon cuti itu sendiri. Sediakan juga elemen aksi verifikasi untuk pengguna dengan peran HRD (LV-015).

- ReviewItem menampilkan dropdown penunjukan pengganti tugas ketika cuti > 5 hari dan peran peninjau adalah manager/atasan.
- Pemohon cuti tidak muncul dalam opsi dropdown pengganti tugas.
- Aksi verifikasi tersedia untuk pengguna dengan peran HRD ketika cuti > 5 hari.

```tsx
interface ReviewItemProps {
  actorId: string;
  actorRole?: string;
  request: LeaveRequest;
  employees?: Employee[];
  onDecided: (req: LeaveRequest) => void;
}

// Di dalam ReviewItem:
const [substituteId, setSubstituteId] = useState("");
const isLongLeave = request.days > 5;
const isManager = actorRole === "manager";
const isHrd = actorRole === "hrd";

// Saat render:
{isLongLeave && isManager && (
  <label className="leave-form__field">
    Pengganti Tugas (Wajib)
    <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
      <option value="">Pilih pengganti...</option>
      {employees?.filter((e) => e.id !== request.employeeId).map((e) => (
        <option key={e.id} value={e.id}>{e.name}</option>
      ))}
    </select>
  </label>
)}
```

## S8 [ui] CREATE frontend/features/leave/leave-short-tasks.tsx · LeaveShortTasks

Buat komponen tugas koordinasi untuk cuti singkat

Buat komponen UI baru untuk menangani tugas inklusif cuti singkat (<= 5 hari): LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') yang dilakukan oleh Karyawan (pemohon). Komponen menyajikan checklist atau aksi konfirmasi mandiri oleh pemohon.

- Komponen LeaveShortTasks hanya ditampilkan untuk pengajuan cuti yang berdurasi 5 hari atau kurang.
- Komponen menyediakan kontrol untuk menandai tugas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan').

```tsx
import React, { useState } from "react";
import { LeaveRequest } from "@/types/leave";

interface LeaveShortTasksProps {
  request: LeaveRequest;
  onTaskUpdated?: (updated: LeaveRequest) => void;
}

export function LeaveShortTasks({ request, onTaskUpdated }: LeaveShortTasksProps) {
  const [notifiedTeam, setNotifiedTeam] = useState(false);
  const [delegatedWork, setDelegatedWork] = useState(false);

  if (request.days > 5) return null;

  return (
    <div className="leave-card leave-tasks">
      <h3>Koordinasi Cuti Singkat</h3>
      <label className="leave-task__item">
        <input type="checkbox" checked={notifiedTeam} onChange={(e) => setNotifiedTeam(e.target.checked)} />
        Kabari rekan satu tim (LV-017)
      </label>
      <label className="leave-task__item">
        <input type="checkbox" checked={delegatedWork} onChange={(e) => setDelegatedWork(e.target.checked)} />
        Titipkan pekerjaan ke rekan (LV-018)
      </label>
    </div>
  );
}
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-tasks

Tambahkan gaya styling untuk penugasan koordinasi cuti singkat dan pemilihan pengganti tugas

Definisikan aturan CSS kelas .leave-tasks, .leave-task__item, dan .leave-form__field di frontend/features/leave/leave.css agar selaras dengan desain leave-card dan form yang sudah ada.

- Kelas .leave-tasks memberikan tata letak vertikal rapi untuk daftar tugas koordinasi.
- Kelas .leave-task__item dan .leave-form__field selaras dengan tipografi dan margin pada elemen leave-card yang sudah ada.

```css
.leave-tasks {
  margin-top: 16px;
  display: grid;
  gap: 12px;
}

.leave-task__item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-form__field {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  margin-top: 8px;
}
```

## S10 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestWorkflowBranching

Tambahkan unit test domain untuk alur verifikasi cuti panjang vs singkat

Tambahkan pengujian domain untuk memeriksa aturan branching cuti > 5 hari (verifikasi HRD LV-015 dan tunjuk pengganti LV-016 oleh atasan dengan validasi bahwa pengganti bukan pemohon) serta alur <= 5 hari (LV-017 dan LV-018).

- Pengujian memverifikasi bahwa penunjukan pengganti tugas pada cuti > 5 hari menolak ID yang sama dengan pemohon (LV-016).
- Pengujian memverifikasi penunjukan pengganti oleh atasan berhasil jika kandidat adalah karyawan lain.

```go
func TestAssignSubstituteCannotBeApplicant(t *testing.T) {
	req, _ := NewRequest(rina, day(1), day(10), "Libur panjang", now)
	if req.Days <= 5 {
		t.Fatalf("expected days > 5, got %d", req.Days)
	}
	err := req.AssignSubstitute(budi, rina.ID) // atasan budi mencoba menunjuk rina (pemohon)
	if !errors.Is(err, ErrSubstituteCannotBeApplicant) {
		t.Fatalf("want ErrSubstituteCannotBeApplicant, got %v", err)
	}
	err = req.AssignSubstitute(budi, "e-siti")
	if err != nil || req.SubstituteID != "e-siti" {
		t.Fatalf("failed to assign valid substitute: %v", err)
	}
}
```

## S11 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceLongAndShortLeaveFlows

Tambahkan pengujian use case service untuk verifikasi HRD dan penunjukan pengganti

Uji alur service saat memproses cuti panjang (> 5 hari) yang memerlukan verifikasi HRD (LV-015) dan atasan menunjuk pengganti (LV-016), serta pencatatan trace log yang sesuai.

- Service memproses alur cuti > 5 hari dengan memvalidasi tindakan LV-015 dan LV-016.
- Store log merekam event trace untuk setiap task yang diselesaikan.

```go
func TestLongLeaveRequiresHRDAndSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longInput := SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-10", Reason: "Cuti panjang"}
	req, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}

	err = svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-siti")
	if err != nil {
		t.Fatalf("assign substitute failed: %v", err)
	}
	err = svc.VerifyHRD(context.Background(), "e-hrd", req.ID)
	if err != nil {
		t.Fatalf("hrd verification failed: %v", err)
	}
	if len(store.Log) < 3 {
		t.Fatalf("expected events for submit, substitute, and HRD verify, got %+v", store.Log)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestHandlerLongLeaveApprovalFlow

Tambahkan endpoint test HTTP untuk verifikasi HRD dan penunjukan pengganti

Uji pemanggilan endpoint HTTP untuk task penunjukan pengganti oleh atasan (/api/v1/leave-requests/:id/substitute) dan verifikasi HRD (/api/v1/leave-requests/:id/verify-hrd).

- Endpoint penunjukan pengganti mengembalikan HTTP 200 dengan payload pengganti yang valid.
- Endpoint verifikasi HRD mengembalikan HTTP 200 jika dipanggil oleh HRD.

```go
func TestLongLeaveHTTPFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	longPayload := `{"startDate":"2026-11-01","endDate":"2026-11-10","reason":"Cuti panjang"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longPayload)
	if code != http.StatusCreated {
		t.Fatalf("submit failed: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	subBody := `{"substituteId":"e-siti"}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", subBody)
	if code != http.StatusOK {
		t.Fatalf("assign substitute failed: %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify HRD failed: %d", code)
	}
}
```

## Risiko

- BPMN tidak mendefinisikan perubahan status eksplisit untuk cuti ketika melewati percabangan paralel/inklusif (apakah status antara seperti 'PENDING_HRD' atau 'PENDING_DELEGATE' diperlukan, atau tetap menggunakan 'SUBMITTED').
- BPMN tidak merinci data apa yang harus dicatat pada database saat tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) selesai dijalankan.
- Bagaimana kriteria kondisi untuk inclusive gateway GW-LV-SINGKAT-SPLIT bagi tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018)? BPMN tidak menjelaskan apakah kedua tugas wajib diselesaikan atau opsional bagi cuti <= 5 hari.
- Apakah verifikasi HRD (LV-015) dapat menghasilkan keputusan penolakan mandiri atau hanya persetujuan administratif pendamping penunjukan pengganti?
- Apakah tugas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') bersifat wajib diselesaikan keduanya atau salah satu saja sebelum cuti singkat dapat disetujui, mengingat keduanya diapit oleh inclusive gateway?
- Apakah penunjukan pengganti tugas (LV-016) dan verifikasi HRD (LV-015) harus selesai bersamaan (join) sebelum keputusan akhir manajer, atau penunjukan pengganti tugas merupakan bagian dari form persetujuan itu sendiri?
- BPMN tidak mendefinisikan apakah LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') merupakan checklist manual di antarmuka pengguna atau memerlukan pencatatan aksi khusus ke backend API.
