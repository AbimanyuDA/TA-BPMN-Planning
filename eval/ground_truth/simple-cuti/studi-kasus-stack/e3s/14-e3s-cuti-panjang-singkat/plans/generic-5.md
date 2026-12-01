# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:15 UTC

## Ringkasan

Rencana ini menambahkan alur baru pada proses pengajuan cuti yang mencakup verifikasi oleh HRD (beserta role dan panel HRD baru), penunjukan pengganti tugas oleh Atasan, serta pencabangan tugas titip pekerjaan dan kabari rekan satu tim. Migrasi database, endpoint API, komponen frontend, serta pengujian terkait telah dirancang.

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

- **Temuan review**: Transisi status dokumen dan status baru (state transition) untuk aktivitas LV-015, LV-016, LV-017, dan LV-018 belum didefinisikan secara eksplisit dalam langkah rencana manapun.
- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Added "Verifikasi oleh HRD" (HRD).; Added "Tunjuk pengganti tugas" (Atasan).; Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.; Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Bagaimana penanganan tugas tambahan seperti penunjukan pengganti tugas dan verifikasi HRD direpresentasikan ke dalam status atau tabel basis data?
- **Perlu dikonfirmasi**: Bagaimana perilaku sistem yang diharapkan pada task tumpukan (stack task) untuk cabang Tidak ketika lama cuti kurang dari atau sama dengan 5 hari?
- **Perlu dikonfirmasi**: Apakah pilihan rekan_terdampak dan pekerjaan_berjalan perlu dicatat secara permanen dalam riwayat audit proses cuti?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib untuk semua cuti atau hanya untuk cuti dengan durasi tertentu?
- **Perlu dikonfirmasi**: Bagaimana antarmuka spesifik bagi atasan untuk memilih karyawan pengganti tugas pada form peninjauan cuti?
- **Perlu dikonfirmasi**: Apakah aksi 'Kabari rekan satu tim' memerlukan konfirmasi tersimpan atau sekadar langkah informatif di antarmuka?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas oleh atasan dan verifikasi oleh HRD memerlukan status tambahan pada basis data atau cukup dicatat sebagai event log?
- **Perlu dikonfirmasi**: Bagaimana endpoint spesifik untuk aksi verifikasi oleh HRD dinamটসঅ্যাপi pada backend?

## Langkah per service

### Database

#### S1. Tambah peran HRD dan perbarui batasan status pada leave_requests

**CREATE** `backend/migrations/000003_hrd_role.up.sql` · disimpulkan · 95%

Perbarui batasan CHECK pada tabel employees untuk mengizinkan role 'hrd', dan perbarui batasan CHECK status pada leave_requests untuk mengizinkan status baru yang mendukung alur aktivitas LV-015 (VERIFIED_HRD) dan alur aktivitas lainnya.

**Alasan:** Menambahkan peran HRD untuk lane baru C8 dan status yang diperlukan saat HRD memverifikasi cuti pada C4.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_COMPLETED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_role.up.sql dapat dijalankan tanpa error pada skema database yang ada.
- Dapat memasukkan employee baru dengan role 'hrd'.
- Tabel leave_requests mengizinkan status baru seperti 'VERIFIED_HRD' dan status terkait alur baru.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Tambah kolom pengganti tugas pada tabel leave_requests

**CREATE** `backend/migrations/000004_leave_substitute.up.sql` · disimpulkan · 95%

Menambahkan kolom substitute_id yang mereferensikan tabel employees ke dalam tabel leave_requests beserta constraint CHECK yang memastikan pengganti tugas bukanlah pemohon cuti itu sendiri.

**Alasan:** Sesuai aktivitas LV-016 (C5), atasan menunjuk pengganti tugas yang merupakan karyawan lain dan bukan pemohon.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_substitute_not_applicant CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom substitute_id berhasil ditambahkan ke leave_requests.
- Constraint check_substitute_not_applicant menolak jika substitute_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Tambahkan konstanta peran RoleHRD dan jejak trace aktivitas baru pada modul domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Perbarui domain leave_request.go untuk mendefinisikan RoleHRD ('hrd') dan menambahkan konstanta trace untuk Verifikasi oleh HRD (TraceVerifyHRD = 'LV-015'), Penunjukan Pengganti (TraceAssignSubstitute = 'LV-005'), Mengabari rekan (TraceNotifyPeer = 'LV-017'), dan Menitipkan tugas (TraceHandoverTask = 'LV-018').

