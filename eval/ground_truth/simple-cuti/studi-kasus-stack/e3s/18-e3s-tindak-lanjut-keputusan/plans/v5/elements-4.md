# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposal.up.sql

Buat migrasi skema untuk kontak darurat dan usulan tanggal lain

Menambahkan kolom emergency_contact_name dan emergency_contact_phone pada leave_requests untuk tugas LV-025, serta kolom proposed_start_date dan proposed_end_date untuk tugas LV-026 beserta CHECK constraint agar proposed_end_date >= proposed_start_date.

- Migrasi 000003_add_emergency_contact_and_proposal.up.sql berhasil dijalankan pada database postgres.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date terdefinisi pada tabel leave_requests.
- Constraint check_proposed_dates menolak jika salah satu tanggal null atau proposed_end_date < proposed_start_date.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE,
    ADD CONSTRAINT check_proposed_dates CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_start_date IS NOT NULL AND proposed_end_date IS NOT NULL AND proposed_end_date >= proposed_start_date)
    );
```

## S2 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposal.down.sql

Buat skrip rollback migrasi kontak darurat dan usulan tanggal

Menghapus kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date beserta constraint dari tabel leave_requests saat rollback.

- Migrasi rollback 000003_add_emergency_contact_and_proposal.down.sql dapat dieksekusi tanpa error.
- Kolom-kolom yang ditambahkan pada migrasi up terhapus bersih dari tabel leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest dan pemetaan query di adapter postgres

Perbarui konstanta selectRequest di Store untuk menyertakan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date agar entitas terbaca lengkap.

- Query selectRequest menyertakan 4 kolom baru.
- Fungsi pemindaian (Scan) pembaca entitas domain.LeaveRequest tidak runtime mismatch.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone,
       r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · SaveDecision

Perbarui SaveDecision dan tambahkan SaveEmergencyContact pada Store

Perbarui SaveDecision untuk menyimpan usulan tanggal LV-026 (proposed_start_date, proposed_end_date) jika ada penolakan, serta tambahkan method SaveEmergencyContact untuk LV-025 dalam satu transaksi bersama pencatatan leave_events.

- SaveDecision berhasil memperbarui proposed_start_date dan proposed_end_date beserta event audit saat penolakan.
- SaveEmergencyContact berhasil menyimpan nama dan nomor telepon kontak darurat serta mencatat event audit.
- Jika ID permohonan cuti tidak ditemukan atau terjadi konflik status, fungsi mengembalikan error yang sesuai.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    proposed_start_date = $6, proposed_end_date = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ProposedStartDate, req.ProposedEndDate)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}

func (s Store) SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`,
			req.ID, req.EmergencyContactName, req.EmergencyContactPhone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrNotFound
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta trace, dan tambahkan validasi untuk LV-025 dan LV-026

Perbarui struct LeaveRequest dengan field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, dan ProposedEndDate (*time.Time). Tambahkan konstanta TraceEmergencyContact = "LV-025" dan TraceProposeDates = "LV-026". Tambahkan error domain baru seperti ErrContactRequired, ErrContactPhoneRequired, ErrProposedDatePast, ErrProposedDateOrder, dan ErrProposedTooLong. Tambahkan method SetEmergencyContact(employee Employee, name, phone string) error pada LeaveRequest yang memastikan hanya pemilik (RoleEmployee dan EmployeeID cocok) yang bisa mengisi kontak dan data kontak tidak boleh kosong. Tambahkan method ProposeDates(reviewer Employee, start, end time.Time, now time.Time) error atau validasi usulan tanggal pada review penolakan: tanggal mulai usulan tidak boleh sebelum hari ini (now, dipotong waktu tanggal), start <= end, dan selisih hari maksimal 30 hari (kedua ujung dihitung).

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, dan ProposedEndDate
- Konstanta trace LV-025 dan LV-026 terdefinisi
- Method pengisian kontak darurat menolak jika nama/nomor kosong atau dilakukan bukan oleh pemohon
- Validasi tanggal usulan menolak usulan sebelum hari ini, start > end, atau durasi > 30 hari

