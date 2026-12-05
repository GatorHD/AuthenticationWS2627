-- Setting up the authenticator app: the secret shown as QR code waits in the session
-- until the user confirms a first code. Only then is it stored in users.totp_secret.
ALTER TABLE sessions ADD COLUMN totp_pending_secret TEXT;
