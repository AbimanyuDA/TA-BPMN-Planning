# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:02 UTC

## Ringkasan

Rencana ini memperbarui alur proses persetujuan cuti dengan menambahkan cabang persetujuan, penyesuaian posisi pencatatan cuti disetujui, dan penambahan otomasi sistem untuk menandai cuti di kalender tim. Perubahan mencakup pembuatan indeks basis data baru, pembaruan domain dan service logic, penyesuaian endpoint HTTP serta antarmuka UI workspace dan pengujian.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-019`: Added "Tandai di kalender tim" (Sistem).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah kalender tim memerlukan endpoint API khusus untuk mengambil daftar cuti per tanggal atau cukup menggunakan endpoint list yang sudah ada?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S8 | S10 |
| Catat cuti disetujui · `MOVE_TASK` | S1 | S2 | - | - |
| Tandai di kalender tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5, S6 | S7, S9 | S10, S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk mendukung pencatatan kalender dan indeks cuti yang disetujui

**CREATE** `backend/migrations/000003_team_calendar.up.sql` · disimpulkan · 95%

Menambahkan indeks pada tabel leave_requests untuk memfasilitasi kueri kalender tim berdasarkan rentang tanggal dan status 'APPROVED', serta memastikan performa filter per tanggal untuk semua karyawan.

**Alasan:** Perubahan C3 menambahkan aktivitas 'Tandai di kalender tim' yang menampilkan cuti yang sudah disetujui per tanggal untuk semua karyawan. Status 'APPROVED' sudah ada dalam CHECK constraint di 000001_leave_requests.up.sql, sehingga yang dibutuhkan pada layer database adalah pengindeksan performa untuk kueri kalender.

```sql
CREATE INDEX idx_leave_requests_approved_calendar ON leave_requests (start_date, end_date) WHERE status = 'APPROVED';
```

**Kriteria penerimaan:**

- Migrasi 000003_team_calendar.up.sql berhasil dijalankan pada database.
- Indeks idx_leave_requests_approved_calendar terbuat pada tabel leave_requests untuk baris berstatus APPROVED.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Tambahkan metode query kalender tim untuk cuti disetujui

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan fungsi ApprovedInDateRange pada Store untuk mengambil semua data cuti yang disetujui pada rentang tanggal tertentu guna mendukung tampilan kalender tim.

**Alasan:** Aktivitas baru C3 memerlukan pengambilan data cuti yang disetujui per tanggal untuk seluruh karyawan dari database postgres.

```go
func (s Store) ApprovedInDateRange(ctx context.Context, from, to time.Time) ([]domain.LeaveRequest, error) {
	rows, err := s.Pool.Query(ctx, selectRequest+`
		WHERE r.status = 'APPROVED' AND r.start_date <= $2 AND r.end_date >= $1
		ORDER BY r.start_date ASC`, from, to)
	if err != nil {
		return nil, fmt.Errorf("query approved leaves: %w", err)
	}
	defer rows.Close()
	var res []domain.LeaveRequest
	for rows.Next() {
		req, err := scan(rows)
		if err != nil {
			return nil, err
		}
		res = append(res, req)
	}
	return res, rows.Err()
}
```

**Kriteria penerimaan:**

- Store memiliki method ApprovedInDateRange yang mengembalikan cuti berstatus APPROVED dalam rentang tanggal yang diminta.
- Query mengembalikan error bila koneksi database bermasalah.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S3. Perbarui konstanta trace dan logika domain Decide

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Tambahkan konstanta TraceCalendar = "LV-019" untuk penandaan kalender tim, dan pastikan guard persetujuan pada fungsi Decide tetap konsisten dengan status dan aturan domain.

**Alasan:** Sesuai keputusan analis untuk state.guard dan state.transition, task LV-019 'Tandai di kalender tim' membutuhkan trace id di domain agar event alur persetujuan tercatat dengan benar.

```go
const (
	TraceSubmit   = "LV-011"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceCalendar = "LV-019"
)

