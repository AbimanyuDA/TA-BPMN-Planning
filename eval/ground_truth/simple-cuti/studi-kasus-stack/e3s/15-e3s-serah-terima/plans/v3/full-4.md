# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:01 UTC

## Ringkasan

Rencana ini menambahkan alur paralel (AND stack) pasca-persetujuan peninjauan cuti yang mencakup pencatatan cuti disetujui serta pengisian rencana serah terima oleh karyawan (LV-020). Implementasi mencakup migrasi tabel baru handover_plans, pembaruan domain model dan use case service, endpoint HTTP baru, komponen UI form serah terima serta pengujian di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-AND stack task (split side).
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task (split side) and before an invisible XOR-AND stack task (join side).
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Catat cuti disetujui", "Isi rencana serah terima"). · τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana integrasi penyimpanan untuk data rencana serah terima pada tugas 'Isi rencana serah terima' harus dihubungkan dengan proses cuti yang disetujui?
- **Perlu dikonfirmasi**: Bagaimana format detail spesifik dari rencana serah terima yang harus divalidasi oleh sistem?
- **Perlu dikonfirmasi**: Siapa saja yang berhak melihat progres dari rencana serah terima selain karyawan yang bersangkutan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan detail pengganti dan pekerjaan yang diserahkan dalam rencana serah terima di tingkat basis data?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | - | S10 |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7 | S11, S12 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S8, S9 | S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema tabel handover_plans dan migrasi status serah terima

