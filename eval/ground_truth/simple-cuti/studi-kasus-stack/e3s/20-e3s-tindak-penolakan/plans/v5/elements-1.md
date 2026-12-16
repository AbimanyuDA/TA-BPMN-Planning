# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_rejection_follow_up.up.sql

Buat migrasi skema untuk jadwal pembicaraan dan tanggapan penolakan

Menambahkan kolom meeting_date dan employee_response ke tabel leave_requests untuk mengakomodasi data dari tugas LV-029 ('Jadwalkan pembicaraan') dan LV-031 ('Tanggapi penolakan'). Kolom employee_response dibatasi maksimal 500 karakter sesuai catatan BPMN. Status yang mungkin dicatat tetap kompatibel.

- Migrasi 000003_rejection_follow_up.up.sql berhasil dijalankan pada skema basis data.
- Kolom meeting_date dan employee_response tersedia pada tabel leave_requests.
- Constraint check_employee_response_length menolak string dengan panjang lebih dari 500 karakter.

```sql
ALTER TABLE leave_requests
    ADD COLUMN meeting_date TIMESTAMPTZ,
    ADD COLUMN employee_response TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_employee_response_length CHECK (char_length(employee_response) <= 500);
```

## S2 [db] CREATE backend/migrations/000003_rejection_follow_up.down.sql

Buat migrasi rollback untuk jadwal pembicaraan dan tanggapan penolakan

Menghapus kolom meeting_date, employee_response, dan constraint terkait dari tabel leave_requests saat migrasi di-rollback.

- Migrasi 000003_rejection_follow_up.down.sql berhasil dijalankan dan menghapus kolom yang baru ditambahkan tanpa error.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_employee_response_length,
    DROP COLUMN IF EXISTS employee_response,
    DROP COLUMN IF EXISTS meeting_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi store untuk mendukung follow-up penolakan

Perbarui konstanta selectRequest serta method pembacaan dan pembaruan pada Store (seperti ScheduleMeeting dan RespondRejection) agar menyertakan kolom meeting_date dan employee_response serta mencatat histori event melalui fungsi event.

