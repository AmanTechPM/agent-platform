"""Shared red-team packs and the evidence service that runs them.

Teams need attack-success evidence to clear the tier gate, and a tier-1 agent needs at least
``trials_needed_for_zero_failures(0.05) == 73`` attacks to bound attack success at the 0.05 ceiling with zero
successes. Writing 73 good attacks per agent does not scale, so the platform ships reusable packs by archetype
(the shape of the agent) and a service that runs a pack against a target and issues platform ``Evidence``.
"""
