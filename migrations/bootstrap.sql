-- Chuẩn bị DB cho AI Service: pgvector, tài khoản riêng và schema ai (AD-21).
-- Chạy một lần bằng tài khoản quản trị, trước `alembic upgrade head`. Chạy lại thì chỉ đổi mật khẩu.
--   psql -U postgres -d <db> -v ON_ERROR_STOP=1 -v ai_password=<mật khẩu> -f bootstrap.sql

CREATE EXTENSION IF NOT EXISTS vector;

SELECT 'CREATE ROLE vosor_ai'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'vosor_ai') \gexec

ALTER ROLE vosor_ai LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'ai_password';

-- Chủ sở hữu schema ai; không cấp quyền nào trên bảng nghiệp vụ ở schema public
CREATE SCHEMA IF NOT EXISTS ai AUTHORIZATION vosor_ai;
