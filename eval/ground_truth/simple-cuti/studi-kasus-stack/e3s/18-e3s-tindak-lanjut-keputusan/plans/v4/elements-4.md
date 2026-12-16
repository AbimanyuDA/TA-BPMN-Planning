# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_alternative_dates.up.sql

Tambah kolom kontak darurat dan tanggal usulan alternatif pada tabel leave_requests

Buat file migrasi SQL baru untuk menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date ke tabel leave_requests, disertai constraint batas durasi usulan dan relasi tanggal.

- Migrasi 000003_add_emergency_contact_and_alternative_dates.up.sql berhasil dieksekusi tanpa error pada schema database.
- Kolom emergency_contact_name dan emergency_contact_phone bertipe TEXT dan default kosong.
- Constraint check_suggested_dates memastikan integritas tanggal usulan alternatif jika diisi.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date AND (suggested_end_date - suggested_start_date + 1) BETWEEN 1 AND 30)
    );
```

## S2 [db] CREATE backend/migrations/000003_add_emergency_contact_and_alternative_dates.down.sql

Buat migrasi rollback untuk penambahan kontak darurat dan tanggal usulan alternatif

Buat file migrasi rollback untuk menghapus constraint dan kolom baru yang ditambahkan di migrasi 000003.

- Migrasi 000003_add_emergency_contact_and_alternative_dates.down.sql dapat dieksekusi untuk mengembalikan struktur tabel leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query selectRequest dan query update pada Store untuk field baru

Perbarui konstanta selectRequest agar menyertakan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date. Tambahkan method SaveEmergencyContact untuk LV-025 serta perbarui SaveDecision untuk menyimpan tanggal usulan alternatif jika ada (LV-026).

- selectRequest memuat 4 kolom baru.
- Store menyediakan fungsi untuk memperbarui emergency_contact_name dan emergency_contact_phone serta merekam event-nya.
- SaveDecision mampu menyimpan nilai usulan tanggal jika diisi oleh atasan saat penolakan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.suggested_start_date, r.suggested_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`, id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "EMERGENCY_CONTACT_CONFIRMED", map[string]string{"name": name, "phone": phone})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · TraceConfirmEmergencyContact

Tambahkan konstanta trace dan fungsi validasi domain untuk LV-025 dan LV-026

Definisikan konstanta trace untuk LV-025 ('LV-025') dan LV-026 ('LV-026'). Tambahkan error domain ErrInvalidEmergencyContact dan ErrInvalidProposedDates. Buat method atau fungsi validasi untuk kontak darurat (nama dan telepon tidak boleh kosong) dan validasi usulan tanggal oleh atasan (tanggal usulan tidak boleh sebelum hari ini dan durasi paling lama 30 hari).

- Konstanta TraceConfirmEmergencyContact bernilai 'LV-025' dan TraceProposeAlternativeDate bernilai 'LV-026'
- ValidateProposedDates mengembalikan error jika tanggal sebelum hari ini atau durasi lebih dari 30 hari

```go
const (
	TraceConfirmEmergencyContact = "LV-025"
	TraceProposeAlternativeDate  = "LV-026"
)

var (
	ErrInvalidEmergencyContact = errors.New("emergency contact name and phone are required")
	ErrProposedDatePast        = errors.New("proposed date cannot be in the past")
)

func ValidateProposedDates(start, end, today time.Time) error {
	if start.Before(today) || end.Before(start) {
		return ErrProposedDatePast
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ConfirmEmergencyContact

Tambahkan usecase ConfirmEmergencyContact dan ProposeAlternativeDates pada application service

Tambahkan struct DTO ConfirmEmergencyContactInput dan ProposeAlternativeDatesInput. Implementasikan method ConfirmEmergencyContact untuk LV-025 dan ProposeAlternativeDates (atau integrasikan penolakan dengan usulan tanggal) untuk LV-026 pada Service.

- ConfirmEmergencyContact menolak input jika nama kontak atau nomor telepon kosong
- Pencatatan trace menggunakan domain.TraceConfirmEmergencyContact dan domain.TraceProposeAlternativeDate

```go
type ConfirmEmergencyContactInput struct {
	ContactName  string `json:"contact_name"`
	ContactPhone string `json:"contact_phone"`
}

