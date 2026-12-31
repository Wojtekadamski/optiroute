"""Removed insecure demo population. Create a tenant owner with /register,
then add explicitly chosen accounts through the owner-only /admin/users API."""
if __name__ == "__main__":
    raise SystemExit("Demo accounts disabled; use the documented registration flow.")
