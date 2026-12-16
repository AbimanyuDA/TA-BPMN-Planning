# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_rejection_followups.up.sql

Buat migrasi skema tabel untuk penjadwalan pembicaraan dan tanggapan penolakan

Menambahkan tabel `leave_followups` (atau kolom pada tabel terkait) untuk menampung data pembicaraan yang dijadwalkan oleh atasan (LV-029) dengan batas maksimal 7 hari setelah penolakan, serta tanggapan penolakan dari karyawan (LV-031) maksimal 500 karakter. Tabel ini memiliki relasi foreign key ke `leave_requests(id)` dan `employees(id)` serta pencatatan audit waktu.

- Migrasi 000003_rejection_followups.up.sql dapat dijalankan tanpa error di PostgreSQL.
- Tabel leave_followups terbentuk dengan constraint UNIQUE pada request_id dan CHECK char_length maksimal 500 untuk response_text.

```sql
CREATE TABLE leave_followups (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    meeting_date DATE,
    meeting_scheduled_by TEXT REFERENCES employees(id),
    meeting_scheduled_at TIMESTAMPTZ,
    response_text TEXT CHECK (response_text IS NULL OR char_length(response_text) BETWEEN 1 AND 500),
    responded_by TEXT REFERENCES employees(id),
    responded_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_leave_followup_request UNIQUE (request_id)
);

CREATE INDEX leave_followups_request_idx ON leave_followups (request_id);
```

## S2 [db] CREATE backend/migrations/000003_rejection_followups.down.sql

Buat migrasi rollback untuk penghapusan tabel tindak lanjut penolakan

Membuat skrip rollback SQL untuk mendrop tabel `leave_followups` yang dibuat pada file migrasi 000003_rejection_followups.up.sql.

- Skrip migrasi rollback berhasil mendrop tabel leave_followups secara bersih.

