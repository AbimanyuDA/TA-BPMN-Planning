package http

import (
	"encoding/json"
	"net/http"

	"github.com/go-chi/chi/v5"
	"github.com/example/erp/backend/internal/purchasing/application"
)

// Handler exposes purchase requests over HTTP.
type Handler struct {
	service application.Service
}

func (h Handler) Register(r chi.Router) {
	r.Get("/purchase-requests", h.list)
	r.Post("/purchase-requests", h.create)
	r.Post("/purchase-requests/{id}/{action}", h.prAction)
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	respond(w, http.StatusOK, h.service.ListPurchaseRequests(r.Context()))
}

// create records a new purchase request (PUR-PR-001).
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var input application.CreateInput
	if err := json.NewDecoder(r.Body).Decode(&input); err != nil {
		respond(w, http.StatusBadRequest, err.Error())
		return
	}
	respond(w, http.StatusCreated, h.service.CreatePurchaseRequest(r.Context(), input))
}

// prAction submits (PUR-PR-002) or reviews (PUR-PR-003) a purchase request.
func (h Handler) prAction(w http.ResponseWriter, r *http.Request) {
	id, action := chi.URLParam(r, "id"), chi.URLParam(r, "action")
	switch action {
	case "submit":
		respond(w, http.StatusOK, h.service.SubmitPurchaseRequest(r.Context(), id))
	case "approve":
		respond(w, http.StatusOK, h.service.ApprovePurchaseRequest(r.Context(), id))
	default:
		respond(w, http.StatusBadRequest, "unknown action")
	}
}

func respond(w http.ResponseWriter, status int, body any) {
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}
