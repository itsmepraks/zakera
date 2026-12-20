"""Thin application boundary for the isolated Zakera vNext package."""

from .app import VNextApiServices, create_vnext_app

__all__ = ["VNextApiServices", "create_vnext_app"]
