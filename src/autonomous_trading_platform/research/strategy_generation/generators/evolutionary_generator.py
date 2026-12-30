"""The old name of the mutation search (backlog [7.10 #7]).

``EvolutionaryGenerator`` is ``MutationSearchGenerator``: it has no fitness and no
selection, so it was never evolutionary. The name is kept so existing imports work.
"""

from __future__ import annotations

from .mutation_search_generator import MutationSearchGenerator

EvolutionaryGenerator = MutationSearchGenerator

__all__ = ["EvolutionaryGenerator"]