**CREATE** `backend/migrations/000003_handover_plans.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Buat tabel baru `handover_plans` yang menyimpan data rencana serah terima (pengganti `delegate_id` yang mereferensikan `employees`, deskripsi pekerjaan yang dialihkan `tasks_description`) dan waktu pengisian. Tabel ini mereferensikan `leave_requests(id)` dan berfungsi sebagai tempat sinkronisasi/status paralel untuk menyelesaikan alur serah terima cuti.

**Alasan:** Sesuai kebutuhan C3 dan C4 serta keputusan analis, penambahan tugas 'Isi rencana serah terima' (C4) dan koordinasi paralel stack XOR-AND (C3) memerlukan penyimpanan data rencana serah terima yang terkait dengan permintaan cuti.

```sql
CREATE TABLE handover_plans (
    request_id UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    delegate_id TEXT NOT NULL REFERENCES employees (id),
    tasks_description TEXT NOT NULL CHECK (char_length(tasks_description) BETWEEN 1 AND 1000),
    submitted_at TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.up.sql dapat dieksekusi tanpa error pada database PostgreSQL.
- Tabel handover_plans terbentuk dengan foreign key ke leave_requests(id) dan employees(id).
- Constraint panjang tasks_description dan delegate_id tervalidasi dengan benar.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback tabel handover_plans

**CREATE** `backend/migrations/000003_handover_plans.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Buat file migration down untuk menghapus tabel `handover_plans` jika migrasi dibatalkan.

**Alasan:** Mengikuti konvensi migrasi proyek yang menyediakan pasangan file up dan down untuk setiap versi skema migrasi.

```sql
DROP TABLE IF EXISTS handover_plans;
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plans.down.sql berhasil mengeksekusi DROP TABLE handover_plans tanpa menyisakan artefak skema.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Implementasi query penyimpanan dan pengecekan handover plan pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Tambahkan metode `SaveHandoverPlan` dan `GetHandoverPlan` pada `Store` untuk mencatat serah terima tugas cuti dan memvalidasi penyelesaian cabang paralel serah terima.

**Alasan:** Sesuai dengan implementasi adapter persistensi database (E8, E19, E34), data rencana serah terima dari tabel handover_plans perlu dapat disimpan secara transaksional bersama event pencatatan.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, requestID, delegateID, tasks string, submittedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO handover_plans (request_id, delegate_id, tasks_description, submitted_at)
VALUES ($1::uuid, $2, $3, $4)`,
			requestID, delegateID, tasks, submittedAt)
		if err != nil {
			return fmt.Errorf("insert handover plan: %w", err)
		}
		return event(ctx, tx, requestID, delegateID, trace, "HANDOVER_SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Metode SaveHandoverPlan berhasil memasukkan data serah terima ke tabel handover_plans.
- Error handling dan pencatatan event log dilakukan secara atomik di dalam transaksi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui status domain dan fungsi serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui tipe domain untuk menambahkan konstanta status jika diperlukan (misal StatusApproved menanti handover, atau flag handover), field serah terima pada struct LeaveRequest, konstanta trace baru, serta fungsi domain SubmitHandover untuk mengisi rencana serah terima.

**Alasan:** Sesuai perubahan C1, C3, dan C4, saat pengajuan disetujui proses masuk ke blok paralel yang mencakup pengisian rencana serah terima oleh karyawan, di mana cuti hanya menjadi final setelah rencana ini diisi.

```go
var (
	ErrHandoverRequired = errors.New("handover plan is required")
	ErrNotApproved     = errors.New("leave request must be approved to submit handover")
)

const TraceHandover = "LV-005"

type HandoverPlan struct {
	SubstituteID string `json:"substituteId"`
	WorkDetails  string `json:"workDetails"`
}

func SubmitHandover(req LeaveRequest, actor Employee, plan HandoverPlan, now time.Time) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusApproved {
		return LeaveRequest{}, ErrNotApproved
	}
	if strings.TrimSpace(plan.SubstituteID) == "" || strings.TrimSpace(plan.WorkDetails) == "" {
		return LeaveRequest{}, ErrHandoverRequired
	}
	next := req
	next.Handover = &plan
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi SubmitHandover menolak jika pemanggil bukan pemilik pengajuan cuti
- Fungsi SubmitHandover menolak jika substituteId atau workDetails kosong
- Fungsi SubmitHandover menolak jika pengajuan belum berstatus disetujui

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Tambahkan method use case SubmitHandover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan method SubmitHandover pada Service untuk mengecek aktor, memanggil aturan domain SubmitHandover, dan menyimpan perubahan serah terima beserta trace event melalui store.

**Alasan:** Mendukung usecase handler untuk aktivitas C4 'Isi rencana serah terima' dan memastikan penyelesaian cabang paralel tercatat sesuai kontrak aplikasi.

```go
type HandoverInput struct {
	SubstituteID string `json:"substituteId"`
	WorkDetails  string `json:"workDetails"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	plan := domain.HandoverPlan{SubstituteID: in.SubstituteID, WorkDetails: in.WorkDetails}
	updated, err := domain.SubmitHandover(req, actor, plan, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Method Service.SubmitHandover berhasil menyimpan rencana serah terima dengan event trace yang sesuai
- Method mengembalikan error jika validasi domain serah terima gagal

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan HTTP handler untuk menyimpan rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S4, S5

Tambahkan method handover pada Handler untuk mem-parsing payload JSON HandoverInput dan memanggil Service.SubmitHandover, serta mendaftarkan rutenya di router HTTP.

**Alasan:** Menyediakan endpoint REST API bagi Karyawan untuk menyelesaikan tugas C4 'Isi rencana serah terima' dalam blok paralel C3.

```go
type handoverInput struct {
	SubstituteID string `json:"substituteId"`
	WorkDetails  string `json:"workDetails"`
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), application.HandoverInput(
		in,
	))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/handover memvalidasi payload JSON dan merespons 200 OK dengan data cuti terupdate
- Endpoint mengembalikan HTTP error code yang sesuai jika terjadi error domain/validasi

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S7. Tampilkan indikator kemajuan cabang paralel pada panel review

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S6

Perbarui komponen panel review untuk menampilkan status cabang paralel (misal: pencatatan cuti dan rencana serah terima) yang sedang berjalan atau sudah selesai pada permintaan yang disetujui.

**Alasan:** Sesuai keputusan C3 ui.progress, antarmuka perlu menampilkan status kemajuan cabang paralel yang terbentuk dari stack XOR-AND agar pengguna dapat memantau tugas yang masih terbuka dan yang sudah selesai.

```tsx
export function ReviewItemProgress({ request }: { request: LeaveRequest }) {
  return (
    <div className="leave-parallel-progress">
      <span className={request.recordedAt ? "status-done" : "status-open"}>
        Catat cuti: {request.recordedAt ? "Selesai" : "Menunggu"}
      </span>
      <span className={request.handoverPlan ? "status-done" : "status-open"}>
        Serah terima: {request.handoverPlan ? "Selesai" : "Menunggu"}
      </span>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Status 'Catat cuti' dan 'Serah terima' tampil di item permintaan yang relevan
- Menampilkan status cabang yang masih terbuka atau sudah selesai secara akurat

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Buat komponen form rencana serah terima tugas karyawan

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 95%

Bergantung pada: S6

Buat form HandoverPlanForm untuk karyawan mengisi siapa pengganti dan deskripsi pekerjaan yang diserahkan untuk permintaan cuti yang disetujui sesuai aktivitas LV-020.

**Alasan:** Aktivitas baru C4 (LV-020) mewajibkan karyawan mengisi rencana serah terima sebelum cuti menjadi final, sehingga dibutuhkan antarmuka form khusus sesuai checklist ui.screen.

```tsx
export function HandoverPlanForm({ actorId, requestId, onSubmitted }: HandoverPlanFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [tasks, setTasks] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      const updated = await submitHandoverPlan(actorId, requestId, { substituteId, tasks });
      onSubmitted(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Isi rencana serah terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Karyawan Pengganti
        <input required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>Simpan Rencana</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverPlanForm berhasil merender field pengganti dan deskripsi pekerjaan
- Form dapat disubmit dengan benar dan menangani state loading serta pesan error

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambahkan aturan styling untuk form rencana serah terima dan indikator progres paralel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Tambahkan kelas styling pendukung form serah terima serta tampilan badge/status progres cabang paralel di leave.css menggunakan token CSS yang sudah ada.

**Alasan:** Memenuhi checklist style.screen untuk menyediakan gaya tata letak dan status yang konsisten dengan desain sistem yang ada.

```css
.leave-parallel-progress {
  display: flex;
  gap: 8px;
  margin-top: 8px;
  font-size: 0.8125rem;
}

.leave-parallel-progress .status-open {
  color: var(--color-pending);
  background: var(--color-pending-bg);
  padding: 2px 8px;
  border-radius: var(--radius);
}

.leave-parallel-progress .status-done {
  color: var(--color-approved);
  background: var(--color-approved-bg);
  padding: 2px 8px;
  border-radius: var(--radius);
}
```

**Kriteria penerimaan:**

- Status terbuka dan selesai memiliki gaya visual yang kontras sesuai token desain
- Form rencana serah terima terintegrasi rapi dengan tata letak leave-card dan leave-form

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Perbarui pengujian Review service untuk percabangan persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Sesuaikan ekspektasi status dan trace pada TestReviewRecordsTheBranchTask saat keputusan disetujui (domain.DecisionApprove), memastikan status yang dihasilkan mencerminkan cabang yang mengarah ke blok paralel serah terima dan pencatatan.

**Alasan:** Sesuai keputusan C1 [test.branches], status dan trace pasca persetujuan kini menuju invisible XOR-AND stack task (split side) sebelum finalisasi.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		// assertion logic as in E10
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa error untuk kedua cabang (Approve dan Reject).

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui pengujian HTTP persetujuan untuk menangani blok paralel stack

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S7

Perbarui skenario TestSubmitThenApprove dan tambahkan pengujian untuk kondisi saat persetujuan selesai, salah satu cabang masih terbuka (rencana serah terima belum diisi), serta saat seluruh cabang paralel selesai.

**Alasan:** C3 [test.branches] mewajibkan pengujian untuk hasil keputusan lain, seluruh cabang paralel selesai, dan satu cabang masih terbuka.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("approve: %d %v", code, body)
	}
	// Cuti baru final setelah rencana serah terima diisi (satu cabang masih terbuka)
	if body["data"].(map[string]any)["status"] == "FINAL_APPROVED" {
		t.Fatalf("should not be finalized before handover plan")
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove memverifikasi state saat disetujui manajer dan memastikan cuti belum final sebelum rencana serah terima diselesaikan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Perbarui pengujian LeaveReviewPanel terhadap alur review permintaan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-DECISION → GW-LV-SERAH-SPLIT

Bergantung pada: S7

Sesuaikan pengujian LeaveReviewPanel agar selaras dengan mock data dan status transisi pasca peninjauan manajer yang kini melewati blok paralel.

**Alasan:** C3 [test.existing] mengharuskan pengujian unit frontend yang berada pada alur persetujuan diperbarui sesuai perubahan kontrak status permintaan.

```tsx
  it("approves without a note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.click(screen.getByRole="button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1");
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Semua test suite dalam leave-review-panel.test.tsx lulus pengujian Vitest.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S13. Tambahkan pengujian HTTP alur pengisian rencana serah terima dan izin akses

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Tambahkan fungsi test baru di handler_test.go untuk menguji endpoint pengisian rencana serah terima (/api/v1/leave-requests/:id/handover), validasi payload (pengganti dan uraian pekerjaan), pengecekan role/permission karyawan pemohon, serta penolakan jika status cuti tidak sesuai.

**Alasan:** C4 [test.flow] memerlukan pengujian integrasi HTTP untuk transisi penyerahan tugas serah terima, batasan akses aktor, dan handling kondisi error.

```go
func TestHandoverPlanFlowAndPermissions(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Hanya karyawan pemilik yang berhak mengisi serah terima
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-dimas", `{"delegateId":"e-dimas","tasks":"Handover task"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want forbidden, got %d", code)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"delegateId":"e-dimas","tasks":"Handover task"}`)
	if code != http.StatusOK {
		t.Fatalf("want ok, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengisian rencana serah terima oleh aktor yang bukan pemilik menghasilkan HTTP 403 Forbidden.
- Pengisian serah terima yang valid oleh pemilik cuti menghasilkan HTTP 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Perubahan ini menggunakan status yang sudah ada (APPROVED) tanpa memerlukan guard status state tambahan di luar logika domain yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka pengguna untuk tombol setujui sudah ada dan tidak memerlukan opsi keputusan baru pada komponen peninjauan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan setujui sudah ada melalui rute /approve dan tidak memerlukan nilai keputusan baru di HTTP handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.sync_all`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.progress`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.existing`: ditangani (S12)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S13)

## Asumsi

- Keputusan disetujui menggunakan endpoint dan struktur data keputusan approve yang sudah ada.
- Tugas baru 'Isi rencana serah terima' dan penanganan paralel berikutnya ditangani oleh perubahan terpisah.
- Struktur tabel migrasi baru akan mengikuti pola penamaan dan konvensi dari migrasi sebelumnya.
- Karyawan bertanggung jawab mengisi rencana serah terima melalui antarmuka workspace.
- Rencana serah terima disimpan terkait dengan permintaan cuti dan wajib diisi sebelum cuti dianggap final.

## Risiko

- Apakah diagram BPMN mewajibkan status baru pada kolom `leave_requests.status` (seperti 'HANDOVER_PENDING' atau 'RECORDED') ataukah status 'APPROVED' tetap dipertahankan dan kelengkapan stack paralel cukup diindikasikan oleh eksistensi entri di `handover_plans`?
- Apakah ada status khusus (misal PENDING_HANDOVER) yang perlu ditampilkan secara eksplisit kepada pengguna sebelum status menjadi COMPLETED/FINAL, ataukah status APPROVED sudah cukup dengan flag kelengkapan serah terima?
- Apakah karyawan pengganti harus dipilih melalui dropdown daftar karyawan aktif atau input teks bebas?
- Kapan batas waktu (deadline) pengisian rencana serah terima sebelum pengajuan cuti dianggap hangus atau dibatalkan?
- Apakah pengisian rencana serah terima memiliki batas waktu kedaluwarsa setelah persetujuan manajer diberikan?
- Transisi status saat salah satu cabang paralel belum selesai berpotensi membuat status cuti menggantung jika join gateway tidak menangani status parsial dengan jelas.

## Temuan reviewer lain

- **medium** (S7, S8): Pada S8 dan S7, komponen HandoverPlanForm dibuat tetapi belum ada penjelasan di mana form tersebut diintegrasikan ke halaman utama pemohon atau bagaimana pemohon mengaksesnya setelah cuti disetujui.
- **low** (S3, S4, S5): Perlu dipastikan penanganan konkurensi (misal race condition saat pencatatan cuti dan pengisian handover selesai bersamaan) saat melakukan join cabang paralel pada domain/service.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.SubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.handover`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverPlanFlowAndPermissions`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 8 calls · 46195 tokens · 59 s