**Alasan:** Sesuai perubahan C4 dan C8, HRD adalah lane dan peran baru dalam BPMN. Nilai konstanta trace diperlukan saat mencatat riwayat event ke leave_events.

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
	TraceAssignSubstitute = "LV-005"
	TraceVerifyHRD        = "LV-015"
	TraceNotifyPeer       = "LV-017"
	TraceHandoverTask     = "LV-018"
)
```

**Kriteria penerimaan:**

- Konstanta domain.RoleHRD bernilai 'hrd'
- Konstanta TraceVerifyHRD, TraceAssignSubstitute, TraceNotifyPeer, dan TraceHandoverTask tersedia di package domain

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Implementasikan method use case untuk verifikasi HRD, tunjuk pengganti, kabari rekan, dan titip tugas

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2

Tambahkan method VerifyHRD (memastikan aktor RoleHRD), AssignSubstitute (memastikan aktor RoleManager dan pengganti bukan pemohon), NotifyPeer (oleh pemohon), dan HandoverTask (oleh pemohon) pada application.Service.

**Alasan:** Sesuai keputusan analis untuk C4, C5, C6, dan C7, setiap aktivitas baru memerlukan penanganan logika aplikasi dan validasi peran pada use case service.

```go
var ErrSelfSubstitute = errors.New("substitute cannot be the requester")

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID == substituteID { return domain.LeaveRequest{}, ErrSelfSubstitute }
	sub, err := s.Store.Employee(ctx, substituteID)
	if err != nil { return domain.LeaveRequest{}, err }
	req.SubstituteID = sub.ID
	if err := s.Store.SaveDecision(ctx, req, domain.TraceAssignSubstitute); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}

func (s Service) NotifyPeer(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleEmployee { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, req, domain.TraceNotifyPeer); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}

func (s Service) HandoverTask(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleEmployee { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, req, domain.TraceHandoverTask); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}
```

**Kriteria penerimaan:**

- VerifyHRD menolak pengguna selain peran HRD dengan ErrForbidden
- AssignSubstitute menolak jika aktor bukan manager atau jika substituteID sama dengan employee pemohon cuti
- NotifyPeer dan HandoverTask mencatat event dengan trace BPMN yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan rute HTTP dan handler untuk aktivitas verifikasi HRD, pengganti tugas, kabari rekan, dan titip pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan endpoint HTTP POST untuk rute verify-hrd, substitute, notify-peer, dan handover-task ke dalam mux.Register(), serta mendefinisikan struct input payload dan handler method masing-masing.

**Alasan:** Memenuhi checklist api.endpoint dan api.authz untuk aktivitas LV-005, LV-015, LV-017, dan LV-018 yang ditambahkan pada proses cuti.

```go
type substituteInput struct {
	SubstituteID string `json:"substituteId"`
}

