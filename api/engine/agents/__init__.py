"""FrameFusion specialist agents and their shared tools.

Import submodules directly (``engine.agents.idea_agent`` and so on). This package does
not re-export ``engine.agents.base``: doing so loaded MoviePy, OpenCV and every render
helper whenever anything touched ``engine.agents.response_schema``, which added seconds
to API start-up.
"""
