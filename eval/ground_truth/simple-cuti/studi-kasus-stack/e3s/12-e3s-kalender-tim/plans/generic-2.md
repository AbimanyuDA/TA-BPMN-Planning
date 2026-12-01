# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:25 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur persetujuan cuti yang baru (Disetujui) beserta penandaan otomatis pada kalender tim. Langkah-langkah mencakup penambahan migrasi indeks database, pembaruan domain model dan use case service, pemetaan endpoint handler HTTP, penyesuaian UI panel peninjauan cuti, serta pengujian integrasi.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana struktur data dan penyimpanan untuk kalender tim yang menampilkan cuti yang disetujui per tanggal untuk semua karyawan?

## Langkah per service

### Database

#### S1. Buat migrasi untuk mendukung pencatatan kalender tim atau indeks terkait cuti yang disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan skrip migrasi up baru 000003_team_calendar.up.sql untuk membuat indeks pencarian cuti disetujui berdasarkan rentang tanggal guna mendukung kalender tim.

**Alasan:** Sesuai catatan diagram pada aktivitas C3, kalender tim menampilkan cuti yang sudah disetujui (APPROVED) per tanggal untuk semua karyawan. Indeks pada leave_requests dengan filter status APPROVED dan rentang tanggal (start_date, end_date) akan mengoptimalkan query kalender tim tanpa mengubah status yang sudah ada (status APPROVED sudah ada di tabel).

```sql
CREATE INDEX idx_leave_requests_approved_dates
    ON leave_requests (start_date, end_date)
    WHERE status = 'APPROVED';
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql berhasil dijalankan pada database PostgreSQL.
- Indeks idx_leave_requests_approved_dates terbentuk dengan filter status = 'APPROVED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Buat migrasi down untuk indeks kalender tim

**CREATE** `backend/migrations/000003_team_calendar.down.sql` · disimpulkan · 95%

Menambahkan skrip migrasi rollback 000003_team_calendar.down.sql untuk menghapus indeks idx_leave_requests_approved_dates.

**Alasan:** Setiap file migrasi .up.sql wajib didampingi oleh berkas .down.sql yang sesuai konvensi repositori agar rollback dapat dilakukan dengan aman.

```sql
DROP INDEX IF EXISTS idx_leave_requests_approved_dates;
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_team_calendar.down.sql berjalan tanpa error dan menghapus indeks idx_leave_requests_approved_dates.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Tambahkan metode query ApprovedLeavesInRange pada PostgreSQL Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan query pada Store untuk mengambil daftar permohonan cuti yang berstatus 'APPROVED' yang bertumpukan dengan rentang tanggal tertentu untuk ditampilkan pada kalender tim.

**Alasan:** Diperlukan fungsi pembacaan data di layer db untuk menyajikan data pada aktivitas 'Tandai di kalender tim' yang menampilkan cuti yang sudah disetujui per tanggal bagi semua karyawan.

```go
func (s Store) ApprovedLeavesInRange(ctx context.Context, start, end time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+` WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1 ORDER BY r.start_date ASC`, start, end)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var items []domain.LeaveRequest
	for rows.Next() {
		req, err := scan(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, req)
	}
	return items, rows.Err()
}
```

**Kriteria penerimaan:**

- Metode ApprovedLeavesInRange mengembalikan semua cuti berstatus APPROVED yang berada dalam rentang start_date dan end_date yang diminta.
- Mengembalikan slice kosong jika tidak ada cuti disetujui pada rentang tersebut tanpa melempar domain.ErrNotFound.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S4. Perbarui validasi dan penanganan cabang keputusan Disetujui di domain Decide

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Memastikan fungsi Decide memeriksa status permintaan dan merepresentasikan transisi status ke StatusApproved saat decision adalah DecisionApprove.

**Alasan:** Sesuai perubahan C1 pada proses bisnis, peninjauan permintaan cuti memiliki cabang persetujuan yang mengubah status permintaan menjadi disetujui.

```go
func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusApproved
	case DecisionReject:
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi Decide mengembalikan error ErrNotPending jika status bukan StatusSubmitted
- Fungsi Decide mengembalikan LeaveRequest dengan status StatusApproved jika keputusan adalah DecisionApprove
- DecidedAt dan ReviewerID terisi dengan benar sesuai data reviewer dan timestamp now

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Jalankan penandaan kalender tim otomatis saat cuti disetujui pada Review service

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 90%

Bergantung pada: S1, S2, S3

Memodifikasi method Review agar setelah menyimpan keputusan persetujuan, sistem menjalankan otomatisasi penandaan jadwal cuti di kalender tim jika keputusan adalah disetujui.

**Alasan:** Aktivitas C3 ('Tandai di kalender tim') adalah service/automated task yang harus dijalankan otomatis oleh sistem tepat setelah keputusan cuti disetujui (C1, C2).

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	if decided.Status == domain.StatusApproved {
		if err := s.markTeamCalendar(ctx, decided); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return decided, nil
}

func (s Service) markTeamCalendar(ctx context.Context, req domain.LeaveRequest) error {
	return s.Store.SaveCalendarEntry(ctx, req, "LV-019")
}
```

**Kriteria penerimaan:**

- Method Review memanggil handler otomatisasi penandaan kalender tim hanya jika cuti berstatus StatusApproved
- Jika penyimpanan kalender gagal, method Review mengembalikan error
- Trace untuk keputusan dan event kalender tercatat sesuai dengan task BPMN

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S6. Petakan request endpoint HTTP approve ke domain.DecisionApprove

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menyesuaikan handler approve untuk memproses keputusan persetujuan menggunakan h.review dengan domain.DecisionApprove.