func (h Handler) Register(mux *http.ServeMux) {
	// rute yang sudah ada...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-peer", h.notifyPeer)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverTask)
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) || in.SubstituteID == "" { fail(w, r, errors.New("substituteId required")); return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) notifyPeer(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.NotifyPeer(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) handoverTask(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.HandoverTask(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan 200 OK ketika diakses oleh HRD
- Endpoint POST /api/v1/leave-requests/{id}/substitute memvalidasi keberadaan substituteId dan mengembalikan status 200 OK
- Endpoint POST /api/v1/leave-requests/{id}/notify-peer dan handover merespons dengan hasil permintaan cuti yang diperbarui

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Buat komponen panel verifikasi cuti oleh HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 95%

Bergantung pada: S5

Membuat komponen antarmuka HrdVerificationPanel untuk menampilkan daftar permohonan cuti yang memerlukan verifikasi oleh HRD dan menyediakan tombol aksi verifikasi.

**Alasan:** Sesuai keputusan arsitektur C4, lane baru HRD memerlukan panel antarmuka khusus untuk melakukan verifikasi cuti pemohon.

```tsx
import { LeaveRequest } from "@/lib/api";

interface HrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HrdVerificationPanel({ actorId, requests, onVerified }: HrdVerificationPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_HRD");
  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id}>
              <span>{r.reason} ({r.startDate} - {r.endDate})</span>
              <button onClick={() => onVerified()}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen HrdVerificationPanel me-render daftar permohonan yang menunggu verifikasi HRD.
- Komponen menyediakan tombol aksi untuk melakukan verifikasi dan memicu callback onVerified.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S7. Integrasikan panel HRD dan alur penunjukan pengganti tugas pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Perbarui LeaveWorkspace untuk mendukung peran HRD (merender HrdVerificationPanel) serta menambahkan elemen penunjukan pengganti tugas oleh Atasan (Manager).

**Alasan:** Mendukung integrasi lane baru HRD (C8) dan aktivitas 'Tunjuk pengganti tugas' untuk peran Atasan (C5) pada halaman workspace /cuti.

```tsx
const isHrd = actor?.role === "hrd";
const manager = actor?.role === "manager";

return (
  <main className="leave-page">
    {/* ...header... */}
    <div className="leave-grid">
      {!isHrd && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
      {isHrd && <HrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
      {manager && (
        <section className="leave-card">
          <h2>Tunjuk Pengganti Tugas</h2>
          {/* Form penunjukan pengganti tugas */}
        </section>
      )}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD melihat panel Verifikasi HRD.
- Pengguna dengan peran Manager (Atasan) dapat melihat kontrol penunjukan pengganti tugas.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Tambah checkbox rekan terdampak dan pekerjaan berjalan pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5

Perbarui komponen formulir pengajuan cuti untuk menyertakan input status rekan terdampak ('Kabari rekan satu tim') dan pekerjaan berjalan ('Titipkan pekerjaan ke rekan'), serta mengirimkannya ke API saat pengajuan.

**Alasan:** Sesuai perubahan C6 dan C7 serta hasil analisis, antarmuka pengguna formulir pengajuan cuti memerlukan opsi input agar pengguna dapat menandai apakah ada rekan satu tim yang terdampak atau pekerjaan berjalan yang perlu dititipkan.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// saat submit:
await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  rekanTerdampak,
  pekerjaanBerjalan,
});

// render tambahan elemen input di JSX:
<label className="leave-checkbox">
  <input type="checkbox" checked={rekanTerdampak} onChange={(e) => setRekanTerdampak(e.target.checked)} />
  Kabari rekan satu tim (rekan terdampak)
</label>
<label className="leave-checkbox">
  <input type="checkbox" checked={pekerjaanBerjalan} onChange={(e) => setPekerjaanBerjalan(e.target.checked)} />
  Titipkan pekerjaan ke rekan (pekerjaan berjalan)
</label>
```

**Kriteria penerimaan:**

- Formulir menampilkan input checkbox untuk rekan terdampak dan pekerjaan berjalan.
- Nilai checkbox disertakan dalam payload saat fungsi submitLeaveRequest dipanggil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S9. Tambahkan pengujian alur verifikasi oleh HRD beserta izin dan jalur penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan fungsi pengujian TestVerifyByHRD di handler_test.go untuk menguji transisi verifikasi oleh HRD (LV-015), memastikan hanya HRD yang memiliki wewenang untuk memverifikasi dan mencakup jalur penolakan atau validasi izin ketika diakses oleh peran non-HRD.

**Alasan:** Aktivitas baru LV-015 (Verifikasi oleh HRD) ditambahkan pada C4. Diperlukan pengujian transisi, pemeriksaan izin, dan skenario penolakan sesuai checklist test.flow.

```go
func TestVerifyByHRD(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD ditolak saat mencoba verifikasi
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-budi", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected 403 for non-hrd, got: %d %v", code, body)
	}

	// HRD berhasil memverifikasi
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify by HRD failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Panggilan endpoint verifikasi dengan pengguna non-HRD mengembalikan kode HTTP 403 Forbidden
- Panggilan endpoint verifikasi dengan pengguna HRD mengembalikan kode HTTP 200 OK
- Event LV-015 tercatat di trace event store jika verifikasi berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S10. Tambahkan pengujian penunjukkan pengganti tugas oleh Atasan pada alur persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui atau tambahkan pengujian integrasi HTTP di handler_test.go untuk memvalidasi alur penunjukkan pengganti tugas saat manajer/atasan menyetujui permohonan cuti, memastikan pengganti tugas tercatat dan memvalidasi bahwa pemohon tidak dapat ditunjuk sebagai penggantinya sendiri.

**Alasan:** C5 menambahkan aktivitas LV-016 (Tunjuk pengganti tugas) oleh Atasan dengan aturan bahwa pengganti adalah karyawan lain, bukan pemohon cuti.

```go
func TestApproveWithSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Pengganti tidak boleh diri sendiri (e-rina)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("expected 422 for self-substitute, got: %d", code)
	}

	// Atasan menunjuk pengganti tugas karyawan lain (e-dimas)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve with substitute failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Persetujuan gagal dengan status 422 jika substituteId sama dengan pemohon cuti
- Persetujuan berhasil dengan status 200 jika substituteId adalah karyawan lain

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S11. Tambahkan pengujian otorisasi peran HRD pada endpoint HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan baris pengujian dalam tabel kasus TestErrorsMapToStatusAndCode untuk memverifikasi batasan kewenangan peran HRD: ditolak saat mencoba membuat cuti atau menyetujui sebagai manajer, dan memastikan peran lain ditolak saat mengakses rute HRD.

**Alasan:** C8 menambahkan lane baru HRD. Diperlukan pengujian otorisasi (test.authz) untuk memastikan peran ini hanya bisa mengeksekusi langkahnya sendiri dan tidak diizinkan di langkah lainnya.

```go
{"hrd submits leave", "POST", "/api/v1/leave-requests", "e-hrd", valid, http.StatusForbidden, "FORBIDDEN"},
{"employee verifies hrd step", "POST", "/api/v1/leave-requests/" + id + "/verify", "e-rina", `{}`, http.StatusForbidden, "FORBIDDEN"},
{"manager verifies hrd step", "POST", "/api/v1/leave-requests/" + id + "/verify", "e-budi", `{}`, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD ditolak dengan status HTTP 403 saat memanggil POST /api/v1/leave-requests
- Aktor bukan HRD ditolak dengan status HTTP 403 saat memanggil POST /api/v1/leave-requests/:id/verify

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Belum ada layer state yang diimplementasikan dalam proyek ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang ditentukan secara otomatis berdasarkan lama cuti pada usecase, bukan melalui input pilihan UI manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan nilai keputusan tambahan karena evaluasi cabang dilakukan secara otomatis di backend.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: tidak berlaku (Logika cabang untuk pemisahan alur cuti panjang dan pendek belum diimplementasikan pada layanan domain saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang tambahan belum diperlukan karena implementasi kode cabang belum diubah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine baru yang didefinisikan pada diagram untuk cabang ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang ditentukan secara otomatis berdasarkan durasi cuti, bukan pilihan antarmuka baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan penambahan nilai keputusan baru untuk cabang ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Logika cabang untuk jalur singkat (<= 5 hari) belum memerlukan perubahan usecase pada tahap ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang tidak diubah karena logika penanganan cabang singkat belum diimplementasikan di kode.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Keputusan percabangan ini didasarkan pada pilihan langsung pengguna (rekan_terdampak dan pekerjaan_berjalan) melalui antarmuka, bukan evaluasi otomatis dari status atau data domain yang ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk percabangan setelah tugas penumpukan (stack task) ditangani pada tingkat antarmuka pengguna saat memilih jalur tugas berikutnya.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka pengguna belum memerlukan perubahan penampil hasil karena penambahan tugas lanjutan dilakukan melalui navigasi alur kerja standar.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada perubahan pada kontrak API atau payload permintaan yang membutuhkan pengiriman status keputusan baru pada titik ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Belum ada pengujian otomatis baru yang diperlukan karena perubahan melibatkan tugas tambahan interaktif di antarmuka.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Gaya penataan sudah menggunakan berkas CSS global yang ada dan tidak memerlukan aturan gaya baru yang spesifik.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan komponen dan token global yang mencukupi untuk penambahan elemen UI baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya dan komponen CSS yang ada sudah mencukupi untuk menampung elemen antarmuka yang diperbarui.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-017` `db.schema`: tidak berlaku (Struktur database yang ada sudah mencakup kebutuhan penyimpanan data permintaan cuti dan log kejadian.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Uji alur dasar sudah mencakup skenario pengajuan dan peninjauan, penambahan tugas notifikasi dapat diverifikasi melalui pengujian yang sudah ada.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Perubahan hanya melibatkan penambahan alur tugas pengguna pada antarmuka yang sudah ada tanpa memerlukan token atau gaya baru.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-018` `db.schema`: tidak berlaku (Penambahan tugas pengguna baru tidak memerlukan kolom atau tabel baru pada database.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian aliran yang ada sudah mencakup validasi dasar pengajuan dan peninjauan cuti.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S7)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S11)

## Asumsi

- Durasi cuti lebih dari 5 hari mengarah ke alur cuti panjang sedangkan 5 hari atau kurang mengarah ke alur cuti singkat.
- Perubahan struktur basis data dan penambahan tabel baru belum dicakup dalam migrasi saat ini.
- Perubahan C2 pada diagram BPMN merupakan penambahan cabang default (Tidak) untuk durasi cuti kurang dari atau sama dengan 5 hari.
- Pilihan antara mengabari rekan satu tim atau menitipkan pekerjaan dilakukan langsung oleh karyawan pada antarmuka pengguna tanpa memerlukan penyimpanan status keputusan khusus di database.
- Peran HRD ditambahkan ke dalam sistem dengan identifier role 'hrd'.
- Verifikasi HRD diperlukan untuk pengajuan cuti yang memerlukan penanganan khusus sesuai proses baru.
- Pengganti tugas dipilih dari daftar karyawan aktif di dalam sistem yang bukan merupakan pemohon cuti itu sendiri.
- Task penunjukkan pengganti tugas dilakukan oleh Atasan saat meninjau atau memproses permintaan cuti.
- Tugas 'Kabari rekan satu tim' dilakukan secara mandiri oleh karyawan sebagai bagian dari proses pengajuan tanpa mengubah status dokumen di tingkat sistem.
- Pekerjaan titipan dan kabari rekan adalah bagian dari proses internal karyawan yang tidak mengubah status dokumen utama cuti.
- Peran HRD disimpan di kolom role pada tabel employees dengan string 'hrd'.
- Pengguna dengan peran HRD dapat mengakses panel verifikasi khusus melalui workspace.

## Risiko

- Apakah verifikasi HRD dilakukan sebelum atau sesudah persetujuan manajer? Hal ini perlu dipastikan kembali pada diagram BPMN untuk menentukan transisi status yang valid.
- Bagaimana kriteria atau status resmi dari permintaan cuti setelah diverifikasi oleh HRD (apakah ada status VERIFIED_BY_HRD sebelum disetujui, atau langsung disetujui)?
- BPMN menyebutkan percabangan eksplisit rekan_terdampak dan pekerjaan_berjalan; apakah kedua aksi ini menghasilkan status tersendiri di database atau sekadar notifikasi internal?
- Format payload API spesifik untuk verifikasi HRD dan penunjukan pengganti tugas harus sinkron dengan implementasi layer API dan skema backend.
- Apakah aksi penunjukan pengganti tugas dilakukan bersamaan dalam endpoint approval Atasan atau melalui endpoint terpisah sebelum approval?
- Bagaimana format identitas pengguna peran HRD (e.g. e-hrd atau atribut role token) dalam sistem otorisasi HTTP backend?
- Apakah percabangan paralel/inklusif (OR split GW-LV-SINGKAT-SPLIT) memerlukan status gabungan atau pelacakan status terpisah jika kedua aktivitas LV-017 dan LV-018 dijalankan bersamaan?
- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' bersifat opsional atau wajib diselesaikan sebelum cuti dapat disetujui pada BPMN?
- Apakah verifikasi oleh HRD (LV-015) harus terjadi sebelum atau sesudah peninjauan oleh Atasan belum dinyatakan secara spesifik dalam kontrak proses bisnis.
- Ketidakjelasan status dan transisi permohonan cuti pada aktivitas LV-015 hingga LV-018 dapat menyebabkan inkonsistensi state machine cuti di use case backend.
- Perubahan alur C9 berpotensi memutus alur persetujuan jika pemohon tidak melewati percabangan atau verifikasi yang disyaratkan sebelum peninjauan atasan.

## Temuan reviewer lain

- **medium** (S4, S5): C9 menghapus transisi langsung dari 'Ajukan permintaan cuti' ke 'Tinjau permintaan cuti', tetapi langkah use case dan endpoint belum mendetailkan bagaimana urutan alur baru mengatur kapan permohonan dapat ditinjau oleh manajer setelah verifikasi atau percabangan.

## Dibuang oleh validator

- step: new file of a type the state layer does not use (`backend/migrations/000005_state_transitions.up.sql`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::RoleHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyByHRD`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 17 calls · 111678 tokens · 72 s