type ProposeDatesInput struct {
	StartDate string `json:"start_date"`
	EndDate   string `json:"end_date"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, reqID string, in ConfirmEmergencyContactInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if in.ContactName == "" || in.ContactPhone == "" {
		return domain.ErrInvalidEmergencyContact
	}
	return s.Store.UpdateEmergencyContact(ctx, reqID, actor.ID, in.ContactName, in.ContactPhone, domain.TraceConfirmEmergencyContact)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · confirmEmergencyContact

Daftarkan endpoint HTTP untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Tambahkan route 'POST /api/v1/leave-requests/{id}/emergency-contact' dan 'POST /api/v1/leave-requests/{id}/propose-dates' (atau perbarui reject handler) pada Register(mux). Implementasikan handler confirmEmergencyContact dan proposeDates yang mendekode JSON dan memanggil application service.

- Route POST /api/v1/leave-requests/{id}/emergency-contact terdaftar dan merespon 200 OK saat berhasil
- Decode body memvalidasi format input dan mengembalikan 400 jika tidak valid

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact) // LV-025
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/propose-dates", h.proposeDates)              // LV-026
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in application.ConfirmEmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Tambahkan method API client frontend untuk LV-025 dan LV-026

Ekspor fungsi client confirmEmergencyContact dan proposeAlternativeDates pada frontend/lib/api.ts untuk memanggil endpoint backend yang baru dibuat.

- Fungsi confirmEmergencyContact memanggil POST /leave-requests/${id}/emergency-contact dengan payload kontak
- Fungsi proposeAlternativeDates memanggil POST /leave-requests/${id}/propose-dates dengan payload tanggal

```ts
/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, id: string, input: { contact_name: string; contact_phone: string }): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-026 Usulkan tanggal lain */
export function proposeAlternativeDates(actorId: string, id: string, input: { start_date: string; end_date: string }): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/propose-dates`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambah formulir usulan tanggal alternatif pada penolakan cuti

Perbarui komponen ReviewItem untuk mendukung user task LV-026 ('Usulkan tanggal lain'). Tambahkan checkbox atau toggle opsional untuk mengusulkan tanggal baru saat menolak permohonan cuti, input tanggal mulai usulan (proposedStartDate) dan tanggal selesai usulan (proposedEndDate), serta validasi batas tanggal sesuai catatan BPMN (tidak boleh sebelum hari ini dan rentang maksimal 30 hari). Kirimkan data usulan tersebut ke API penolakan.

- Atasan dapat memilih opsi untuk mengusulkan tanggal alternatif saat menolak cuti.
- Validasi memastikan tanggal usulan tidak sebelum hari ini, tanggal selesai tidak sebelum tanggal mulai usulan, dan durasi usulan tidak melebihi 30 hari inklusif.
- Pesan error ditampilkan dengan jelas saat validasi tanggal usulan gagal.

```tsx
const [proposeDates, setProposeDates] = useState(false);
const [propStart, setPropStart] = useState("");
const [propEnd, setPropEnd] = useState("");
// Di dalam decide('reject'):
if (proposeDates) {
  const today = new Date().toISOString().split("T")[0];
  if (propStart < today) {
    setError("Tanggal usulan tidak boleh sebelum hari ini.");
    return;
  }
  if (propEnd < propStart) {
    setError("Tanggal akhir usulan tidak boleh sebelum tanggal mulai usulan.");
    return;
  }
  const diffDays = Math.round((new Date(propEnd).getTime() - new Date(propStart).getTime()) / (1000 * 60 * 60 * 24)) + 1;
  if (diffDays > 30) {
    setError("Usulan cuti paling lama 30 hari.");
    return;
  }
}
```

## S9 [ui] CREATE frontend/features/leave/emergency-contact-dialog.tsx · EmergencyContactDialog

Buat komponen dialog konfirmasi kontak darurat

Buat komponen UI baru untuk mengimplementasikan user task LV-025 ('Konfirmasi kontak darurat'). Komponen ini menyediakan modal atau form input untuk nama kontak darurat dan nomor telepon yang bisa dihubungi selama cuti karyawan.

- Formulir menampilkan input nama dan nomor telepon kontak darurat yang wajib diisi.
- Formulir memicu callback saat data kontak darurat berhasil dikirimkan.

```tsx
import { useState, FormEvent } from "react";

interface EmergencyContactDialogProps {
  requestId: string;
  onConfirmed: () => void;
}

export function EmergencyContactDialog({ requestId, onConfirmed }: EmergencyContactDialogProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      // kirim konfirmasi kontak darurat ke endpoint LV-025
      onConfirmed();
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <label>Nama Kontak<input type="text" required value={name} onChange={e => setName(e.target.value)} /></label>
      <label>Nomor Telepon<input type="tel" required value={phone} onChange={e => setPhone(e.target.value)} /></label>
      <button type="submit" className="leave-button" disabled={loading}>Simpan Kontak</button>
    </form>
  );
}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form kontak darurat dan opsi tanggal alternatif

Perbarui stylesheet leave.css dengan menambahkan class pembantu untuk checkbox toggle usulan tanggal pada review item dan penataan form konfirmasi kontak darurat.

