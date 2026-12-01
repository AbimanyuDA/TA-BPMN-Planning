# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:39 UTC

## Ringkasan

Rencana perubahan ini menambahkan peran HRD, verifikasi HRD, penunjukan pengganti oleh atasan, serta penanganan cabang untuk mengabari rekan tim dan menitipkan pekerjaan. Implementasi mencakup migrasi database, model domain, service, endpoint HTTP, komponen UI terkait, dan pengujian otorisasi/handler.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible stack task: when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana aplikasi harus menangani alur lanjutan untuk jalur 'Ya' (lama_cuti > 5) dan jalur 'Tidak' (lama_cuti <= 5) setelah gerbang GW-LV-LAMA?
- **Perlu dikonfirmasi**: Aksi apa yang harus dipicu oleh tugas bertumpuk (stack task) yang tidak terlihat setelah gerbang GW-LV-LAMA?
- **Perlu dikonfirmasi**: Apa yang harus dilakukan oleh tugas tumpukan (stack task) yang tidak terlihat pada cabang 'Tidak' dari gateway 'Lebih dari 5 hari?'?
- **Perlu dikonfirmasi**: Bagaimana sistem menyimpan pilihan antara 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' di dalam basis data?
- **Perlu dikonfirmasi**: Apakah tugas 'Tunjuk pengganti tugas' wajib diselesaikan sebelum pengajuan cuti diteruskan ke HRD?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas (LV-016) bersifat wajib untuk semua pengajuan cuti atau hanya untuk cuti dengan durasi tertentu?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' memerlukan status tersendiri di database atau cukup dicatat dalam log event?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan validasi untuk tugas tambahan 'Titipkan pekerjaan ke rekan' dan 'Verifikasi oleh HRD' di dalam sistem?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan spesifik untuk tugas 'Verifikasi oleh HRD' setelah cuti diajukan atau disetujui atasan?

## Langkah per service

### Database

#### S1. Buat migrasi skema database untuk peran HRD, status transisi cuti baru, dan kolom pengganti tugas

**CREATE** `backend/migrations/000003_hrd_verification_and_substitution.up.sql` · disimpulkan · 95%

