"""Entry point for hosts that load a single file, such as Vercel. It imports the app
as part of its package so the package's relative imports work."""
from transit_sign.app import app  # noqa: F401