- Elemen checkbox dan bidang tanggal usulan pada panel review tertata rapi dan responsif.
- Gaya konsisten dengan variabel CSS tema yang ada di globals.css dan leave.css.

```css
.leave-review__proposal {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}

.leave-review__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContact

Tambah unit test domain untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Menambahkan pengujian domain untuk validasi kontak darurat (LV-025) dan usulan tanggal penolakan/alternatif (LV-026) sesuai batasan tanggal tidak boleh sebelum hari ini dan maksimal 30 hari inklusif.

- TestConfirmEmergencyContact memverifikasi pengisian nama dan nomor telepon kontak darurat pada permintaan cuti.
- TestSuggestAlternativeDates memverifikasi aturan tanggal usulan tidak boleh sebelum hari ini dan tidak melebihi 30 hari.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req := newSubmittedRequest(t)
	err := req.ConfirmEmergencyContact("Budi Contact", "08123456789")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyName != "Budi Contact" || req.EmergencyPhone != "08123456789" {
		t.Fatalf("contact not updated: %+v", req)
	}
}

func TestSuggestAlternativeDates(t *testing.T) {
	req := newSubmittedRequest(t)
	err := req.SuggestDates(day(5), day(40), now)
	if !errors.Is(err, ErrTooLong) {
		t.Fatalf("want ErrTooLong, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceConfirmEmergencyContactAndSuggestDates

Tambah unit test service application untuk alur konfirmasi kontak dan usul tanggal

Menambahkan skenario pengetesan application service untuk method konfirmasi kontak darurat (LV-025) dan penolakan dengan usul tanggal alternatif (LV-026), termasuk pencatatan audit log trace.

- Service berhasil mengupdate kontak darurat dan mencatat audit trace LV-025.
- Service memvalidasi usulan tanggal pada saat penolakan (LV-026) dan mencatat trace yang bersangkutan.

```go
func TestServiceConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, EmergencyContactInput{
		Name: "Andi", Phone: "0812345678",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-025" {
		t.Fatalf("want trace LV-025, got %s", store.Log[len(store.Log)-1].Trace)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestConfirmEmergencyContactHandler

Tambah integration test endpoint konfirmasi kontak darurat dan usulan tanggal

Menambahkan test pada HTTP handler untuk rute POST konfirmasi kontak darurat /api/v1/leave-requests/:id/emergency-contact dan endpoint penolakan dengan data usulan tanggal /api/v1/leave-requests/:id/reject.

- Request POST ke endpoint emergency contact mengembalikan HTTP 200 ketika data valid.
- Request dengan payload tanggal alternatif pada penolakan diproses dengan benar.

```go
func TestConfirmEmergencyContactHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"name":"Dewi","phone":"08123456789"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", payload)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d: %v", code, body)
	}
}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · api

Tambah unit test API client untuk emergency contact dan usulan tanggal

Menambahkan pengujian fungsi helper API client untuk pemanggilan endpoint konfirmasi kontak darurat dan penolakan dengan usulan tanggal alternatif.

- confirmEmergencyContact memanggil URL /api/v1/leave-requests/:id/emergency-contact dengan method POST.
- Payload dan header X-Actor-Id terkirim sesuai dengan argumen.

```ts
it("calls emergency contact endpoint with correct payload", async () => {
  const fetchMock = reply(200, { data: { id: "r1", emergencyName: "Dewi" } });
  await confirmEmergencyContact("e-rina", "r1", { name: "Dewi", phone: "08123456789" });

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
  expect(init.method).toBe("POST");
  expect(JSON.parse(init.body as string)).toEqual({ name: "Dewi", phone: "08123456789" });
});
```

## Risiko

- BPMN tidak menspesifikasikan apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status pengajuan beralih menjadi APPROVED sepenuhnya, atau apakah status pengajuan memiliki sub-status baru selama proses parallel gateway.
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum status permohonan beralih penuh menjadi APPROVED di gateway join GW-LV-SETUJU-JOIN?
- Apakah pengusulan tanggal alternatif (LV-026) harus dilakukan bersamaan dalam payload penolakan (LV-004) atau berupa endpoint/transaksi terpisah?
- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti beralih sepenuhnya ke APPROVED atau merupakan proses paralel yang tidak memblokir persetujuan atasan?
- Apakah tanggal alternatif yang diusulkan oleh atasan pada penolakan (LV-026) akan otomatis membuat draf/pengajuan cuti baru bagi karyawan atau sekadar dicatat dalam reviewNote?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum atau bersamaan dengan persetujuan cuti dapat ditutup sepenuhnya oleh sistem?
- Apakah atasan wajib mengisi alasan penolakan saat mengusulkan tanggal lain pada inclusive gateway GW-LV-TOLAK-SPLIT?