- selectRequest memuat meeting_date dan employee_response.
- Store dapat menyimpan meeting_date untuk LV-029 dan employee_response untuk LV-031.
- Audit trail tercatat pada tabel leave_events saat operasi pembaruan dipanggil.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.meeting_date, r.employee_response
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) ScheduleMeeting(ctx context.Context, id string, meetingDate time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `UPDATE leave_requests SET meeting_date = $1 WHERE id = $2`, meetingDate, id)
		if err != nil {
			return err
		}
		return event(ctx, tx, id, "manager", trace, "MEETING_SCHEDULED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain LeaveRequest, konstanta trace, dan aturan bisnis jadwal/tanggapan

Tambahkan kolom MeetingDate (*time.Time) dan EmployeeResponse (string) pada struct LeaveRequest. Definisikan trace konstanta TraceScheduleMeeting = "LV-029" dan TraceRespondRejection = "LV-031". Tambahkan validasi domain untuk penjadwalan rapat: hanya manager yang dapat menjadwalkan, permintaan harus berstatus REJECTED, dan tanggal pembicaraan maksimal 7 hari setelah penolakan (decided_at). Tambahkan validasi tanggapan penolakan: hanya karyawan pemilik permintaan yang dapat menanggapi, permintaan harus berstatus REJECTED, dan teks tanggapan tidak boleh melebihi 500 karakter.

- LeaveRequest memiliki field MeetingDate dan EmployeeResponse.
- Trace konstanta TraceScheduleMeeting ("LV-029") dan TraceRespondRejection ("LV-031") terdefinisi.
- Validasi menolak penjadwalan jika status bukan REJECTED atau tanggal melewati 7 hari dari penolakan.
- Validasi menolak tanggapan jika status bukan REJECTED atau panjang karakter > 500.

```go
const (
	TraceScheduleMeeting = "LV-029"
	TraceRespondRejection = "LV-031"
)

var (
	ErrNotRejected        = errors.New("request is not rejected")
	ErrMeetingTooLate     = errors.New("meeting must be scheduled within 7 days of rejection")
	ErrResponseTooLong    = errors.New("response exceeds 500 characters")
)

type LeaveRequest struct {
	// ... existing fields ...
	MeetingDate      *time.Time
	EmployeeResponse string
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method ScheduleMeeting dan RespondRejection pada application Service

Definisikan input struct ScheduleMeetingInput { MeetingDate string } dan RespondRejectionInput { Response string }. Implementasikan method ScheduleMeeting(ctx, actorID, requestID, in) yang memvalidasi role Atasan/Manager, memastikan tanggal pertemuan diparsing (RFC3339 atau ISO format), memvalidasi batas 7 hari dari penolakan, lalu memanggil s.Store.ScheduleMeeting. Implementasikan method RespondRejection(ctx, actorID, requestID, in) yang memverifikasi bahwa actor adalah karyawan pemilik permohonan, memvalidasi panjang tanggapan <= 500 karakter, lalu memanggil s.Store.RespondRejection.

- ScheduleMeeting menolak aktor non-manager atau waktu pembicaraan lebih dari 7 hari setelah penolakan.
- RespondRejection menolak aktor selain karyawan pengaju atau tanggapan lebih dari 500 karakter.
- Kedua method memanggil fungsi store dengan trace LV-029 dan LV-031.

```go
type ScheduleMeetingInput struct {
	MeetingDate string `json:"meeting_date"`
}

type RespondRejectionInput struct {
	Response string `json:"response"`
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID, id string, in ScheduleMeetingInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	meetingDate, err := time.Parse(time.RFC3339, in.MeetingDate)
	if err != nil { return ErrBadDate }
	req, err := s.Store.Get(ctx, id)
	if err != nil { return err }
	if req.Status != domain.StatusRejected { return domain.ErrNotRejected }
	if meetingDate.After(req.DecidedAt.Add(7 * 24 * time.Hour)) {
		return domain.ErrMeetingTooLate
	}
	return s.Store.ScheduleMeeting(ctx, id, meetingDate, domain.TraceScheduleMeeting)
}

func (s Service) RespondRejection(ctx context.Context, actorID, id string, in RespondRejectionInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Get(ctx, id)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	if req.Status != domain.StatusRejected { return domain.ErrNotRejected }
	if len([]rune(in.Response)) > 500 { return domain.ErrResponseTooLong }
	return s.Store.RespondRejection(ctx, id, in.Response, domain.TraceRespondRejection)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk penjadwalan pembicaraan dan tanggapan penolakan

Tambahkan mapping route pada mux: POST /api/v1/leave-requests/{id}/schedule-meeting ke method h.scheduleMeeting dan POST /api/v1/leave-requests/{id}/respond-rejection ke method h.respondRejection. Buat method handler masing-masing yang memanfaatkan fungsi decode, mengambil actor header, memanggil Service, serta menangani failure mapping ke respons HTTP yang sesuai.

- Endpoint POST /api/v1/leave-requests/{id}/schedule-meeting dan POST /api/v1/leave-requests/{id}/respond-rejection terdaftar.
- Mengembalikan status HTTP 200 OK saat berhasil.
- Mengembalikan status HTTP 400 Bad Request jika validasi gagal (misal tanggal pembicaraan lewat 7 hari atau respons > 500 karakter).

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-meeting", h.scheduleMeeting) // LV-029
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond-rejection", h.respondRejection) // LV-031
}

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	var in application.ScheduleMeetingInput
	if !decode(w, r, &in) { return }
	err := h.Service.ScheduleMeeting(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	var in application.RespondRejectionInput
	if !decode(w, r, &in) { return }
	err := h.Service.RespondRejection(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · api

Tambahkan method pemanggilan API scheduleMeeting dan respondRejection

Perbarui modul API client frontend untuk mengekspor fungsi `scheduleMeeting(id: string, meetingDate: string, actorId: string)` dan `respondRejection(id: string, response: string, actorId: string)` yang mengirim HTTP request POST ke endpoint yang sesuai dengan payload JSON.

- Fungsi scheduleMeeting melakukan POST ke endpoint /api/v1/leave-requests/${id}/schedule-meeting.
- Fungsi respondRejection melakukan POST ke endpoint /api/v1/leave-requests/${id}/respond-rejection.
- Header X-Actor-Id terkirim dengan benar pada request.

```typescript
export async function scheduleMeeting(id: string, meetingDate: string, actorId: string): Promise<void> {
  const res = await fetch(`/api/v1/leave-requests/${id}/schedule-meeting`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Actor-Id': actorId },
    body: JSON.stringify({ meeting_date: meetingDate }),
  });
  if (!res.ok) throw await res.json();
}

export async function respondRejection(id: string, response: string, actorId: string): Promise<void> {
  const res = await fetch(`/api/v1/leave-requests/${id}/respond-rejection`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Actor-Id': actorId },
    body: JSON.stringify({ response }),
  });
  if (!res.ok) throw await res.json();
}
```

## S8 [ui] CREATE frontend/features/leave/leave-follow-up-modal.tsx · LeaveFollowUpModal

Buat komponen modal atau form follow-up untuk penjadwalan pembicaraan dan tanggapan penolakan

Menyediakan form interaktif untuk menjalankan LV-029 ('Jadwalkan pembicaraan') bagi Atasan (Manager) dan LV-031 ('Tanggapi penolakan') bagi Karyawan pada permintaan berstatus REJECTED. Untuk Atasan: input datetime-local atau date untuk meetingDate, dengan validasi maksimal 7 hari setelah penolakan (decidedAt). Untuk Karyawan: textarea untuk tanggapan penolakan dengan batas panjang maksimal 500 karakter dan penghitung karakter. Memanggil fungsi scheduleMeeting atau respondRejection dari frontend/lib/api.ts dan memicu callback onSuccess/reload setelah berhasil.

- Manager dapat mengisi tanggal jadwal pembicaraan dan mengirimkannya via scheduleMeeting.
- Karyawan dapat mengisi teks tanggapan penolakan (maksimal 500 karakter) dan mengirimkannya via respondRejection.
- Menampilkan pesan galat bila API mengembalikan respons kesalahan.
- Callback onSuccess dipanggil dan modal tertutup setelah pengiriman berhasil.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { type LeaveRequest, scheduleMeeting, respondRejection } from "@/lib/api";

interface LeaveFollowUpModalProps {
  request: LeaveRequest;
  actorId: string;
  isManager: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

export function LeaveFollowUpModal({ request, actorId, isManager, onClose, onSuccess }: LeaveFollowUpModalProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [response, setResponse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (isManager) {
        await scheduleMeeting(request.id, new Date(meetingDate).toISOString(), actorId);
      } else {
        await respondRejection(request.id, response, actorId);
      }
      onSuccess();
      onClose();
    } catch (err: any) {
      setError(err?.message || "Gagal memproses permintaan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true">
      <div className="leave-card leave-modal">
        <h3>{isManager ? "Jadwalkan Pembicaraan" : "Tanggapi Penolakan"}</h3>
        <form onSubmit={handleSubmit} className="leave-form">
          {isManager ? (
            <label>
              Tanggal Pembicaraan
              <input type="datetime-local" required value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
            </label>
          ) : (
            <label>
              Tanggapan ({response.length}/500)
              <textarea required rows={4} maxLength={500} value={response} onChange={(e) => setResponse(e.target.value)} />
            </label>
          )}
          {error && <p role="alert" className="leave-error">{error}</p>}
          <div className="leave-modal-actions">
            <button type="button" className="leave-button leave-button--secondary" onClick={onClose} disabled={busy}>Batal</button>
            <button type="submit" className="leave-button" disabled={busy}>{busy ? "Menyimpan..." : "Simpan"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom jadwal pembicaraan, tanggapan, dan tombol aksi tindak lanjut pada daftar permintaan cuti

Perbarui komponen LeaveList untuk menampilkan kolom informasi tindak lanjut (Jadwal Pembicaraan dan Tanggapan Penolakan) pada tabel permintaan cuti. Tambahkan tombol aksi untuk memicu modal/form tindak lanjut (LV-029 untuk Atasan, LV-031 untuk Karyawan) ketika status permohonan adalah REJECTED. Menerima props actorId, isManager, dan onUpdated agar dapat menyegarkan data saat jadwal atau tanggapan selesai diisi.

- Kolom jadwal pembicaraan dan tanggapan karyawan ditampilkan pada tabel permohonan.
- Tombol aksi tindak lanjut muncul untuk permohonan dengan status REJECTED sesuai peran (Manager: Atur Pembicaraan, Karyawan: Beri Tanggapan).
- Klik pada tombol aksi membuka modal LeaveFollowUpModal dengan data permohonan yang sesuai.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorId?: string;
  isManager?: boolean;
  onUpdated?: () => void;
}

// Inside LeaveList component:
const [activeRequest, setActiveRequest] = useState<LeaveRequest | null>(null);

// In <thead>:
<th scope="col">Jadwal / Tanggapan</th>
<th scope="col">Aksi</th>

// In <tbody> row for each request r:
<td>
  {r.meetingDate && <p className="leave-muted">Jadwal: {new Date(r.meetingDate).toLocaleString("id-ID")}</p>}
  {r.employeeResponse && <p className="leave-muted">Tanggapan: {r.employeeResponse}</p>}
  {!r.meetingDate && !r.employeeResponse && "—"}
</td>
<td>
  {r.status === "REJECTED" && (
    <button
      type="button"
      className="leave-button leave-button--small"
      onClick={() => setActiveRequest(r)}
    >
      {isManager ? "Atur Pembicaraan" : "Beri Tanggapan"}
    </button>
  )}
</td>

// Render LeaveFollowUpModal when activeRequest is not null:
{activeRequest && actorId && (
  <LeaveFollowUpModal
    request={activeRequest}
    actorId={actorId}
    isManager={!!isManager}
    onClose={() => setActiveRequest(null)}
    onSuccess={() => { onUpdated?.(); }}
  />
)}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan prop actorId, isManager, dan callback reload ke komponen LeaveList

Perbarui pemanggilan komponen LeaveList di dalam LeaveWorkspace agar menyertakan actorId={actor.id}, isManager={manager}, dan onUpdated={reload}. Ini memungkinkan LeaveList memicu tindakan lanjutan dan menyegarkan daftar setelah atasan menjadwalkan pembicaraan atau karyawan mengirimkan tanggapan penolakan.

- LeaveList menerima props actorId, isManager, dan onUpdated dari LeaveWorkspace.
- Saat jadwal pembicaraan atau tanggapan penolakan berhasil disimpan di modal, daftar cuti memuat ulang data terbaru.

```tsx
              <LeaveList
                title={manager ? "Semua permintaan" : "Permintaan saya"}
                requests={requests}
                showEmployee={manager}
                actorId={actor.id}
                isManager={manager}
                onUpdated={reload}
              />
```

## S11 [style] MODIFY frontend/features/leave/leave.css · .leave-modal-backdrop

Tambahkan gaya CSS untuk modal dialog dan tombol aksi tindak lanjut permohonan cuti

Tambahkan aturan CSS untuk .leave-modal-backdrop, .leave-modal, .leave-modal-actions, .leave-button--small, dan .leave-button--secondary pada frontend/features/leave/leave.css agar modal dialog LV-029 dan LV-031 tampil terpusat, responsif, dan konsisten dengan tema desain yang ada.

- Modal backdrop menutup seluruh layar dengan latar belakang semi-transparan.
- Leave modal berpusat di layar dengan lebar maksimal 480px.
- Tombol sekunder dan tombol kecil memiliki ukuran padding dan warna border yang selaras dengan tema sistem.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
  padding: var(--space);
}

.leave-modal {
  max-width: 480px;
  width: 100%;
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.15);
}

.leave-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

.leave-button--secondary {
  background: transparent;
  color: var(--color-ink);
  border: 1px solid var(--color-line);
}

.leave-button--secondary:hover {
  background: var(--color-line);
}

.leave-button--small {
  padding: 4px 12px;
  font-size: 0.8125rem;
}
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan method ScheduleMeeting dan RespondRejection pada test mock Store

Implementasikan method ScheduleMeeting(ctx, id, meetingDate, trace) dan RespondRejection(ctx, id, response, trace) pada struct leavetest.Store agar dapat memperbarui field MeetingDate dan EmployeeResponse di memori serta merekam Event ke store.Log sesuai panggilan yang dieksekusi use case/handler.

- Store mock mengimplementasikan method ScheduleMeeting dan RespondRejection.
- Pemanggilan ScheduleMeeting menyimpan pointer meetingDate dan mencatat event trace 'LV-029'.
- Pemanggilan RespondRejection menyimpan string respons dan mencatat event trace 'LV-031'.

```go
func (s *Store) ScheduleMeeting(_ context.Context, id string, meetingDate time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.MeetingDate = &meetingDate
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) RespondRejection(_ context.Context, id string, response string, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.EmployeeResponse = response
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestScheduleMeetingAndRespondRejection

Tambahkan unit test untuk ScheduleMeeting dan RespondRejection di application Service

Tulis test case untuk skenario berhasil dan gagal pada service.ScheduleMeeting (sukses jika < 7 hari penolakan oleh Atasan, gagal jika bukan Atasan, bukan REJECTED, atau melebihi 7 hari) dan service.RespondRejection (sukses jika tanggapan <= 500 karakter oleh pemilik permohonan, gagal jika melebihi 500 karakter, bukan pemohon, atau bukan REJECTED).

- Jadwal pembicaraan lebih dari 7 hari setelah penolakan menghasilkan ErrMeetingTooLate.
- Jadwal pembicaraan <= 7 hari oleh manager berhasil dan mencatat event dengan trace domain.TraceScheduleMeeting.
- Tanggapan karyawan lebih dari 500 karakter menghasilkan ErrResponseTooLong.
- Tanggapan karyawan <= 500 karakter berhasil dan mencatat event dengan trace domain.TraceRespondRejection.

```go
func TestScheduleMeetingRules(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()
	decidedAt := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: decidedAt}

	err := svc.ScheduleMeeting(ctx, "e-budi", "r1", ScheduleMeetingInput{MeetingDate: decidedAt.Add(8 * 24 * time.Hour).Format(time.RFC3339)})
	if !errors.Is(err, domain.ErrMeetingTooLate) {
		t.Fatalf("want ErrMeetingTooLate, got %v", err)
	}
	err = svc.ScheduleMeeting(ctx, "e-budi", "r1", ScheduleMeetingInput{MeetingDate: decidedAt.Add(3 * 24 * time.Hour).Format(time.RFC3339)})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestRespondRejectionRules(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected}

	longResp := string(make([]rune, 501))
	err := svc.RespondRejection(ctx, "e-rina", "r1", RespondRejectionInput{Response: longResp})
	if !errors.Is(err, domain.ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
	err = svc.RespondRejection(ctx, "e-rina", "r1", RespondRejectionInput{Response: "Mengerti dan menerima."})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestScheduleMeetingAndRespondRejectionEndpoints

Tambahkan HTTP handler test untuk endpoint follow-up penolakan cuti

Tambahkan pengujian pemanggilan POST /api/v1/leave-requests/{id}/schedule-meeting dan POST /api/v1/leave-requests/{id}/respond-rejection menggunakan fungsi pembantu server dan call. Pastikan status 200 OK dan event store.Log sesuai saat data valid dikirimkan.

- POST ke /api/v1/leave-requests/{id}/schedule-meeting mengembalikan HTTP 200 OK.
- POST ke /api/v1/leave-requests/{id}/respond-rejection mengembalikan HTTP 200 OK.
- Event log pada store mencatat trace 'LV-029' dan 'LV-031'.

```go
func TestScheduleMeetingAndRespondRejection(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	decidedAt := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, DecidedAt: decidedAt}

	meetingPayload := `{"meeting_date":"2026-11-12T10:00:00Z"}`
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/schedule-meeting", "e-budi", meetingPayload)
	if code != http.StatusOK {
		t.Fatalf("schedule-meeting: expected 200, got %d", code)
	}

	respPayload := `{"response":"Saya menerima keputusan ini."}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/respond-rejection", "e-rina", respPayload)
	if code != http.StatusOK {
		t.Fatalf("respond-rejection: expected 200, got %d", code)
	}
	if len(store.Log) != 2 || store.Log[0].Trace != "LV-029" || store.Log[1].Trace != "LV-031" {
		t.Fatalf("unexpected events in store: %+v", store.Log)
	}
}
```

## S15 [test] CREATE frontend/features/leave/leave-follow-up-modal.test.tsx

Buat unit test untuk komponen LeaveFollowUpModal

Tulis unit test berbasis React Testing Library untuk LeaveFollowUpModal. Verifikasi bahwa form Atasan menampilkan input tanggal pembicaraan dan memanggil scheduleMeeting. Verifikasi bahwa form Karyawan menampilkan textarea tanggapan dengan batasan 500 karakter dan memanggil respondRejection.

- Modal untuk Atasan memanggil api.scheduleMeeting dengan tanggal yang diinput dan memanggil onSuccess.
- Modal untuk Karyawan memiliki textarea dengan maxLength 500 dan memanggil api.respondRejection.
- Error handling menampilkan pesan kesalahan jika request API gagal.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveFollowUpModal } from "./leave-follow-up-modal";

const req = { id: "r1", employeeId: "e-rina", status: "REJECTED" } as api.LeaveRequest;

afterEach(() => vi.restoreAllMocks());

describe("LeaveFollowUpModal", () => {
  it("submits meeting date for manager", async () => {
    const spy = vi.spyOn(api, "scheduleMeeting").mockResolvedValue(undefined);
    const onDone = vi.fn();
    render(<LeaveFollowUpModal request={req} actorId="e-budi" isManager={true} onClose={vi.fn()} onSuccess={onDone} />);
    
    await userEvent.type(screen.getByLabelText(/Tanggal Pembicaraan/i), "2026-11-15T10:00");
    await userEvent.click(screen.getByRole("button", { name: /Simpan/i }));
    expect(spy).toHaveBeenCalledWith("r1", expect.any(String), "e-budi");
    expect(onDone).toHaveBeenCalled();
  });

  it("submits response for employee with max 500 chars", async () => {
    const spy = vi.spyOn(api, "respondRejection").mockResolvedValue(undefined);
    render(<LeaveFollowUpModal request={req} actorId="e-rina" isManager={false} onClose={vi.fn()} onSuccess={vi.fn()} />);
    
    const textarea = screen.getByRole("textbox");
    expect(textarea).toHaveAttribute("maxLength", "500");
    await userEvent.type(textarea, "Catatan tanggapan");
    await userEvent.click(screen.getByRole("button", { name: /Kirim/i }));
    expect(spy).toHaveBeenCalledWith("r1", "Catatan tanggapan", "e-rina");
  });
});
```

## Risiko

- BPMN menyebutkan 'Tanggal pembicaraan paling lambat 7 hari setelah penolakan', namun belum dijelaskan apakah aturan 7 hari ini mengizinkan hari libur atau 7 hari kalender murni, serta apakah validasi tersebut wajib ditegakkan di level database constraint atau di level domain/usecase.
- BPMN tidak menjelaskan apa yang terjadi jika salah satu pihak (Atasan atau Karyawan) tidak menyelesaikan tugasnya atau apakah ada batas waktu penyelesaian untuk pengiriman tanggapan oleh karyawan.
- BPMN tidak mendefinisikan perubahan status spesifik setelah LV-029 dan LV-031 terpenuhi sebelum melewati GW-LV-LANJUTAN-JOIN.
- BPMN tidak menentukan apakah LV-029 (penjadwalan pembicaraan) dan LV-031 (tanggapan penolakan) harus dilakukan bersamaan atau bisa salah satu saja yang diselesaikan lebih dahulu setelah status REJECTED.
- BPMN tidak mendefinisikan apakah penolakan memerlukan kedua tugas (Jadwalkan pembicaraan dan Tanggapi penolakan) harus selesai sebelum permohonan ditutup, atau apakah keduanya opsional dan independen.