```go
const (
	TraceEmergencyContact = "LV-025"
	TraceProposeDates     = "LV-026"
)

var (
	ErrContactRequired      = errors.New("emergency contact name is required")
	ErrContactPhoneRequired = errors.New("emergency contact phone is required")
	ErrProposedDatePast     = errors.New("proposed date cannot be in the past")
)

type LeaveRequest struct {
	// ... existing fields ...
	EmergencyContactName  string
	EmergencyContactPhone string
	ProposedStartDate     *time.Time
	ProposedEndDate       *time.Time
}

func (r *LeaveRequest) ConfirmEmergencyContact(actor Employee, name, phone string) error {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" { return ErrContactRequired }
	if phone == "" { return ErrContactPhoneRequired }
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	return nil
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store dan Service untuk mendukung kontak darurat dan usulan tanggal penolakan

Perbarui interface Store di application layer untuk memasukkan method SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error. Modifikasi ReviewInput agar memuat field opsional ProposedStartDate dan ProposedEndDate (*string). Perbarui implementasi Review pada Service agar saat menolak (DecisionReject) dan field proposed dates disediakan, tanggal usulan diparse dan divalidasi aturan LV-026 sebelum disimpan via Store.SaveDecision. Tambahkan DTO EmergencyContactInput (Name, Phone string) dan method ConfirmEmergencyContact(ctx context.Context, actorID string, requestID string, in EmergencyContactInput) (domain.LeaveRequest, error) pada Service untuk menjalankan LV-025.

- ReviewInput memuat ProposedStartDate dan ProposedEndDate
- ConfirmEmergencyContact memvalidasi aktor dan memanggil SaveEmergencyContact dengan trace LV-025
- Penolakan dengan tanggal usulan memvalidasi format dan aturan tanggal LV-026
- Error parsing atau validasi mengembalikan error domain/aplikasi yang sesuai

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type ReviewInput struct {
	Note              string  `json:"note"`
	ProposedStartDate *string `json:"proposed_start_date"`
	ProposedEndDate   *string `json:"proposed_end_date"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in EmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Get(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := req.ConfirmEmergencyContact(actor, in.Name, in.Phone); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveEmergencyContact(ctx, req, domain.TraceEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan route dan handler konfirmasi kontak darurat serta sesuaikan handler reject

Di method Register, daftarkan route baru `POST /api/v1/leave-requests/{id}/emergency-contact` yang memanggil handler emergencyContact untuk task LV-025. Implementasikan method `emergencyContact(w http.ResponseWriter, r *http.Request)` yang mendecode `application.EmergencyContactInput`, memanggil `h.Service.ConfirmEmergencyContact`, dan mengembalikan status 200 OK dengan data permintaan yang diperbarui. Pastikan handler reject meneruskan input review yang berisi data `ProposedStartDate` dan `ProposedEndDate` ke Service.

- Route POST /api/v1/leave-requests/{id}/emergency-contact terdaftar
- Request body didecode dengan benar dan mengembalikan HTTP 400 jika tidak valid
- Respons sukses mengembalikan status HTTP 200 dengan payload LeaveRequest terbaru
- Handler penolakan mendukung pengiriman usulan tanggal alternatif

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.emergencyContact) // LV-025
}

