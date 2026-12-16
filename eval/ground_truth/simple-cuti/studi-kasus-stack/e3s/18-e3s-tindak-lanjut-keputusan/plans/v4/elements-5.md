# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_alternative_dates.up.sql

Buat migrasi skema untuk kontak darurat dan tanggal usulan alternatif

Menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date pada tabel leave_requests beserta constraint validasi tanggal usulan.

- Migrasi 000003_add_emergency_contact_and_alternative_dates.up.sql dapat dijalankan tanpa error di database postgres
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di tabel leave_requests
- Constraint check_suggested_dates menolak jika suggested_end_date < suggested_start_date atau durasinya lebih dari 30 hari

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND
         suggested_end_date >= suggested_start_date AND
         (suggested_end_date - suggested_start_date + 1) BETWEEN 1 AND 30)
    );
```

## S2 [db] CREATE backend/migrations/000003_add_emergency_contact_and_alternative_dates.down.sql

Buat file rollback migrasi untuk kolom kontak darurat dan usulan tanggal

Menghapus constraint check_suggested_dates serta kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date.

- Migrasi rollback 000003_add_emergency_contact_and_alternative_dates.down.sql berhasil dijalankan dan menghapus kolom-kolom terkait dari tabel leave_requests

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan adapter query untuk kolom kontak darurat dan tanggal usulan

Perbarui query selectRequest dan tambahkan fungsi penyimpanan kontak darurat serta penyimpanan alternatif tanggal penolakan/keputusan.

- Query selectRequest memuat kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, and suggested_end_date
- Fungsi UpdateEmergencyContact berhasil memperbarui informasi kontak darurat di basis data

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.suggested_start_date, r.suggested_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// UpdateEmergencyContact updates LV-025 contact information.
func (s Store) UpdateEmergencyContact(ctx context.Context, id, name, phone string) error {
	_, err := s.Pool.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`, id, name, phone)
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan konstanta trace, error baru, dan field kontak darurat serta usulan tanggal di domain

Menambahkan trace constants TraceEmergencyContact = "LV-025" dan TraceSuggestDate = "LV-026", error baru untuk validasi kontak darurat dan usulan tanggal, serta method domain untuk mengonfirmasi kontak darurat dan mengajukan usulan tanggal lain.

- Konstanta TraceEmergencyContact dan TraceSuggestDate tersedia di domain package.
- Method ConfirmEmergencyContact menolak nama atau nomor telepon kosong.
- ValidateSuggestedDates mengembalikan error jika tanggal usulan sebelum hari ini atau durasinya melebihi batas MaxDays.

