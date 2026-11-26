"""Mock CAD worker for the parametric marketplace (task C1).

Parts: ``contract`` (job and result models, JSON Schema validation), ``client`` (backend HTTP client),
``executor`` (the interface a real Inventor executor will implement), ``mock_executor``, ``config`` and
``worker`` (the main loop).
"""

__version__ = "0.1.0"