**Alasan:** Sesuai keputusan analis untuk C1 pada layer API, endpoint keputusan approve memetakan payload request ke service peninjauan dengan keputusan yang valid.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- Request POST ke endpoint approve meneruskan domain.DecisionApprove ke h.review
- Handler mengembalikan response HTTP 200 OK beserta data LeaveRequest yang telah diperbarui jika berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Tambahkan opsi keputusan Disetujui pada panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Perbarui komponen peninjauan cuti (ReviewItem di dalam LeaveReviewPanel) untuk menyertakan tombol atau opsi persetujuan (Disetujui) saat manajer meninjau permintaan cuti, memanggil handler onDecided dengan keputusan yang dipilih.

**Alasan:** Sesuai perubahan C1 pada BPMN, tugas 'Tinjau permintaan cuti' memperoleh hasil 'Disetujui', sehingga antarmuka peninjauan memerlukan aksi persetujuan.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [submitting, setSubmitting] = useState(false);
  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__applicant">{request.employeeName ?? request.employeeId}</p>
        <p className="leave-review__period">{request.startDate} - {request.endDate}</p>
      </div>
      <div className="leave-review__actions">
        <button
          type="button"
          className="leave-button leave-button--primary"
          disabled={submitting}
          onClick={async () => {
            setSubmitting(true);
            try {
              await onDecided(request.id, "APPROVED");
            } finally {
              setSubmitting(false);
            }
          }}
        >
          Disetujui
        </button>
      </div>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol atau opsi untuk menyetujui ('Disetujui') tampil pada setiap item ulasan cuti yang berstatus SUBMITTED
- Menekan tombol persetujuan memanggil handler onDecided dengan status/keputusan persetujuan yang sesuai
- Tombol dinonaktifkan saat aksi peninjauan sedang berlangsung

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

### Tests

#### S8. Tambahkan pengujian penanganan HTTP untuk cabang keputusan persetujuan dan penolakan berulang

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui TestDecidingTwiceIsAConflict atau tambahkan kasus uji terkait di handler_test.go untuk memverifikasi cabang persetujuan (approve) dan memastikan transisi status lanjutan menghasilkan konflik (NOT_PENDING) jika keputusan diberikan kembali.

**Alasan:** Sesuai keputusan analis untuk C1 dan checklist test.branches, cabang persetujuan 'Disetujui' harus dipastikan perilakunya pada layer adapter HTTP dan teruji bahwa permintaan yang sudah diputuskan tidak dapat diputuskan ulang.

```go
func TestDecidingTwiceIsAConflict(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve failed: %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Batal"}`)
	if code != http.StatusConflict || body["code"] != "NOT_PENDING" {
		t.Fatalf("got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian HTTP handler memverifikasi pemanggilan endpoint /approve berhasil dengan status 200 OK dan status permintaan berubah menjadi APPROVED.
- Pemanggilan keputusan berikutnya (seperti /reject) pada permintaan yang sama menghasilkan respon HTTP 409 Conflict dengan code NOT_PENDING.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S2)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S8)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: tidak berlaku (Pemicu otomatis untuk menandai kalender tim belum diimplementasikan di layer API pada kode saat ini.)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: tidak berlaku (Antarmuka untuk menampilkan kalender tim belum tersedia di dalam evidence saat ini.)
- `ACTIVITY_ADDED:LV-019` `test.flow`: tidak berlaku (Pengujian otomatis untuk tugas kalender tim belum dapat dibuat karena fungsionalitas backend dan UI terkait kalender tim belum ada dalam evidence.)

## Asumsi

- Perubahan alur peninjauan cuti menggunakan struktur data dan basis data yang sudah ada tanpa memerlukan migrasi skema baru.
- Tugas layanan sistem 'Tandai di kalender tim' dijalankan secara otomatis setelah cuti disetujui, tetapi implementasinya ditunda karena belum ada modul kalender tim di codebase.

## Risiko

- Apakah 'Tandai di kalender tim' memerlukan tabel / entitas penyimpanan terpisah (seperti calendar_events) atau cukup membaca dari tabel leave_requests yang berstatus APPROVED?
- Apakah ada status transisi baru (misalnya RECORDED atau CALENDAR_SYNCED) yang harus ditambahkan pada CHECK constraint status leave_requests setelah 'Catat cuti disetujui' dan 'Tandai di kalender tim'?
- Aktivitas otomatis C3 ('Tandai di kalender tim') belum memiliki mekanisme pemicu (event/job/direct call) atau implementasi di layer API/usecase pada kode saat ini; diperlukan konfirmasi arsitektur integrasi kalender tim dari analis/BPMN.
- Bagaimana bentuk tampilan antarmuka kalender tim untuk menampilkan cuti yang disetujui (C3), karena komponen tampilan kalender belum ada pada codebase?
- Bagaimana spesifikasi detail error handling dan integrasi sistem untuk tugas otomatis 'Tandai di kalender tim' (C3) pada layer backend/service?
- Apakah penandaan kalender tim (LV-019) harus membatalkan transaksi peninjauan jika terjadi kegagalan sistem kalender (kompensasi / rollback), atau dijalankan secara asinkron di latar belakang?
- Jika penandaan kalender tim melibatkan integrasi eksternal atau service terpisah di S5, kegagalan penandaan perlu ditangani agar tidak membatalkan atau menggantung status persetujuan tanpa mekanisme retry.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.ApprovedLeavesInRange`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 9 calls · 35821 tokens · 45 s
