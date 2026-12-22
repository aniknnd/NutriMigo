# Security

## Controls Implemented

- **Centralized `SECURITY` toggle**: `SECURITY=true` by default; `Settings` forbids `SECURITY=false` when `APP_ENV=production`.
- **Password hashing**: Argon2id (`argon2-cffi`).
- **Password recovery**: Single-use, expiring reset tokens are stored hashed; a successful reset revokes all refresh sessions. Production email uses SMTP with STARTTLS or SSL.
- **Tokens**: JWT access tokens + rotating opaque refresh tokens stored as SHA-256 hashes with reuse detection (revokes entire token family).
- **Authorization**: RBAC permissions separating `support`, `nutrition_editor`, `clinical_reviewer`, `finance_admin`, `developer`, and `super_admin`. All user-owned resources are scoped by `auth.id`.
- **SQLite & Storage protection**:
  - Database stored in `<repo>/data/nutrimigo.db` with `0o700` directory and `0o600` file permissions.
  - Backups stored outside public web directories with optional Fernet encryption (`BACKUP_ENCRYPTION_KEY`).
  - Nginx explicitly returns `403` for `.db`, `.sqlite`, `.sqlite3`, `.wal`, `.shm`, and `.enc` files.
  - Uploaded images stored in private filesystem storage (`storage/`), never as SQLite BLOBs, with MIME verification, size caps, EXIF stripping, and path traversal checks.
- **Persistent Rate Limiting**: SQLite-backed `rate_limit_entries` table with separate policies for login, password reset, AI requests, and uploads.
- **AI safety**: Urgent symptom & prohibited medical advice guardrails run deterministically before any OpenRouter request.
- **Logging**: Structured JSON logs redact passwords, tokens, API keys, and purchase tokens.
