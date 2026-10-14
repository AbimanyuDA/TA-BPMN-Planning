package application

import (
	"context"

	"github.com/example/erp/backend/internal/purchasing/domain"
)

type Store interface {
	Insert(ctx context.Context, input CreateInput) string
	SetStatus(ctx context.Context, id string, status domain.Status) error
}

type CreateInput struct {
	Purpose string `json:"purpose"`
}

type Service struct {
	store Store
}

func (s Service) ListPurchaseRequests(ctx context.Context) []string { return nil }

// CreatePurchaseRequest stores a draft purchase request.
func (s Service) CreatePurchaseRequest(ctx context.Context, input CreateInput) string {
	return s.store.Insert(ctx, input)
}

// SubmitPurchaseRequest moves a draft to SUBMITTED.
func (s Service) SubmitPurchaseRequest(ctx context.Context, id string) error {
	if !domain.CanTransition(domain.StatusDraft, domain.StatusSubmitted) {
		return nil
	}
	return s.store.SetStatus(ctx, id, domain.StatusSubmitted)
}

// ApprovePurchaseRequest approves a submitted purchase request.
func (s Service) ApprovePurchaseRequest(ctx context.Context, id string) error {
	return s.store.SetStatus(ctx, id, domain.StatusApproved)
}
