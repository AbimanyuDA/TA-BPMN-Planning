package postgres

import (
	"context"
	"database/sql"

	"github.com/example/erp/backend/internal/purchasing/application"
	"github.com/example/erp/backend/internal/purchasing/domain"
)

type Store struct{ db *sql.DB }

func (s Store) Insert(ctx context.Context, input application.CreateInput) string {
	var id string
	_ = s.db.QueryRowContext(ctx, `INSERT INTO purchase_requests (purpose, status) VALUES ($1, 'DRAFT') RETURNING id`, input.Purpose).Scan(&id)
	return id
}

func (s Store) SetStatus(ctx context.Context, id string, status domain.Status) error {
	_, err := s.db.ExecContext(ctx, `UPDATE purchase_requests SET status = $2 WHERE id = $1`, id, status)
	return err
}

func (s Store) List(ctx context.Context) (*sql.Rows, error) {
	return s.db.QueryContext(ctx, `SELECT id, purpose, status FROM purchase_requests ORDER BY id`)
}