func (d Decision) Trace() string {
	if d == DecisionApprove {
		return TraceApprove
	}
	return TraceReject
}
```

**Kriteria penerimaan:**

- Konstanta domain.TraceCalendar didefinisikan dengan nilai LV-019
- domain.Decide mengembalikan status StatusApproved ketika decision adalah DecisionApprove

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Tambahkan otomatisasi penandaan kalender tim saat cuti disetujui

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui metode Review pada Service untuk menjalankan pencatatan otomasi kalender tim (TraceCalendar) ke store ketika cabang persetujuan (DecisionApprove) dijalankan.

**Alasan:** Sesuai checklist usecase.branch dan usecase.automation, sistem harus mengeksekusi service task LV-019 'Tandai di kalender tim' secara otomatis setelah permintaan cuti disetujui.

```go
decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
	return domain.LeaveRequest{}, err
}
if decision == domain.DecisionApprove {
	if err := s.Store.SaveDecision(ctx, decided, domain.TraceCalendar); err != nil {
		return domain.LeaveRequest{}, err
	}
}
return decided, nil
```

**Kriteria penerimaan:**

- Saat decision bernilai DecisionApprove, store mencatat event dengan trace TraceCalendar (LV-019)
- Saat decision bernilai DecisionReject, otomatisasi kalender tim tidak dijalankan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui handler HTTP persetujuan cuti dan trigger kalender

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Pastikan handler approve meneruskan panggilan ke review dengan DecisionApprove yang memicu alur persetujuan dan otomasi kalender tim.

**Alasan:** Sesuai checklist api.decision dan api.trigger, pemanggilan endpoint persetujuan cuti memicu service Review yang melakukan otomatisasi kalender tim.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	h.review(w, r, domain.DecisionApprove)
}
```

**Kriteria penerimaan:**

- POST /leave-requests/{id}/approve merespons status 200 OK dengan payload data permintaan cuti yang telah disetujui
- Panggilan endpoint mengeksekusi proses persetujuan dan trigger kalender tim

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

#### S6. Pastikan pembacaan data cuti disetujui untuk kalender tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `list` · baseline terkonfirmasi · 90%

Bergantung pada: S3, S4

Pastikan handler list mengembalikan daftar permintaan cuti (termasuk yang berstatus APPROVED beserta tanggalnya) untuk kebutuhan tampilan kalender tim seluruh karyawan.

**Alasan:** Sesuai checklist api.read, layar kalender tim membutuhkan akses membaca data cuti yang sudah disetujui untuk seluruh karyawan.

```go
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	list, err := h.Service.List(r.Context(), actor(r))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": list})
}
```

**Kriteria penerimaan:**

- GET /leave-requests mengembalikan data cuti berstatus APPROVED dengan field tanggal mulai dan selesai

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S7. Tambahkan fungsi client frontend untuk menyetujui permintaan cuti

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S3, S4

Definisikan fungsi approveLeaveRequest untuk memanggil endpoint POST /leave-requests/{id}/approve dari frontend.

**Alasan:** Sesuai checklist api.client, frontend memerlukan fungsi client untuk memicu aksi persetujuan manajer yang kemudian memicu penandaan kalender tim.

```tsx
/** LV-002 Tinjau permintaan cuti, approve branch (recorded by LV-003 & LV-019) */
export function approveLeaveRequest(actorId: string, id: string, note?: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify({ note: note ?? "" }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest memanggil endpoint /leave-requests/${id}/approve dengan method POST dan header X-Actor-Id
- Mengembalikan objek Promise<LeaveRequest>

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Hubungkan panel tinjau cuti dengan opsi keputusan disetujui pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Perbarui LeaveWorkspace untuk memastikan komponen LeaveReviewPanel dirender saat pengguna masuk sebagai manajer (manager), serta menyediakan penanganan callback `onDecided` guna memuat ulang daftar permintaan cuti setelah keputusan disetujui dieksekusi.

**Alasan:** Sesuai keputusan analis untuk C1 dan checklist ui.decision, manajer harus dapat meninjau permintaan cuti dan mengambil keputusan 'Disetujui' dari antarmuka workspace.

```tsx
      {manager && (
        <LeaveReviewPanel
          actorId={actorId}
          requests={requests}
          onDecided={reload}
        />
      )}
```

**Kriteria penerimaan:**

- LeaveReviewPanel muncul saat pengguna aktif memiliki role manager
- Setelah tombol aksi persetujuan diklik dan berhasil, data permintaan dimuat ulang via reload()

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tampilkan bagian kalender tim untuk cuti yang disetujui pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6, S7

Tambahkan elemen tampilan daftar/kalender tim yang memfilter seluruh permintaan cuti dengan status APPROVED (cuti yang telah disetujui per tanggal untuk semua karyawan) pada LeaveWorkspace.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist ui.status, pengguna perlu melihat hasil otomatis penandaan cuti di kalender tim yang mencakup cuti yang sudah disetujui.

```tsx
      <section className="leave-card leave-calendar" aria-labelledby="leave-calendar-title">
        <h2 id="leave-calendar-title">Kalender Tim</h2>
        {requests.filter((r) => r.status === "APPROVED").length === 0 ? (
          <p className="leave-muted">Belum ada cuti yang disetujui.</p>
        ) : (
          <ul className="leave-calendar-list">
            {requests.filter((r) => r.status === "APPROVED").map((r) => (
              <li key={r.id}>
                <strong>{r.employeeName}</strong>: {r.startDate.slice(0, 10)} s/d {r.endDate.slice(0, 10)} ({r.days} hari)
              </li>
            ))}
          </ul>
        )}
      </section>