```go
const (
	TraceEmergencyContact = "LV-025"
	TraceSuggestDate      = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor kontak darurat wajib diisi")
	ErrSuggestedDatePast        = errors.New("tanggal usulan tidak boleh sebelum hari ini")
)

func (r LeaveRequest) ConfirmEmergencyContact(name, phone string) (LeaveRequest, error) {
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	return r, nil
}

func ValidateSuggestedDates(start, end, now time.Time) error {
	if start.Before(now.Truncate(24 * time.Hour)) {
		return ErrSuggestedDatePast
	}
	if end.Before(start) {
		return ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan metode usecase untuk konfirmasi kontak darurat dan usulan tanggal lain

Menambahkan struct DTO input ConfirmEmergencyContactInput dan SuggestDatesInput, serta method ConfirmEmergencyContact dan SuggestAlternativeDates pada Service.

- ConfirmEmergencyContact memastikan actor adalah pemilik permohonan cuti dan menyimpan data kontak dengan trace LV-025.
- SuggestAlternativeDates memvalidasi format tanggal, aturan tanggal menurut domain, dan hanya dapat dipanggil oleh manajer/atasan dengan trace LV-026.

```go
type ConfirmEmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type SuggestDatesInput struct {
	StartDate string `json:"start_date"`
	EndDate   string `json:"end_date"`
	Note      string `json:"note"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in ConfirmEmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	updated, err := req.ConfirmEmergencyContact(in.Name, in.Phone)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, updated, domain.TraceEmergencyContact)
}

func (s Service) SuggestAlternativeDates(ctx context.Context, actorID, requestID string, in SuggestDatesInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return ErrBadDate
	}
	if err := domain.ValidateSuggestedDates(start, end, s.Now()); err != nil {
		return err
	}
	return s.Store.RecordSuggestion(ctx, requestID, start, end, in.Note, domain.TraceSuggestDate)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk kontak darurat dan usulan tanggal lain

Menambahkan rute POST /api/v1/leave-requests/{id}/emergency-contact dan POST /api/v1/leave-requests/{id}/suggest-dates di Handler.Register beserta implementasi handler method-nya.

- POST /api/v1/leave-requests/{id}/emergency-contact memproses payload nama dan telepon dengan benar.
- POST /api/v1/leave-requests/{id}/suggest-dates menerima usulan rentang tanggal baru dan meneruskannya ke usecase.
- Menghasilkan response HTTP 200 saat berhasil atau error yang sesuai jika validasi gagal.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact) // LV-025
mux.HandleFunc("POST /api/v1/leave-requests/{id}/suggest-dates", h.suggestDates)                 // LV-026

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ConfirmEmergencyContactInput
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

func (h Handler) suggestDates(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.SuggestDatesInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.SuggestAlternativeDates(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "suggested"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Tambahkan fungsi client API untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Menambahkan fungsi client confirmEmergencyContact dan suggestAlternativeDates pada frontend/lib/api.ts.

- Fungsi confirmEmergencyContact memanggil POST /leave-requests/{id}/emergency-contact dengan body JSON yang sesuai.
- Fungsi suggestAlternativeDates memanggil POST /leave-requests/{id}/suggest-dates dengan body JSON yang sesuai.

```ts
/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  requestId: string,
  input: { name: string; phone: string }
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-026 Usulkan tanggal lain */
export function suggestAlternativeDates(
  actorId: string,
  requestId: string,
  input: { start_date: string; end_date: string; note?: string }
): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${requestId}/suggest-dates`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/emergency-contact-dialog.tsx · EmergencyContactDialog

Buat komponen dialog konfirmasi kontak darurat (LV-025)

Menyediakan form modal/dialog bagi karyawan untuk mengisi nama dan nomor telepon kontak darurat saat permintaan cuti disetujui atau memerlukan konfirmasi kontak darurat sesuai tugas LV-025.

- Komponen menampilkan input nama kontak darurat dan nomor telepon yang wajib diisi.
- Menampilkan status loading dan menangani error jika penyimpanan gagal.

```tsx
import { useState, FormEvent } from "react";

interface EmergencyContactDialogProps {
  requestId: string;
  onSubmit: (data: { contactName: string; contactPhone: string }) => Promise<void>;
  onCancel?: () => void;
}

export function EmergencyContactDialog({ requestId, onSubmit, onCancel }: EmergencyContactDialogProps) {
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      await onSubmit({ contactName, contactPhone });
    } catch (err) {
      setError("Gagal menyimpan kontak darurat.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <label>
        Nama Kontak
        <input required value={contactName} onChange={(e) => setContactName(e.target.value)} />
      </label>
      <label>
        Nomor Telepon
        <input required type="tel" value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={saving}>Simpan Kontak</button>
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui ReviewItem untuk mendukung usulan tanggal lain saat penolakan (LV-026)

Menambahkan opsi tanggal usulan alternatif (mulai dan selesai) ketika atasan menolak cuti atau ingin mengusulkan tanggal lain sesuai catatan BPMN LV-026 (maksimal 30 hari dan tidak sebelum hari ini).

- Atasan dapat mencentang/memilih untuk mengusulkan tanggal lain.
- Jika diisi, tanggal usulan divalidasi tidak boleh sebelum hari ini dan rentang maksimal 30 hari.
- Nilai usulan tanggal diteruskan saat menolak pengajuan.

```tsx
const [suggestDates, setSuggestDates] = useState(false);
const [suggestedStart, setSuggestedStart] = useState("");
const [suggestedEnd, setSuggestedEnd] = useState("");

function validateSuggestedDates() {
  if (!suggestDates) return true;
  const today = new Date().toISOString().slice(0, 10);
  if (suggestedStart < today) {
    setError("Tanggal usulan tidak boleh sebelum hari ini.");
    return false;
  }
  if (suggestedEnd < suggestedStart) {
    setError("Tanggal selesai usulan tidak boleh sebelum tanggal mulai.");
    return false;
  }
  const start = new Date(suggestedStart);
  const end = new Date(suggestedEnd);
  const diffDays = Math.round((end.getTime() - start.getTime()) / (1000 * 3600 * 24)) + 1;
  if (diffDays > 30) {
    setError("Usulan tanggal paling lama 30 hari.");
    return false;
  }
  return true;
}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk kontrol usulan tanggal dan modal dialog

Menambahkan kelas pendukung untuk input tanggal alternatif pada panel review dan container kontak darurat.

- Tersedia kelas css .leave-review__suggest-toggle dan .leave-review__suggest-dates dengan tata letak grid dan gap rapi.
- Elemen form kontak darurat dan tanggal usulan tampil serasi dengan tema UI leave.

```css
.leave-review__suggest-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
  font-size: 0.875rem;
}

.leave-review__suggest-dates {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 8px;
}

.leave-dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestEmergencyContactAndSuggestAlternativeDates

Tambahkan unit test domain untuk kontak darurat (LV-025) dan usulan tanggal alternatif (LV-026)

Menambahkan pengujian domain untuk validasi pengisian kontak darurat (nama dan nomor telepon tidak boleh kosong) pada tahap LV-025 serta validasi batas tanggal usulan alternatif (tidak boleh sebelum hari ini dan maksimal 30 hari, kedua ujung dihitung) pada LV-026.

- Pengujian memverifikasi bahwa pengisian kontak darurat tanpa nama atau nomor telepon mengembalikan error domain yang tepat.
- Pengujian memverifikasi bahwa usulan tanggal sebelum hari ini ditolak dengan ErrInvalidDates.
- Pengujian memverifikasi bahwa usulan tanggal melebihi 30 hari inklusif ditolak dengan ErrTooLong.

```go
func TestEmergencyContactValidation(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	if err := req.ConfirmEmergencyContact("", "081234"); !errors.Is(err, ErrInvalidEmergencyContact) {
		t.Fatalf("want ErrInvalidEmergencyContact, got %v", err)
	}
	if err := req.ConfirmEmergencyContact("Budi", ""); !errors.Is(err, ErrInvalidEmergencyContact) {
		t.Fatalf("want ErrInvalidEmergencyContact, got %v", err)
	}
	if err := req.ConfirmEmergencyContact("Budi", "081234"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestSuggestAlternativeDatesLimits(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	// past date relative to now
	if err := req.SuggestAlternativeDates(now.AddDate(0, 0, -1), now.AddDate(0, 0, 5), now); !errors.Is(err, ErrInvalidDates) {
		t.Fatalf("want ErrInvalidDates for past dates, got %v", err)
	}
	// exceeding MaxDays limit (30 days)
	if err := req.SuggestAlternativeDates(day(1), day(1).AddDate(0, 0, MaxDays), now); !errors.Is(err, ErrTooLong) {
		t.Fatalf("want ErrTooLong, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceConfirmEmergencyContactAndSuggestDates

Tambahkan unit test application service untuk LV-025 dan LV-026 beserta pencatatan trace log

Menambahkan pengujian use case service untuk mengonfirmasi kontak darurat dan menolak dengan/tanpa usulan tanggal alternatif, memastikan audit/trace log tercatat sesuai id proses (LV-025 dan LV-026).

- TestConfirmEmergencyContactStoresTrace memverifikasi mutasi berhasil dan trace log 'LV-025' tersimpan.
- TestRejectWithAlternativeDatesStoresTrace memverifikasi mutasi penolakan dengan usulan tanggal berhasil dan trace log 'LV-026' tersimpan.

```go
func TestConfirmEmergencyContactStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, EmergencyContactInput{
		Name: "Andi", Phone: "0812345678",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-025" {
		t.Fatalf("want trace LV-025, got %+v", store.Log)
	}
}

func TestRejectWithAlternativeDatesStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.RejectWithAlternative(context.Background(), "e-budi", req.ID, RejectAlternativeInput{
		Reason: "Beban kerja tinggi",
		StartDate: "2026-11-20",
		EndDate: "2026-11-22",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-026" {
		t.Fatalf("want trace LV-026, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndRejectAlternativeEndpoints

Tambahkan endpoint test HTTP untuk konfirmasi kontak darurat dan penolakan alternatif

Menambahkan pengujian HTTP integration/handler untuk POST endpoint /api/v1/leave-requests/{id}/emergency-contact dan /api/v1/leave-requests/{id}/reject yang menyertakan data tanggal alternatif.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan HTTP 200 dengan payload valid.
- Store log mencatat trace LV-025 setelah pemanggilan endpoint darurat.

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"name":"Dewi","phone":"08129999"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", payload)
	if code != http.StatusOK {
		t.Fatalf("emergency contact: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-025" {
		t.Fatalf("unexpected trace log: %+v", store.Log)
	}
}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · api

Tambahkan unit test frontend API client untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Menambahkan pengujian unit untuk fungsi API helper konfirmasi kontak darurat dan penolakan dengan usulan tanggal di frontend/lib/api.ts.

- Fungsi confirmEmergencyContact memanggil endpoint POST /api/v1/leave-requests/{id}/emergency-contact dengan header X-Actor-Id.
- Response data berhasil dikembalikan sesuai struktur yang diharapkan.

```ts
  it("sends emergency contact info to the server", async () => {
    const fetchMock = reply(200, { data: { id: "r1", emergencyContact: { name: "Dewi", phone: "08129999" } } });

    const res = await confirmEmergencyContact("e-rina", "r1", { name: "Dewi", phone: "08129999" });

    expect(res).toEqual({ id: "r1", emergencyContact: { name: "Dewi", phone: "08129999" } });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  });
```

## Risiko

- Apakah tanggal usulan alternatif (LV-026) wajib diisi saat penolakan atau opsional (karena diagram menggunakan inclusive gateway)? Skema saat ini menjadikannya opsional (nullable).
- Apakah konfirmasi kontak darurat (LV-025) harus diisi sebelum status APPROVED atau dapat diisi bersamaan secara paralel sebelum proses selesai?
- Apakah usulan tanggal alternatif pada LV-026 otomatis membuat draf/pengajuan cuti baru untuk karyawan atau hanya tersimpan sebagai catatan penolakan pada permohonan yang ditolak?
- Apakah konfirmasi kontak darurat pada LV-025 bersifat wajib sebelum status cuti resmi berubah atau dapat berjalan asinkron setelah persetujuan manajer?
- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti resmi berubah atau berjalan bersamaan secara asinkron setelah persetujuan?
- Apakah usulan tanggal lain (LV-026) akan otomatis membuat draf/pengajuan cuti baru bagi karyawan atau sekadar dicatat dalam review note atasan?
- Apakah penolakan tanpa usulan tanggal lain (pada GW-LV-TOLAK-SPLIT) tetap menggunakan trace LV-004 atau kode trace baru?
- Apakah konfirmasi kontak darurat (LV-025) harus diselesaikan sebelum status permohonan berubah menjadi APPROVED secara penuh?
