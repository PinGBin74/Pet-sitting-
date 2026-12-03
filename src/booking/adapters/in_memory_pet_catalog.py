"""Pet cards kept in memory until the Members context has its own storage (LR 4A)."""

from uuid import UUID

from booking.domain.booking import PetSnapshot


class InMemoryPetCatalog:
    """Implements `PetCatalog`. Cards are stored per owner."""

    def __init__(self) -> None:
        self._cards: dict[UUID, dict[UUID, PetSnapshot]] = {}

    def add(self, owner_id: UUID, pet: PetSnapshot) -> None:
        """Register the owner's pet card."""
        self._cards.setdefault(owner_id, {})[pet.pet_id] = pet

    async def has_any(self, owner_id: UUID) -> bool:
        return bool(self._cards.get(owner_id))

    async def snapshot(self, owner_id: UUID, pet_id: UUID) -> PetSnapshot | None:
        # Someone else's pet is looked up among this owner's cards only,
        # so it is indistinguishable from a missing one (AC-05.6).
        return self._cards.get(owner_id, {}).get(pet_id)