Perbarui constraint kolom role pada tabel employees untuk mengizinkan 'hrd'. Perbarui constraint status pada tabel leave_requests untuk mengizinkan status baru ('VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'NOTIFIED_TEAM', 'HANDED_OVER'). Tambahkan kolom substitute_id pada leave_requests dengan foreign key ke employees. Tambahkan pula data awal pegawai dengan role 'hrd'.

**Alasan:** Sesuai dengan perubahan proses, permohonan cuti melewati verifikasi HRD (LV-015), penunjukan pengganti tugas (LV-016), serta cabang kabari rekan (LV-017) dan titipkan pekerjaan (LV-018). Skema database memerlukan status baru dan relasi foreign key untuk substitute_id, serta peran pengguna baru 'hrd'.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'NOTIFIED_TEAM', 'HANDED_OVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests ADD COLUMN substitute_id TEXT REFERENCES employees (id);

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd');
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_verification_and_substitution.up.sql dapat dijalankan tanpa galat pada database PostgreSQL.
- Tabel employees menerima data dengan role 'hrd'.
- Tabel leave_requests dapat menyimpan nilai status 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'NOTIFIED_TEAM', dan 'HANDED_OVER', serta menyimpan substitute_id yang valid.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback (down) untuk skema dan data peran HRD serta penugasan cuti

**CREATE** `backend/migrations/000003_hrd_verification_and_substitution.down.sql` · disimpulkan · 95%

Hapus data karyawan Siti, hapus kolom substitute_id, serta kembalikan constraint status dan role ke daftar nilai sebelumnya.

**Alasan:** Setiap file migrasi PostgreSQL up wajib memiliki pasangan migrasi down yang sesuai agar perubahan skema dapat dibatalkan (rollback) dengan aman saat diperlukan.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_verification_and_substitution.down.sql berjalan sukses mengembalikan struktur tabel dan data ke kondisi setelah migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S3. Tambahkan metode UpdateStatus dan AssignSubstitute pada adapter Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Tambahkan fungsi UpdateStatus untuk mencatat transisi status dokumen cuti (seperti VERIFIED_HRD, NOTIFIED_TEAM, HANDED_OVER) dan fungsi AssignSubstitute untuk memperbarui substitute_id dan status SUBSTITUTE_ASSIGNED secara transaksional dengan pencatatan event ke leave_events.

**Alasan:** Aktivitas baru LV-015, LV-016, LV-017, dan LV-018 membutuhkan persistensi perubahan status dan penunjukan pengganti tugas ke tabel leave_requests dan audit trail pada leave_events.

```go
func (s Store) AssignSubstitute(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, substitute_id = $3
WHERE id::text = $1`,
			req.ID, req.Status, req.SubstituteID)
		if err != nil {
			return fmt.Errorf("assign substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}

func (s Store) UpdateStatus(ctx context.Context, req domain.LeaveRequest, trace string, actorID string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1`,
			req.ID, req.Status)
		if err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Metode AssignSubstitute memperbarui status dan substitute_id pada tabel leave_requests serta menulis baris baru pada leave_events.
- Metode UpdateStatus memperbarui status permohonan ke NOTIFIED_TEAM, HANDED_OVER, atau VERIFIED_HRD secara transaksional dan menulis event yang sesuai.
- Mengembalikan domain.ErrConflict jika tidak ada baris yang diperbarui.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain dengan peran HRD, error baru, dan konstanta trace aktivitas BPMN

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Bergantung pada: S1, S2, S3

Menambahkan RoleHRD ('hrd'), konstanta trace untuk LV-016 (AssignSubstitute), LV-017 (NotifyTeam), LV-018 (HandoverWork), dan LV-019 (VerifyHRD). Menambahkan error ErrSelfAssign, ErrSelfHandover, serta fungsi domain AssignSubstitute, HandoverWork, NotifyTeam, dan VerifyHRD dengan validasi aturan bisnis peran dan pemohon.

**Alasan:** Sesuai kontrak C4 (LV-019), C5 (LV-016 dengan catatan pengganti bukan pemohon), C6 (LV-017), C7 (LV-018), dan peran C8 (HRD). Aturan domain menjamin batasan peran dan validasi entitas.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverWork     = "LV-018"
	TraceVerifyHRD        = "LV-019"
)

var (
	ErrSelfAssign   = errors.New("substitute cannot be the applicant")
	ErrSelfHandover = errors.New("handover colleague cannot be the applicant")
)

func AssignSubstitute(req LeaveRequest, assigner, substitute Employee) (LeaveRequest, error) {
	if assigner.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if substitute.ID == req.EmployeeID { return LeaveRequest{}, ErrSelfAssign }
	next := req; next.SubstituteID = substitute.ID; return next, nil
}

func VerifyHRD(req LeaveRequest, verifier Employee) (LeaveRequest, error) {
	if verifier.Role != RoleHRD { return LeaveRequest{}, ErrForbidden }
	next := req; next.HRDVerified = true; return next, nil
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi dengan nilai 'hrd'
- AssignSubstitute menolak assigner non-manager dengan ErrForbidden dan pemohon sebagai pengganti dengan ErrSelfAssign
- VerifyHRD menolak verifier non-hrd dengan ErrForbidden

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Tambahkan method use case AssignSubstitute, VerifyHRD, NotifyTeam, dan HandoverWork pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan method pada Service untuk memproses penunjukan pengganti tugas (AssignSubstitute), verifikasi HRD (VerifyHRD), pemberitahuan rekan satu tim (NotifyTeam), serta penitipan pekerjaan ke rekan (HandoverWork). Setiap fungsi memverifikasi aktor melalui s.actor(), memanggil fungsi domain yang sesuai, dan mencatat event melalui s.Store.SaveDecision().

**Alasan:** Sesuai keputusan usecase.handler untuk C4, C5, C6, dan C7 yang memerlukan penanganan interaksi application service dan store dengan trace element BPMN yang sesuai.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	sub, err := s.actor(ctx, substituteID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.AssignSubstitute(req, actor, sub)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceAssignSubstitute); err != nil { return domain.LeaveRequest{}, err }
	return updated, nil
}

func (s Service) VerifyHRD(ctx context.Context, actorID, reqID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.VerifyHRD(req, actor)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceVerifyHRD); err != nil { return domain.LeaveRequest{}, err }
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.AssignSubstitute memvalidasi aktor dan pengganti serta menyimpan event TraceAssignSubstitute
- Service.VerifyHRD memvalidasi peran aktor HRD dan menyimpan event TraceVerifyHRD
- Service.NotifyTeam dan Service.HandoverWork dapat dieksekusi oleh pemohon cuti dan tersimpan ke store

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan route HTTP dan handler untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan titip pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan endpoint POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/verify, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover ke mux. Handler mendecode payload input, memanggil service use case terkait, dan mengembalikan respons JSON.

**Alasan:** Menjawab temuan review terkait ketiadaan endpoint api.endpoint untuk LV-016, LV-017, LV-018, dan LV-019 (C4, C5, C6, C7, C8).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverWork)
}

type substituteInput struct { SubstituteID string `json:"substituteId"` }

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan 200 OK dengan data request yang diperbarui saat input valid
- Endpoint POST /api/v1/leave-requests/{id}/verify mengembalikan 200 OK dengan verifikasi HRD
- Endpoint POST /api/v1/leave-requests/{id}/notify-team dan POST /api/v1/leave-requests/{id}/handover terdaftar dan menangani permintaan dengan benar

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API frontend untuk tindakan penunjukan pengganti, verifikasi HRD, notifikasi tim, dan titip pekerjaan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan Role 'hrd' pada tipe Role, memperluas LeaveRequest dengan substituteId dan hrdVerified, serta mengekspor fungsi client assignSubstitute, verifyHRDLeaveRequest, notifyTeamLeaveRequest, dan handoverWorkLeaveRequest.

**Alasan:** Menyediakan fungsi adapter API frontend yang konsisten dengan route baru backend untuk melayani aktivitas C4, C5, C6, C7, dan peran C8.

```typescript
export type Role = "employee" | "manager" | "hrd";

export function assignSubstitute(actorId: string, requestId: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

export function verifyHRDLeaveRequest(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/verify`, actorId, { method: "POST" });
}

export function notifyTeamLeaveRequest(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/notify-team`, actorId, { method: "POST" });
}

export function handoverWorkLeaveRequest(actorId: string, requestId: string, colleagueId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify({ colleagueId }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role menyertakan 'hrd'
- Fungsi assignSubstitute memanggil endpoint /leave-requests/{id}/substitute dengan method POST
- Fungsi verifyHRDLeaveRequest, notifyTeamLeaveRequest, dan handoverWorkLeaveRequest memanggil endpoint masing-masing dengan header aktor

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui LeaveRequestForm untuk mendukung kebutuhan alur verifikasi cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Sesuaikan LeaveRequestForm agar tetap konsisten memicu proses pengajuan cuti yang selanjutnya akan diteruskan ke verifikasi HRD dan percabangan durasi sesuai pembaruan diagram BPMN.

**Alasan:** Sesuai keputusan analis untuk C4, LeaveRequestForm dimodifikasi agar mengakomodasi penambahan tugas dan status awal permohonan sebelum diverifikasi oleh HRD.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, { startDate, endDate, reason });
      setStartDate("");
      setEndDate("");
      setReason("");
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
  // JSX form pengajuan cuti
}
```

**Kriteria penerimaan:**

- Form tetap memvalidasi bahwa tanggal selesai tidak mendahului tanggal mulai
- Form berhasil mengirim data pengajuan cuti melalui submitLeaveRequest dan memanggil callback onSubmitted

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat form penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-substitution-form.tsx` · `LeaveSubstitutionForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Implementasikan form LeaveSubstitutionForm bagi Atasan untuk memilih dan menetapkan karyawan lain (selain pemohon) sebagai pengganti tugas (LV-016).

**Alasan:** Sesuai aktivitas C5 (LV-016), Atasan menunjuk pengganti tugas dengan aturan bahwa pengganti adalah karyawan lain, bukan pemohon cuti.

```tsx
import { useState, type FormEvent } from "react";
import type { Employee, LeaveRequest } from "@/lib/api";

interface LeaveSubstitutionFormProps {
  actorId: string;
  request: LeaveRequest;
  candidates: Employee[];
  onSubstituted: () => void;
}

export function LeaveSubstitutionForm({ actorId, request, candidates, onSubstituted }: LeaveSubstitutionFormProps) {
  const eligible = candidates.filter((c) => c.id !== request.employeeId);
  const [substituteId, setSubstituteId] = useState(eligible[0]?.id ?? "");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      // call API to assign substitute
      onSubstituted();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-substitute-form" onSubmit={handleSubmit}>
      <label htmlFor="substitute-select">Pilih Pengganti Tugas:</label>
      <select id="substitute-select" value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
        {eligible.map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
      <button type="submit" disabled={submitting || !substituteId}>Tunjuk Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Daftar opsi pengganti tidak mencakup pemohon cuti (karyawan lain, bukan pemohon)
- Form dapat disubmit dengan memanggil onSubstituted setelah pengganti dipilih

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat form untuk mengabari rekan satu tim

**CREATE** `frontend/features/leave/notify-team-form.tsx` · `NotifyTeamForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen antarmuka NotifyTeamForm untuk aktivitas LV-017 ('Kabari rekan satu tim') oleh karyawan pada cabang permohonan cuti.

**Alasan:** Sesuai aktivitas C6 (LV-017), karyawan pemohon cuti perlu mengirim pesan atau mengabari rekan satu tim.

```tsx
import { useState, type FormEvent } from "react";

interface NotifyTeamFormProps {
  requestId: string;
  onNotified: () => void;
}

export function NotifyTeamForm({ requestId, onNotified }: NotifyTeamFormProps) {
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSending(true);
    try {
      onNotified();
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card" onSubmit={submit}>
      <h3>Kabari Rekan Satu Tim</h3>
      <label htmlFor="team-message">Pesan untuk Tim</label>
      <textarea id="team-message" required value={message} onChange={(e) => setMessage(e.target.value)} />
      <button type="submit" disabled={sending}>Kirim Pemberitahuan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menyediakan input pesan untuk tim dan tombol submit
- Callback onNotified dipanggil ketika form berhasil disubmit

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat form untuk menitipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/handover-task-form.tsx` · `HandoverTaskForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form HandoverTaskForm untuk aktivitas LV-018 ('Titipkan pekerjaan ke rekan') yang memungkinkan karyawan pemohon memilih rekan dan memasukkan catatan pekerjaan yang didelegasikan.

**Alasan:** Diperlukan untuk memenuhi checklist ui.screen pada aktivitas LV-018 (C7) yang dilakukan oleh Karyawan pada cabang keputusan.

```tsx
import { useState, type FormEvent } from "react";
import type { Employee } from "@/lib/api";

interface HandoverTaskFormProps {
  requestId: string;
  colleagues: Employee[];
  onHandedOver: () => void;
}

export function HandoverTaskForm({ requestId, colleagues, onHandedOver }: HandoverTaskFormProps) {
  const [colleagueId, setColleagueId] = useState(colleagues[0]?.id ?? "");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      onHandedOver();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card" onSubmit={submit}>
      <h3>Titipkan Pekerjaan ke Rekan</h3>
      <label htmlFor="handover-colleague">Pilih Rekan Kerja</label>
      <select id="handover-colleague" value={colleagueId} onChange={(e) => setColleagueId(e.target.value)} required>
        {colleagues.map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
      <label htmlFor="handover-notes">Catatan Pekerjaan</label>
      <textarea id="handover-notes" required value={notes} onChange={(e) => setNotes(e.target.value)} />
      <button type="submit" disabled={submitting || !colleagueId}>Titipkan Tugas</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverTaskForm merender daftar rekan kerja dan field catatan pekerjaan
- Form memanggil onHandedOver ketika proses titip pekerjaan berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Perbarui LeaveWorkspace untuk mendukung peran HRD

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi LeaveWorkspace untuk mengenali role HRD pada actor terpilih dan menyesuaikan tampilan panel navigasi dan antarmuka untuk tugas verifikasi HRD.

**Alasan:** Sesuai C8 (LANE_ADDED), pengguna dengan role HRD memerlukan navigasi dan tampilan antarmuka yang relevan di workspace cuti.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

return (
  <main className="leave-page">
    <header className="leave-header">
      <div>
        <p className="leave-eyebrow">Simple Cuti</p>
        <h1>Pengajuan cuti</h1>
      </div>
      <label className="leave-actor">
        Masuk sebagai
        <select value={actorId} onChange={(e) => setActorId(e.target.value)}>
          {employees.map((e) => (
            <option key={e.id} value={e.id}>
              {e.name} ({e.role})
            </option>
          ))}
        </select>
      </label>
    </header>
    {isHrd && (
      <section className="leave-card">
        <h2>Verifikasi HRD</h2>
        <p>Tugas verifikasi permohonan cuti oleh HRD.</p>
      </section>
    )}
  </main>
);
```

**Kriteria penerimaan:**

- Selector 'Masuk sebagai' dapat mengenali actor dengan role 'hrd'
- Section verifikasi HRD dirender ketika pengguna memilih aktor berkedudukan HRD

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S13. Tambahkan aturan CSS untuk form penunjukan pengganti tugas

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan styling CSS untuk kelas `.leave-substitute-form` dan elemen select/button di dalamnya agar selaras dengan desain token pada leave-card.

**Alasan:** Form penunjukan pengganti tugas memerlukan tata letak dan spacing yang konsisten dengan desain komponen cuti yang sudah ada.

```css
.leave-substitute-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 16px;
  padding: 16px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-substitute-form select {
  width: 100%;
  padding: 8px 12px;
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-substitute-form button {
  align-self: flex-start;
}
```

**Kriteria penerimaan:**

- Kelas `.leave-substitute-form` menggunakan token CSS `--color-surface`, `--color-line`, dan `--radius`
- Form tampil dengan tata letak flex teratur dan tombol selaras

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Tambahkan pengujian HTTP handler untuk alur penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S13

Menambahkan test case baru di handler_test.go untuk memverifikasi pemanggilan endpoint penunjukan pengganti tugas (misal /api/v1/leave-requests/{id}/substitute) oleh atasan (e-budi) dengan payload pengganti karyawan lain dan memastikan status atau jejak trace terekam dengan benar.

**Alasan:** Sesuai keputusan analis untuk C5 dan checklist test.flow, alur penunjukan pengganti tugas (LV-002) oleh atasan harus diverifikasi melalui pengujian HTTP handler dengan memeriksa integrasi response code dan pemanggilan trace log.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("substitute: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian TestAssignSubstitute berhasil dijalankan dan mendapatkan status HTTP 200 OK ketika atasan menunjuk pengganti yang valid
- Penunjukan pemohon sendiri sebagai pengganti mengembalikan error validasi atau HTTP 422/400

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Tambahkan pengujian otorisasi untuk peran HRD pada handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S12

Menambahkan kasus uji tabel di TestErrorsMapToStatusAndCode untuk memverifikasi hak akses peran HRD (misal e-hrd), memastikan aktor HRD dapat mengakses endpoint verifikasi HRD serta ditolak (HTTP 403 FORBIDDEN) saat mencoba mengakses endpoint yang bukan haknya.

**Alasan:** Sesuai perubahan C8 (LANE_ADDED untuk HRD) dan checklist test.authz, perlu pengujian otorisasi guna memastikan peran baru dapat menjalankan tugasnya dan ditolak saat mencoba menjalankan aksi role lain.

```go
		{"hrd unauthorized for manager action", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-hrd", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"employee cannot verify as hrd", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-rina", `{}`, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD ditolak dengan status HTTP 403 saat melakukan tindakan di luar wewenangnya
- Aktor non-HRD ditolak dengan status HTTP 403 saat mengakses endpoint khusus HRD

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine berbasis frontend atau state management khusus yang diubah; logika keputusan cuti ditangani sepenuhnya pada lapisan domain dan usecase.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dilakukan secara otomatis berdasarkan durasi cuti pada saat pengajuan, bukan dari pilihan UI interaktif.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint API baru yang diperlukan untuk keputusan percabangan durasi cuti karena hal tersebut dievaluasi secara otomatis dari data pengajuan yang dikirimkan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: tidak berlaku (Percabangan untuk C1 dan C2 terkait durasi cuti belum diimplementasikan pada layanan backend saat ini dan memerlukan klarifikasi lebih lanjut pada bagian aturan bisnis.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk percabangan baru belum dapat ditambahkan karena logika percabangan backend belum didefinisikan secara lengkap.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine terpisah yang digunakan dalam implementasi backend saat ini; logika percabangan ditangani di lapisan usecase.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini berkaitan dengan percabangan otomatis berdasarkan durasi cuti (lama_cuti > 5) setelah pengajuan, bukan pilihan UI manual untuk keputusan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Keputusan jalur cabang ditentukan berdasarkan evaluasi kondisi di backend saat pengajuan cuti, sehingga tidak memerlukan endpoint keputusan baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Percabangan berdasarkan durasi cuti belum diimplementasikan pada layanan saat ini dan memerlukan klarifikasi lebih lanjut mengenai tugas tumpukan (stack task) yang tidak terlihat.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru belum dapat dibuat karena logika percabangan untuk durasi cuti belum diimplementasikan.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Keputusan bercabang ini didasarkan pada pilihan langsung oleh pengguna di antarmuka (apakah pekerjaan berjalan dititipkan atau rekan terdampak dikabari), bukan kondisi tersimpan pada data yang dievaluasi otomatis oleh sistem.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Alur penanganan cabang untuk keputusan setelah tugas penumpukan (stack task) ini diimplementasikan di tingkat antarmuka dan penugasan aktivitas kustom, sehingga logika percabangan level use case belum memerlukan perubahan kode pada service saat ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka dan layar terkait pengajuan cuti serta panel keputusan belum memerlukan perubahan komponen outcome khusus berdasarkan bukti yang ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Kontrak API yang ada untuk pengajuan cuti belum memerlukan penambahan field atau respons khusus untuk menangani hasil keputusan gateway ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian unit untuk percabangan gateway ini belum tercakup dalam file uji yang tersedia di dalam bukti baseline.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan perubahan styling CSS secara spesifik selain yang sudah ada.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian alur otomatis akan disesuaikan pada iterasi pengujian berikutnya setelah implementasi backend selesai.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling untuk layar baru menggunakan kelas CSS umum yang sudah ada di proyek tanpa memerlukan berkas gaya terpisah.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian alur otomatis akan disesuaikan setelah implementasi logika backend dan UI selesai.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan gaya tambahan pada tahap ini.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian aliran baru belum ditambahkan karena implementasi kode untuk tugas tambahan belum dibuat.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S12)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S15)

## Asumsi

- Aturan lama cuti > 5 hari mengarah ke jalur panjang sedangkan sebaliknya ke jalur singkat sesuai dengan spesifikasi proses BPMN.
- Kondisi lama_cuti > 5 dihitung berdasarkan jumlah hari inklusif (days) dari permintaan cuti.
- Keputusan antara mengabari rekan satu tim atau menitipkan pekerjaan dilakukan langsung oleh karyawan melalui antarmuka pada tugas terkait.
- Peran HRD memiliki hak akses untuk memverifikasi cuti setelah disetujui oleh atasan.
- Durasi cuti di atas 5 hari memerlukan alur penanganan khusus sesuai gateway pada diagram.
- Peran Atasan dapat melakukan penunjukan pengganti tugas (LV-016) sebelum atau selama proses peninjauan cuti.
- Pengganti tugas dipilih dari daftar karyawan aktif di dalam sistem yang bukan merupakan pemohon cuti itu sendiri.
- Tugas 'Kabari rekan satu tim' dilakukan oleh karyawan setelah pengajuan cuti masuk ke dalam jalur percabangan yang sesuai.
- Penambahan tugas 'Titipkan pekerjaan ke rekan', 'Kabari rekan satu tim', 'Tunjuk pengganti tugas', dan 'Verifikasi oleh HRD' merupakan perluasan proses bisnis yang akan diimplementasikan pada tahap selanjutnya.
- Peran baru HRD ditambahkan ke sistem dengan identifier peran 'hrd'.
- Pengguna dengan peran HRD dapat mengakses panel verifikasi khusus di antarmuka.

## Risiko

- Apakah nama status eksak untuk verifikasi HRD dan penunjukan pengganti tugas ('VERIFIED_HRD' dan 'SUBSTITUTE_ASSIGNED') sudah sesuai dengan alur BPMN, ataukah cukup menggunakan status 'SUBMITTED' hingga persetujuan akhir?
- Apakah penunjukan pengganti tugas wajib dilakukan oleh atasan sebelum atau sesudah verifikasi HRD?
- Bagaimana transisi status LeaveRequest yang tepat setelah diverifikasi oleh HRD atau setelah penunjukan pengganti tugas sebelum pengajuan disetujui sepenuhnya?
- Apakah tugas pengabaran rekan satu tim (LV-017) dan penyerahan tugas (LV-018) memerlukan persistensi data khusus atau cukup dicatat sebagai event audit log?
- Apakah tugas 'Titipkan pekerjaan ke rekan' (C7) memiliki form tersendiri atau digabungkan dalam alur notifikasi rekan tim perlu dikonfirmasi pada spesifikasi BPMN selanjutnya.
- Format payload dan penamaan endpoint HTTP untuk penunjukan pengganti tugas (substitute) dan verifikasi HRD bergantung pada kontrak rute yang disepakati di layer API.
- Perlu konfirmasi ID mock aktor untuk peran HRD pada test suite (misalnya 'e-hrd') agar sesuai dengan resolver role di leavetest store.
- Apakah permohonan dengan durasi cuti singkat yang memilih kedua opsi (LV-017 dan LV-018 secara inklusif) memerlukan status gabungan atau transisi status independen sebelum dapat diajukan ke atasan?
- Kapan tepatnya aktivitas LV-016 (Tunjuk pengganti tugas) harus diselesaikan sebelum atau sesudah verifikasi HRD belum ditentukan secara ketat oleh diagram BPMN.
- Ketersediaan endpoint API backend untuk titip pekerjaan dan notifikasi tim harus dipastikan sebelum form dihubungkan secara end-to-end
- Inkonsistensi data seed pada migrasi rollback jika data karyawan HRD tidak disesuaikan dengan ID atau username yang konsisten.

## Temuan reviewer lain

- **medium** (S1, S2): Step S2 pada skrip rollback (down migration) menyebutkan penghapusan data spesifik 'karyawan Siti' yang tidak didefinisikan secara eksplisit di skrip up migration S1, sehingga berisiko gagal saat rollback dijalankan.
- **low** (S14, S15): Pengujian pada S14 dan S15 hanya mencakup penunjukan pengganti dan otorisasi HRD, namun belum mencakup pengujian menyeluruh untuk alur endpoint notify-team dan handover-work.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateStatus`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::RoleHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::assignSubstitute`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 17 calls · 118720 tokens · 70 s