```

**Kriteria penerimaan:**

- Bagian Kalender Tim menampilkan semua permintaan berstatus APPROVED dengan nama karyawan dan rentang tanggal
- Menampilkan pesan fallback ketika belum ada cuti yang disetujui

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S10. Perbarui unit test service untuk memeriksa trace aktivitas persetujuan dan kalender tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui pengujian TestReviewRecordsTheBranchTask di service_test.go untuk memvalidasi urutan trace event yang tercatat pada saat branch persetujuan (approval) dieksekusi, termasuk memastikan task penandaan kalender tim (LV-019) dan pencatatan cuti disetujui terekam dalam event store.

**Alasan:** Analyst menetapkan pembaruan service_test.go untuk C1 [test.branches] dan C3 [test.flow] guna memastikan eksekusi keputusan Disetujui mencatat trace aktivitas sesuai diagram proses yang baru.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want status %s, got %s", domain.StatusApproved, got.Status)
	}
	// Verifikasi trace event approval dan penandaan kalender tim LV-019
	foundCalendarTask := false
	for _, log := range store.Log {
		if log.Trace == "LV-019" {
			foundCalendarTask = true
			break
		}
	}
	if !foundCalendarTask {
		t.Fatalf("expected trace LV-019 for team calendar, events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi alur branch persetujuan berhasil dijalankan dengan status StatusApproved.
- Event store mencatat trace task otomatis penandaan kalender tim (LV-019) saat review disetujui.
- Semua test di package backend/internal/leave/application lulus tanpa regresi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui component test LeaveReviewPanel untuk alur persetujuan cuti dan kalender tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui leave-review-panel.test.tsx untuk memvalidasi interaksi persetujuan cuti oleh manajer serta memastikan pembaruan tampilan dan notifikasi setelah pengajuan berhasil disetujui (termasuk status kalender tim yang relevan).

**Alasan:** Analyst menetapkan pembaruan leave-review-panel.test.tsx untuk C3 [test.ui] guna memastikan fungsionalitas UI review dan transisi status/konfirmasi kalender teruji dengan benar.

```tsx
it("approves leave request and updates panel state", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel memicu API approveLeaveRequest dengan parameter actorId dan requestId yang benar.
- Callback onDecided dipanggil setelah proses review persetujuan selesai.
- Komponen merender state permintaan menunggu dan menyaring permintaan yang sudah disetujui atau milik aktor sendiri.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S10)
- `ACTIVITY_ADDED:LV-019` `usecase.automation`: ditangani (S4)
- `ACTIVITY_ADDED:LV-019` `api.trigger`: ditangani (S5)
- `ACTIVITY_ADDED:LV-019` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-019` `ui.status`: ditangani (S9)
- `ACTIVITY_ADDED:LV-019` `api.read`: ditangani (S6)
- `ACTIVITY_ADDED:LV-019` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-019` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-019` `test.ui`: ditangani (S11)

## Asumsi

- Keputusan disetujui menggunakan nilai 'approve' yang sudah ada pada domain decision.
- Sistem kalender tim menggunakan data dari permintaan cuti yang berstatus APPROVED untuk ditampilkan per tanggal.
- Tugas LV-019 dijalankan secara otomatis di sisi backend pada saat proses persetujuan cuti berhasil.

## Risiko

- Apakah ada status intermediate baru sebelum atau sesudah 'Tandai di kalender tim' (misal: 'CALENDAR_MARKED' atau tetap 'APPROVED')? Saat ini diasumsikan status tetap 'APPROVED' sesuai constraint yang ada.
- Apakah penandaan kalender tim memerlukan entitas/tabel khusus kalender tersendiri di database atau cukup mengandalkan query data cuti berstatus APPROVED dengan event log TraceCalendar (LV-019)?
- Performa query kalender tim pada rentang tanggal besar jika volume data cuti yang disetujui meningkat drastis

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 7 calls · 34480 tokens · 28 s
