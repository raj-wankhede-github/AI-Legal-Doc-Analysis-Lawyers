"""HTTP API: shared dependencies (``deps``) and one router module per feature area.

Every router is registered in :func:`verdictum.main.create_app`; feature routers are mounted at ``/api`` and
declare their full sub-paths (``auth`` is mounted at ``/api/auth`` and ``invitations`` at
``/api/invitations``).
"""