```sql
DROP TABLE IF EXISTS leave_followups;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Tambahkan method penyimpanan dan pembacaan follow-up penolakan pada Store PostgreSQL

Menambahkan fungsi pada `Store` untuk mencatat penjadwalan pembicaraan (`ScheduleMeeting`) dan tanggapan karyawan (`SubmitRejectionResponse`) serta memperbarui query detail atau menambahkan query untuk memuat detail follow-up bersama dengan pencatatan event ke `leave_events`.

- Fungsi SaveMeetingSchedule dan SaveRejectionResponse berhasil menyimpan ke leave_followups dan menyisipkan baris di leave_events dalam satu transaksi.
- Query eksekusi gagal jika terjadi pelanggaran constraint database.

```go
func (s Store) SaveMeetingSchedule(ctx context.Context, reqID string, managerID string, meetingDate time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
			INSERT INTO leave_followups (request_id, meeting_date, meeting_scheduled_by, meeting_scheduled_at)
			VALUES ($1::uuid, $2, $3, NOW())
			ON CONFLICT (request_id) DO UPDATE 
			SET meeting_date = EXCLUDED.meeting_date, meeting_scheduled_by = EXCLUDED.meeting_scheduled_by, meeting_scheduled_at = NOW()`, 
			reqID, meetingDate, managerID)
		if err != nil {
			return err
		}
		return event(ctx, tx, reqID, managerID, trace, "MEETING_SCHEDULED", nil)
	})
}

func (s Store) SaveRejectionResponse(ctx context.Context, reqID string, empID string, response string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
			INSERT INTO leave_followups (request_id, response_text, responded_by, responded_at)
			VALUES ($1::uuid, $2, $3, NOW())
			ON CONFLICT (request_id) DO UPDATE 
			SET response_text = EXCLUDED.response_text, responded_by = EXCLUDED.responded_by, responded_at = NOW()`, 
			reqID, response, empID)
		if err != nil {
			return err
		}
		return event(ctx, tx, reqID, empID, trace, "RESPONSE_SUBMITTED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · domain

Tambahkan konstanta trace, batas aturan, dan validasi domain untuk tindak lanjut penolakan

Tambahkan konstanta trace `TraceScheduleMeeting = "LV-029"` dan `TraceRespond = "LV-031"`. Tambahkan error domain `ErrMeetingTooLate`, `ErrResponseTooLong`, `ErrResponseEmpty`, `ErrNotRejected`. Tambahkan fungsi validasi domain untuk verifikasi penjadwalan pembicaraan (hanya untuk pengajuan dengan status REJECTED, oleh atasan/manager, dan tanggal pembicaraan maksimal 7 hari setelah penolakan) serta tanggapan karyawan (hanya untuk pengajuan REJECTED, oleh karyawan pemilik pengajuan, tidak boleh kosong, dan maksimal 500 karakter).

- Penjadwalan pembicaraan pada pengajuan yang tidak berstatus REJECTED mengembalikan ErrNotRejected.
- Penjadwalan oleh non-manager mengembalikan ErrForbidden.
- Penjadwalan pertemuan lebih dari 7 hari setelah tanggal penolakan (ReviewedAt) mengembalikan ErrMeetingTooLate.
- Tanggapan penolakan oleh pengguna selain pemilik pengajuan mengembalikan ErrForbidden.
- Tanggapan penolakan kosong mengembalikan ErrResponseEmpty dan yang lebih dari 500 karakter mengembalikan ErrResponseTooLong.

```go
const (
	TraceScheduleMeeting = "LV-029"
	TraceRespond         = "LV-031"
	MaxResponseLength    = 500
	MaxMeetingDays       = 7
)

var (
	ErrNotRejected     = errors.New("leave request is not rejected")
	ErrMeetingTooLate  = errors.New("meeting must be scheduled within 7 days of rejection")
	ErrResponseEmpty   = errors.New("response text cannot be empty")
	ErrResponseTooLong = errors.New("response text cannot exceed 500 characters")
)

func ValidateMeetingSchedule(req LeaveRequest, actor Employee, meetingDate time.Time) error {
	if actor.Role != RoleManager {
		return ErrForbidden
	}
	if req.Status != StatusRejected {
		return ErrNotRejected
	}
	if req.ReviewedAt == nil || meetingDate.Before(*req.ReviewedAt) || meetingDate.After(req.ReviewedAt.AddDate(0, 0, MaxMeetingDays)) {
		return ErrMeetingTooLate
	}
	return nil
}

func ValidateRejectionResponse(req LeaveRequest, actor Employee, text string) (string, error) {
	if actor.ID != req.EmployeeID {
		return "", ErrForbidden
	}
	if req.Status != StatusRejected {
		return "", ErrNotRejected
	}
	text = strings.TrimSpace(text)
	if text == "" {
		return "", ErrResponseEmpty
	}
	if len([]rune(text)) > MaxResponseLength {
		return "", ErrResponseTooLong
	}
	return text, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method ScheduleMeeting dan SubmitResponse pada Service

Definisikan tipe input `ScheduleMeetingInput` (berisi field `MeetingDate string`) dan `SubmitResponseInput` (berisi field `Response string`). Perbarui interface `Store` di application layer agar memuat `SaveMeetingSchedule(ctx, reqID, managerID, meetingDate, trace)` dan `SaveRejectionResponse(ctx, reqID, empID, response, trace)`. Implementasikan fungsi `ScheduleMeeting` dan `SubmitResponse` pada `Service` yang memvalidasi otorisasi aktor dan aturan domain sebelum memanggil store terkait.

- Service.ScheduleMeeting berhasil menyimpan tanggal pembicaraan dan event LV-029 ketika divalidasi dengan benar.
- Service.SubmitResponse berhasil menyimpan teks tanggapan penolakan dan event LV-031 ketika teks memenuhi syarat batas 500 karakter.
- Mengembalikan error validasi domain yang sesuai ketika tanggal atau teks tidak valid.

```go
type ScheduleMeetingInput struct {
	MeetingDate string `json:"meeting_date"`
}

type SubmitResponseInput struct {
	Response string `json:"response"`
}

func (s Service) ScheduleMeeting(ctx context.Context, actorID string, reqID string, in ScheduleMeetingInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Get(ctx, reqID)
	if err != nil {
		return err
	}
	mDate, err := time.Parse(time.DateOnly, in.MeetingDate)
	if err != nil {
		return ErrBadDate
	}
	if err := domain.ValidateMeetingSchedule(req, actor, mDate); err != nil {
		return err
	}
	return s.Store.SaveMeetingSchedule(ctx, reqID, actor.ID, mDate, domain.TraceScheduleMeeting)
}

func (s Service) SubmitResponse(ctx context.Context, actorID string, reqID string, in SubmitResponseInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Get(ctx, reqID)
	if err != nil {
		return err
	}
	cleanText, err := domain.ValidateRejectionResponse(req, actor, in.Response)
	if err != nil {
		return err
	}
	return s.Store.SaveRejectionResponse(ctx, reqID, actor.ID, cleanText, domain.TraceRespond)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan route HTTP dan buat handler untuk schedule-meeting dan respond

Tambahkan route `POST /api/v1/leave-requests/{id}/schedule-meeting` (LV-029) dan `POST /api/v1/leave-requests/{id}/respond` (LV-031) pada method `Register`. Buat method `scheduleMeeting` dan `respondRejection` pada `Handler` yang membaca id dari path parameter `r.PathValue("id")`, men-decode payload, memanggil usecase `Service`, dan memetakan error domain baru (`ErrMeetingTooLate`, `ErrResponseTooLong`, `ErrResponseEmpty`, `ErrNotRejected`) pada tabel mapping error `failures`.

- Endpoint POST /api/v1/leave-requests/{id}/schedule-meeting merespons status 200 saat penjadwalan berhasil dan status 400/403/422 sesuai domain error.
- Endpoint POST /api/v1/leave-requests/{id}/respond merespons status 200 saat tanggapan penolakan berhasil disimpan.
- Input yang melebihi 500 karakter atau tanggal di luar 7 hari menghasilkan problem response yang sesuai standar handler.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-meeting", h.scheduleMeeting) // LV-029
mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond", h.respondRejection)         // LV-031

func (h Handler) scheduleMeeting(w http.ResponseWriter, r *http.Request) {
	reqID := r.PathValue("id")
	var in application.ScheduleMeetingInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ScheduleMeeting(r.Context(), actor(r), reqID, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Pertemuan berhasil dijadwalkan."})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	reqID := r.PathValue("id")
	var in application.SubmitResponseInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.SubmitResponse(r.Context(), actor(r), reqID, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Tanggapan berhasil dikirim."})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · api

Tambahkan fungsi client API scheduleMeeting dan submitRejectionResponse

Tambahkan fungsi `scheduleMeeting(id: string, meetingDate: string): Promise<void>` dan `submitRejectionResponse(id: string, response: string): Promise<void>` pada pustaka HTTP client frontend `frontend/lib/api.ts`. Fungsi mengirimkan request POST dengan menyertakan header aktor `X-Actor-Id` dan JSON payload ke masing-masing endpoint backend yang baru.

- Fungsi scheduleMeeting melakukan POST ke /api/v1/leave-requests/{id}/schedule-meeting dengan payload { meeting_date }.
- Fungsi submitRejectionResponse melakukan POST ke /api/v1/leave-requests/{id}/respond dengan payload { response }.
- Keduanya melempar Error jika respons status HTTP tidak OK.

```ts
export async function scheduleMeeting(id: string, meetingDate: string, actorId: string): Promise<void> {
  const res = await fetch(`/api/v1/leave-requests/${id}/schedule-meeting`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Actor-Id': actorId },
    body: JSON.stringify({ meeting_date: meetingDate }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.message || 'Gagal menjadwalkan pembicaraan');
  }
}

export async function submitRejectionResponse(id: string, response: string, actorId: string): Promise<void> {
  const res = await fetch(`/api/v1/leave-requests/${id}/respond`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Actor-Id': actorId },
    body: JSON.stringify({ response }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.message || 'Gagal mengirim tanggapan penolakan');
  }
}
```

## S8 [ui] CREATE frontend/features/leave/leave-followup-modal.tsx · LeaveFollowupModal

Buat komponen modal dialog untuk tindak lanjut penolakan cuti (LV-029 & LV-031)

Buat komponen `LeaveFollowupModal` untuk menangani user task tindak lanjut penolakan: penjadwalan pembicaraan oleh atasan (LV-029) dan pengiriman tanggapan oleh karyawan (LV-031). Modal menerima prop `request: LeaveRequest`, `actorRole: string`, `actorId: string`, `isOpen: boolean`, `onClose: () => void`, dan `onSuccess: () => void`. Jika aktor adalah atasan (`manager`), tampilkan input tanggal pertemuan dengan validasi client-side tidak boleh lebih dari 7 hari dari tanggal penolakan (`reviewedAt`). Jika aktor adalah karyawan (`employee`), tampilkan textarea tanggapan maksimal 500 karakter dengan penghitung sisa karakter. Panggil `scheduleMeeting` atau `submitRejectionResponse` dari `@/lib/api` saat submit.

- Modal menampilkan form pemilihan tanggal jika aktor adalah manager (LV-029).
- Modal menampilkan textarea hingga maksimal 500 karakter dengan validasi input jika aktor adalah employee (LV-031).
- Menampilkan pesan kesalahan jika API gagal atau input tidak valid.
- Menutup modal dan memicu callback onSuccess setelah data berhasil disimpan.

```tsx
import { useState, type FormEvent } from "react";
import { type LeaveRequest, scheduleMeeting, submitRejectionResponse } from "@/lib/api";

interface LeaveFollowupModalProps {
  request: LeaveRequest;
  actorRole: "manager" | "employee";
  actorId: string;
  onClose: () => void;
  onSuccess: () => void;
}

export function LeaveFollowupModal({ request, actorRole, actorId, onClose, onSuccess }: LeaveFollowupModalProps) {
  const [meetingDate, setMeetingDate] = useState("");
  const [response, setResponse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (actorRole === "manager") {
        await scheduleMeeting(request.id, meetingDate, actorId);
      } else {
        if (!response.trim()) throw new Error("Tanggapan tidak boleh kosong");
        await submitRejectionResponse(request.id, response.trim(), actorId);
      }
      onSuccess();
      onClose();
    } catch (err: any) {
      setError(err.message || "Gagal memproses aksi.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true">
      <div className="leave-card leave-modal">
        <h3>{actorRole === "manager" ? "Jadwalkan Pembicaraan" : "Tanggapi Penolakan"}</h3>
        <form onSubmit={submit} className="leave-form">
          {actorRole === "manager" ? (
            <label>
              Tanggal Pembicaraan (maks. 7 hari dari penolakan)
              <input type="date" required value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
            </label>
          ) : (
            <label>
              Tanggapan (maks. 500 karakter)
              <textarea rows={4} maxLength={500} required value={response} onChange={(e) => setResponse(e.target.value)} />
              <small className="leave-muted">{500 - response.length} karakter tersisa</small>
            </label>
          )}
          {error && <p className="leave-error">{error}</p>}
          <div className="leave-modal__actions">
            <button type="button" className="leave-button leave-button--secondary" onClick={onClose} disabled={busy}>Batal</button>
            <button type="submit" className="leave-button" disabled={busy}>{busy ? "Menyimpan..." : "Kirim"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tambahkan kolom aksi tindak lanjut penolakan pada tabel daftar pengajuan cuti

Perbarui komponen `LeaveList` agar menerima prop `actorRole: string`, `actorId: string`, dan `onUpdated?: () => void`. Tambahkan kolom 'Aksi' pada header dan baris tabel jika pengajuan berstatus 'REJECTED'. Berikan tombol untuk membuka modal tindak lanjut: jika aktor adalah atasan (`manager`), tampilkan tombol 'Jadwalkan Pembicaraan' (LV-029); jika aktor adalah pemilik pengajuan (`employee`), tampilkan tombol 'Tanggapi' (LV-031). Kelola state modal yang dibuka saat tombol diklik.

- Kolom aksi muncul pada baris pengajuan cuti yang memiliki status REJECTED.
- Tombol aksi berlabel 'Jadwalkan' untuk manajer dan 'Tanggapi' untuk karyawan.
- Mengklik tombol membuka modal tindak lanjut dengan request yang sesuai.

```tsx
// In LeaveList component:
import { useState } from "react";
import { LeaveFollowupModal } from "./leave-followup-modal";

interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorRole?: "manager" | "employee";
  actorId?: string;
  onUpdated?: () => void;
}

// Inside LeaveList table row render:
const [activeRequest, setActiveRequest] = useState<LeaveRequest | null>(null);

// ... in thead: <th scope="col">Aksi</th>
// ... in tbody tr td:
<td>
  {r.status === "REJECTED" && actorRole && (
    <button
      type="button"
      className="leave-button leave-button--small"
      onClick={() => setActiveRequest(r)}
    >
      {actorRole === "manager" ? "Jadwalkan" : "Tanggapi"}
    </button>
  )}
</td>

{activeRequest && actorRole && actorId && (
  <LeaveFollowupModal
    request={activeRequest}
    actorRole={actorRole}
    actorId={actorId}
    onClose={() => setActiveRequest(null)}
    onSuccess={() => { setActiveRequest(null); onUpdated?.(); }}
  />
)}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Operkan role dan aksi reload ke LeaveList dari LeaveWorkspace

Perbarui pemanggilan `LeaveList` di `LeaveWorkspace` agar meneruskan prop `actorRole={manager ? 'manager' : 'employee'}`, `actorId={actor.id}`, dan `onUpdated={reload}` sehingga aksi penjadwalan pembicaraan dan penulisan tanggapan dapat memperbarui data pada workspace setelah submit.

- LeaveList menerima `actorRole`, `actorId`, dan `onUpdated` yang valid.
- Setelah atasan menjadwalkan pembicaraan atau karyawan menanggapi penolakan, daftar permintaan cuti direfresh secara otomatis.

```tsx
// In LeaveWorkspace inside return:
<LeaveList
  title={manager ? "Semua permintaan" : "Permintaan saya"}
  requests={requests}
  showEmployee={manager}
  actorRole={manager ? "manager" : "employee"}
  actorId={actor.id}
  onUpdated={reload}
/>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk modal tindak lanjut dan tombol ukuran kecil

Tambahkan aturan CSS pada `leave.css` untuk kelas `.leave-modal-backdrop`, `.leave-modal`, `.leave-modal__actions`, `.leave-button--secondary`, dan `.leave-button--small`. Pastikan modal memiliki backdrop transparan gelap, terpusat, dengan padding dan radius yang konsisten dengan tema desain Simple Cuti.

- Modal dialog tampil di tengah layar dengan backdrop gelap yang memblokir interaksi di belakangnya.
- Tombol kecil pada baris tabel tampil proporsional tanpa merusak layout tabel pengajuan cuti.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
  padding: var(--space);
}

.leave-modal {
  width: 100%;
  max-width: 480px;
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.15);
}

.leave-modal__actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 16px;
}

.leave-button--secondary {
  background: var(--color-page);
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

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestValidateMeetingSchedule

Tambahkan unit test domain untuk validasi penjadwalan pembicaraan dan tanggapan penolakan

Menambahkan pengujian unit di paket domain untuk fungsi `ValidateMeetingSchedule` dan `ValidateRejectionResponse`. Kasus uji meliputi penjadwalan pembicaraan oleh non-manajer (harus gagal ErrForbidden), status bukan REJECTED (ErrNotRejected), tanggal melebihi 7 hari setelah penolakan (ErrMeetingTooLate), dan tanggal valid. Untuk tanggapan penolakan, uji aktor bukan pemilik (ErrForbidden), status bukan REJECTED (ErrNotRejected), teks kosong (ErrResponseEmpty), teks melebihi 500 karakter (ErrResponseTooLong), serta teks valid yang di-trim.

- go test ./backend/internal/leave/domain/... lolos pengujian tanpa kegagalan.
- Kasus error batas 7 hari (ErrMeetingTooLate) dan batas 500 karakter (ErrResponseTooLong) teruji secara tepat.

```go
func TestValidateMeetingSchedule(t *testing.T) {
	reviewed := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	req := LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusRejected, ReviewedAt: &reviewed}
	if err := ValidateMeetingSchedule(req, rina, reviewed.AddDate(0, 0, 1)); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := ValidateMeetingSchedule(req, budi, reviewed.AddDate(0, 0, 8)); !errors.Is(err, ErrMeetingTooLate) {
		t.Fatalf("want ErrMeetingTooLate, got %v", err)
	}
	if err := ValidateMeetingSchedule(req, budi, reviewed.AddDate(0, 0, 5)); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestValidateRejectionResponse(t *testing.T) {
	reviewed := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	req := LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusRejected, ReviewedAt: &reviewed}
	if _, err := ValidateRejectionResponse(req, budi, "Halo"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if _, err := ValidateRejectionResponse(req, rina, "  "); !errors.Is(err, ErrResponseEmpty) {
		t.Fatalf("want ErrResponseEmpty, got %v", err)
	}
	long := strings.Repeat("a", MaxResponseLength+1)
	if _, err := ValidateRejectionResponse(req, rina, long); !errors.Is(err, ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui test double Store leavetest dengan implementasi method follow-up penolakan

Menambahkan method `SaveMeetingSchedule` dan `SaveRejectionResponse` pada in-memory mock `Store` di `backend/internal/leave/leavetest/store.go` untuk memenuhi interface `Store` dari application layer. Menyimpan entri event ke dalam `s.Log` dengan trace masing-masing (`LV-029` dan `LV-031`).

- leavetest.Store mengimplementasikan method SaveMeetingSchedule dan SaveRejectionResponse.
- Event dengan trace LV-029 dan LV-031 tersimpan pada slice s.Log saat dipanggil.

```go
func (s *Store) SaveMeetingSchedule(_ context.Context, reqID string, managerID string, meetingDate time.Time, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	s.Log = append(s.Log, Event{RequestID: reqID, Trace: trace})
	return nil
}

func (s *Store) SaveRejectionResponse(_ context.Context, reqID string, empID string, response string, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	s.Log = append(s.Log, Event{RequestID: reqID, Trace: trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestScheduleMeetingAndSubmitResponseTraces

Tambahkan pengujian usecase Service untuk ScheduleMeeting dan SubmitResponse

Menambahkan test case di `service_test.go` yang memastikan method `ScheduleMeeting` menyimpan log event dengan trace `domain.TraceScheduleMeeting` ("LV-029") dan `SubmitResponse` menyimpan log event dengan trace `domain.TraceRespond` ("LV-031"). Pastikan juga penolakan input tanggal tidak valid me-return `ErrBadDate`.

- go test ./backend/internal/leave/application/... berjalan sukses tanpa error.
- Event LV-029 dan LV-031 tercatat pada store.Log setelah pemanggilan fungsi masing-masing.

```go
func TestScheduleMeetingAndSubmitResponseTraces(t *testing.T) {
	store := leavetest.NewStore()
	reviewed := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, ReviewedAt: &reviewed,
	}
	svc := service(store)

	err := svc.ScheduleMeeting(context.Background(), "e-budi", "r1", ScheduleMeetingInput{MeetingDate: "2026-11-15"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	err = svc.SubmitResponse(context.Background(), "e-rina", "r1", SubmitResponseInput{Response: "Mengerti, terima kasih."})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 2 || store.Log[0].Trace != domain.TraceScheduleMeeting || store.Log[1].Trace != domain.TraceRespond {
		t.Fatalf("unexpected trace log: %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestScheduleMeetingAndRespondEndpoints

Tambahkan pengujian HTTP handler endpoint schedule-meeting dan respond

Menambahkan test case pada `handler_test.go` untuk menguji endpoint `POST /api/v1/leave-requests/{id}/schedule-meeting` dan `POST /api/v1/leave-requests/{id}/respond`. Verifikasi bahwa status HTTP 200 OK dikembalikan saat request valid, dan error domain dipetakan ke status HTTP yang sesuai (422 Unprocessable Entity atau 403 Forbidden).

- go test ./backend/internal/leave/adapter/http/... berhasil dieksekusi tanpa error.
- Endpoint mengembalikan HTTP 200 untuk payload yang valid.

```go
func TestScheduleMeetingAndRespondEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	reviewed := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, ReviewedAt: &reviewed,
	}
	h := server(store)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/schedule-meeting", "e-budi", `{"meeting_date":"2026-11-15"}`)
	if code != http.StatusOK {
		t.Fatalf("schedule meeting: want 200, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/respond", "e-rina", `{"response":"Baik, saya terima."}`)
	if code != http.StatusOK {
		t.Fatalf("respond: want 200, got %d", code)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-followup-modal.test.tsx

Buat unit test komponen LeaveFollowupModal

Membuat file tes Vitest baru `leave-followup-modal.test.tsx` untuk menguji fungsionalitas `LeaveFollowupModal`. Tes mencakup: mode manager merender input tanggal dan memanggil `scheduleMeeting` dari `@/lib/api`; mode employee merender textarea tanggapan dan memanggil `submitRejectionResponse` dari `@/lib/api`; serta validasi field kosong pada tanggapan karyawan.

- npm test atau vitest run frontend/features/leave/leave-followup-modal.test.tsx lolos pengujian.
- Pemanggilan API scheduleMeeting dan submitRejectionResponse terverifikasi dengan parameter yang tepat.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveFollowupModal } from "./leave-followup-modal";

const rejectedReq = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  status: "REJECTED" as const,
  reviewedAt: "2026-11-10T10:00:00Z",
} as any;

afterEach(() => vi.restoreAllMocks());

describe("LeaveFollowupModal", () => {
  it("calls scheduleMeeting when manager submits a date", async () => {
    const mockSchedule = vi.spyOn(api, "scheduleMeeting").mockResolvedValue();
    const onSuccess = vi.fn();
    render(<LeaveFollowupModal request={rejectedReq} actorRole="manager" actorId="e-budi" onClose={vi.fn()} onSuccess={onSuccess} />);
    await userEvent.type(screen.getByLabelText(/Tanggal Pembicaraan/i), "2026-11-15");
    await userEvent.click(screen.getByRole("button", { name: /Jadwalkan|Simpan/i }));
    expect(mockSchedule).toHaveBeenCalledWith("r1", "2026-11-15", "e-budi");
    expect(onSuccess).toHaveBeenCalled();
  });

  it("calls submitRejectionResponse when employee submits response", async () => {
    const mockSubmit = vi.spyOn(api, "submitRejectionResponse").mockResolvedValue();
    render(<LeaveFollowupModal request={rejectedReq} actorRole="employee" actorId="e-rina" onClose={vi.fn()} onSuccess={vi.fn()} />);
    await userEvent.type(screen.getByLabelText(/Tanggapan/i), "Catatan saya");
    await userEvent.click(screen.getByRole("button", { name: /Kirim|Tanggapi/i }));
    expect(mockSubmit).toHaveBeenCalledWith("r1", "Catatan saya", "e-rina");
  });
});
```

## Risiko

- Apakah kedua cabang paralel (LV-029 dan LV-031) wajib selesai keduanya sebelum status pengajuan cuti dianggap selesai di LV-007, ataukah salah satu dapat bersifat opsional?
- BPMN mendefinisikan parallel gateway (GW-LV-LANJUTAN-SPLIT dan GW-LV-LANJUTAN-JOIN) setelah penolakan cuti. Perlu konfirmasi apakah karyawan diwajibkan memberikan tanggapan dan apakah atasan diwajibkan menjadwalkan pembicaraan sebelum proses dianggap selesai (join selesai), atau kedua aktivitas tersebut bersifat opsional/independen.
- BPMN tidak menentukan apakah satu pengajuan yang ditolak dapat dijadwalkan ulang atau ditanggapi berulang kali, ataukah dibatasi hanya satu kali pengisian.
- Apakah penjadwalan pembicaraan oleh atasan dan pengiriman tanggapan oleh karyawan harus diselesaikan keduanya (join) sebelum pengajuan cuti resmi selesai, atau dapat berjalan secara independen tanpa saling menunggu?
- Apakah tanggal pembicaraan boleh dijadwalkan pada hari libur atau akhir pekan dalam batas 7 hari tersebut?