func (h Handler) emergencyContact(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.EmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S8 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Perbarui tipe LeaveRequest dan tambahkan fungsi klien API untuk kontak darurat dan usulan tanggal

Perbarui interface `LeaveRequest` di frontend/lib/api.ts untuk menambahkan properti `emergency_contact_name: string`, `emergency_contact_phone: string`, `proposed_start_date: string | null`, dan `proposed_end_date: string | null`. Perbarui interface `ReviewInput` (atau payload reject) agar mencakup `proposed_start_date?: string` dan `proposed_end_date?: string`. Tambahkan interface `EmergencyContactInput { name: string; phone: string }` dan buat fungsi export `confirmEmergencyContact(actorId: string, requestId: string, input: EmergencyContactInput): Promise<LeaveRequest>` yang memanggil `POST /leave-requests/${requestId}/emergency-contact`.

- Interface LeaveRequest memiliki properti emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date
- Fungsi confirmEmergencyContact tersedia dan memanggil endpoint yang tepat dengan method POST
- Payload penolakan/review mendukung field proposed_start_date dan proposed_end_date

```typescript
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface ReviewInput {
  note?: string;
  proposed_start_date?: string;
  proposed_end_date?: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  requestId: string,
  input: EmergencyContactInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-review__proposal

Tambahkan gaya CSS untuk form konfirmasi kontak darurat dan usulan tanggal penolakan

Tambahkan selector styling di leave.css untuk komponen form dialog/inline kontak darurat (.leave-emergency-form) dan input usulan tanggal alternatif pada panel penolakan (.leave-review__proposal, .leave-review__dates). Pastikan tata letak grid dan flex selaras dengan exemplar formulir yang sudah ada.

- Class .leave-emergency-form dan .leave-review__proposal terdefinisi tanpa konflik CSS
- Input tanggal usulan dan input kontak darurat tertata rapi secara responsif sesuai tata letak form

```css
.leave-emergency-form {
  margin-top: 8px;
  padding: 10px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  display: grid;
  gap: 8px;
  background: var(--color-surface);
}

.leave-emergency-form__inputs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.leave-review__proposal {
  margin-top: 8px;
  display: grid;
  gap: 6px;
}

.leave-review__dates {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui form review penolakan cuti untuk mendukung usulan tanggal lain (LV-026)

Perbarui komponen ReviewItem pada LeaveReviewPanel agar Atasan dapat opsional mengisi tanggal usulan mulai dan selesai saat melakukan penolakan (LV-026). Tambahkan state proposedStartDate dan proposedEndDate, validasi sisi klien bahwa jika salah satu diisi maka keduanya wajib diisi dan end >= start, lalu teruskan nilai tersebut ke rejectLeaveRequest (atau payload ReviewInput terkait).

- Form review menyediakan opsi input Usulan Tanggal Mulai dan Usulan Tanggal Selesai
- Menolak permohonan tanpa usulan tanggal tetap berhasil
- Menolak permohonan dengan menyertakan rentang usulan tanggal berhasil mengirim proposed_start_date dan proposed_end_date ke API
- Pesan kesalahan muncul jika tanggal usulan selesai lebih awal dari tanggal usulan mulai

```tsx
  const [proposedStartDate, setProposedStartDate] = useState("");
  const [proposedEndDate, setProposedEndDate] = useState("");

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "reject" && ((proposedStartDate && !proposedEndDate) || (!proposedStartDate && proposedEndDate))) {
      setError("Kedua tanggal usulan harus diisi bila mengusulkan tanggal.");
      return;
    }
    if (decision === "reject" && proposedStartDate && proposedEndDate && proposedEndDate < proposedStartDate) {
      setError("Tanggal akhir usulan tidak boleh sebelum tanggal mulai usulan.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id)
        : await rejectLeaveRequest(actorId, request.id, note, proposedStartDate || undefined, proposedEndDate || undefined);
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi kontak darurat, usulan tanggal lain, serta form konfirmasi kontak darurat (LV-025)

Perbarui LeaveList untuk menampilkan usulan tanggal alternatif (jika ada pada permohonan yang ditolak) dan detail kontak darurat. Khusus untuk Karyawan pemilik permohonan yang berstatus APPROVED namun belum mengisi kontak darurat (emergencyContactName atau emergencyContactPhone kosong), sediakan form/input inline untuk mengisi 'Nama Kontak' dan 'Nomor Telepon' serta tombol 'Simpan Kontak Darurat' yang memanggil API confirmEmergencyContact (LV-025).

- Kolom tabel menampilkan usulan tanggal baru jika request ditolak dengan tanggal alternatif
- Jika status APPROVED dan kontak darurat belum diisi, Karyawan dapat mengisi nama serta nomor telepon darurat
- Memanggil confirmEmergencyContact dan menyegarkan data saat formulir kontak darurat berhasil disimpan
- Setelah diisi, nama dan nomor telepon kontak darurat tampil pada baris permintaan

```tsx
export function LeaveList({ title, requests, showEmployee, actorId, onUpdated }: LeaveListProps) {
  return (
    // ... tabel permintaan ...
    <tbody>
      {requests.map((r) => (
        <tr key={r.id}>
          {showEmployee && <td>{r.employeeName}</td>}
          <td>
            {formatRange(r.startDate, r.endDate)}
            {r.proposedStartDate && r.proposedEndDate && (
              <div className="leave-muted">
                Usulan atasan: {formatRange(r.proposedStartDate, r.proposedEndDate)}
              </div>
            )}
          </td>
          <td>{r.days}</td>
          <td>
            <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
          </td>
          <td>
            <div>{r.reviewNote || "—"}</div>
            {r.emergencyContactName ? (
              <small className="leave-muted">Kontak: {r.emergencyContactName} ({r.emergencyContactPhone})</small>
            ) : (!showEmployee && r.status === "APPROVED" && (
              <EmergencyContactInlineForm actorId={actorId} requestId={r.id} onSaved={onUpdated} />
            ))}
          </td>
        </tr>
      ))}
    </tbody>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan prop actorId dan callback reload ke LeaveList

Perbarui pemanggilan LeaveList di LeaveWorkspace agar meneruskan actorId={actor.id} dan onUpdated={reload} sehingga interaksi konfirmasi kontak darurat (LV-025) dapat mengirimkan data identitas aktor dan me-refresh daftar permintaan secara otomatis.

- LeaveList menerima actorId dan onUpdated tanpa galat typecheck TypeScript
- Daftar permintaan cuti otomatis diperbarui setelah kontak darurat berhasil disimpan

```tsx
          {actor && (
            <div className="leave-grid">
              {manager ? (
                <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
              ) : (
                <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
              )}
              <LeaveList
                title={manager ? "Semua permintaan" : "Permintaan saya"}
                requests={requests}
                showEmployee={manager}
                actorId={actor.id}
                onUpdated={reload}
              />
            </div>
          )}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · SaveEmergencyContact

Tambahkan mock SaveEmergencyContact pada leavetest Store

Perbarui mock Store di leavetest untuk mengimplementasikan method SaveEmergencyContact(ctx context.Context, r domain.LeaveRequest, trace string) error. Method ini memutakhirkan r.EmergencyContactName dan r.EmergencyContactPhone pada entitas terkait di map s.Saved, serta menambahkan pencatatan event ke s.Log.

- leavetest.Store memenuhi interface Store di package application.
- Pemanggilan SaveEmergencyContact menyimpan kontak darurat dan mencatat trace ke s.Log.

```go
func (s *Store) SaveEmergencyContact(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrNotFound
	}
	cur, ok := s.Saved[r.ID]
	if !ok {
		return domain.ErrNotFound
	}
	cur.EmergencyContactName = r.EmergencyContactName
	cur.EmergencyContactPhone = r.EmergencyContactPhone
	s.Saved[r.ID] = cur
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestEmergencyContactAndProposedDates

Tambah unit test domain untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Tambahkan unit test untuk method ConfirmEmergencyContact (LV-025) yang menguji keberhasilan pembaruan kontak oleh pemilik, penolakan bila aktor bukan pemilik (ErrForbidden), dan penolakan nama atau telepon kosong (ErrContactRequired / ErrContactPhoneRequired). Tambahkan juga pengujian aturan usulan tanggal penolakan (LV-026) seperti tanggal usulan tidak boleh di masa lalu (ErrProposedDatePast), end date sebelum start date, dan rentang usulan melebihi 30 hari.

- Test memastikan hanya pemilik cuti berstatus karyawan yang dapat mengonfirmasi kontak darurat.
- Test memvalidasi kegagalan jika nama atau telepon kontak darurat kosong.
- Test memastikan aturan batas usulan tanggal penolakan (LV-026) diverifikasi dengan benar.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	if err := req.ConfirmEmergencyContact(budi, "Budi", "081234"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := req.ConfirmEmergencyContact(rina, "", "081234"); !errors.Is(err, ErrContactRequired) {
		t.Fatalf("want ErrContactRequired, got %v", err)
	}
	if err := req.ConfirmEmergencyContact(rina, "Andi", "081234"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyContactName != "Andi" || req.EmergencyContactPhone != "081234" {
		t.Fatalf("contact not updated: %+v", req)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceEmergencyContactAndProposal

Tambah pengujian application service untuk kontak darurat dan penolakan dengan usulan tanggal

Tambahkan pengujian Service.ConfirmEmergencyContact untuk memverifikasi penyimpanan data kontak darurat bersama trace domain.TraceEmergencyContact ("LV-025"). Tambahkan juga test pada Review untuk skenario penolakan (DecisionReject) dengan menyertakan usulan tanggal alternatif (LV-026) guna memastikan tanggal tersimpan dengan benar di Store.

- Service.ConfirmEmergencyContact sukses memperbarui kontak dan mencatat trace LV-025 pada store.
- Service.Review saat DecisionReject dengan usulan tanggal memvalidasi format tanggal dan mencatat usulan pada permintaan.

```go
func TestConfirmEmergencyContactService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	updated, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, EmergencyContactInput{
		Name: "Keluarga", Phone: "08111111",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.EmergencyContactName != "Keluarga" {
		t.Fatalf("unexpected name: %s", updated.EmergencyContactName)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceEmergencyContact {
		t.Fatalf("want LV-025 event, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactHandlerAndRejectProposal

Tambah pengujian endpoint HTTP untuk kontak darurat dan usulan tanggal penolakan

Tambahkan pengujian HTTP handler untuk route POST /api/v1/leave-requests/{id}/emergency-contact untuk memastikan respon 200 OK dan pembaruan kontak darurat ketika dipanggil oleh pemilik cuti. Tambahkan juga pengujian route penolakan POST /api/v1/leave-requests/{id}/reject yang menyertakan proposed_start_date dan proposed_end_date.

- Pemanggilan POST /api/v1/leave-requests/{id}/emergency-contact dengan payload valid mengembalikan HTTP 200 OK.
- Pemanggilan POST /api/v1/leave-requests/{id}/reject dengan proposed_start_date dan proposed_end_date mengembalikan HTTP 200 OK.

```go
func TestEmergencyContactHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Keluarga","phone":"0812345"}`)
	if code != http.StatusOK {
		t.Fatalf("emergency contact: %d %v", code, body)
	}
	res := body["data"].(map[string]any)
	if res["emergency_contact_name"] != "Keluarga" || res["emergency_contact_phone"] != "0812345" {
		t.Fatalf("unexpected data: %+v", res)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · TestReviewPanelProposedDates

Tambah pengujian komponen LeaveReviewPanel untuk usulan tanggal lain saat penolakan

Perbarui unit test LeaveReviewPanel untuk menguji input usulan tanggal alternatif (LV-026): memverifikasi validasi saat hanya satu tanggal yang diisi atau tanggal selesai mendahului tanggal mulai, serta memastikan fungsi rejectLeaveRequest dipanggil beserta parameter proposedStartDate dan proposedEndDate ketika diisi lengkap.

- Test memverifikasi validasi formulir ketika rentang tanggal usulan tidak valid.
- Test memastikan rejectLeaveRequest menerima proposedStartDate dan proposedEndDate.

```tsx
it("submits proposed alternative dates when rejecting", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Jadwal padat");
  await user.type(screen.getByLabelText("Usulan Mulai"), "2026-11-20");
  await user.type(screen.getByLabelText("Usulan Selesai"), "2026-11-22");
  await user.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal padat", "2026-11-20", "2026-11-22");
});
```

## Risiko

- BPMN tidak menjelaskan apakah tugas LV-025 (Konfirmasi kontak darurat) harus diselesaikan sebelum status cuti menjadi APPROVED atau jika kontak darurat wajib diisi sebelum atau sesudah keputusan atasan.
- BPMN tidak menetapkan apakah tanggal usulan LV-026 (Usulkan tanggal lain) akan membuat permohonan cuti baru secara otomatis atau hanya dicatat sebagai data referensi dalam penolakan.
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum cuti dapat dianggap selesai/berlaku, atau dapat diisi kapan saja setelah disetujui?
- Apakah ada format validasi nomor telepon khusus (misalnya E.164 atau regex tertentu) yang diwajibkan untuk kontak darurat LV-025 selain string tidak kosong?
- Ketika atasan mengusulkan tanggal baru pada LV-026, apakah pengajuan otomatis berubah menjadi draf baru untuk karyawan, atau hanya tercatat sebagai catatan rekomendasi pada status REJECTED?
- BPMN tidak menspesifikasikan format baku nomor telepon pada LV-025 selain string tidak kosong; validasi nomor telepon di sisi klien disesuaikan sebatas string required.
- BPMN tidak menjelaskan apakah usulan tanggal lain di LV-026 secara otomatis membuat entitas pengajuan cuti baru atau hanya sebagai usulan tertulis pada permohonan yang ditolak.
- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti dianggap final, atau apakah alur proses mengizinkan pengisian kontak kapan saja setelah persetujuan?
