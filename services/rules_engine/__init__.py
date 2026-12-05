"""Country and jurisdiction rule packs (blueprint Part B, 20.5).

India and US rule packs are separate, versioned data, never constants in shared code. A rule
cannot be published without a verified source, clause reference, passing regression tests and a
second person's approval. The rule keys and the functions that apply them live in
``calculation_engine.rules`` so that publish-time tests run the code a calculation uses.
"""

RULES_ENGINE_VERSION = "1.0.0"
