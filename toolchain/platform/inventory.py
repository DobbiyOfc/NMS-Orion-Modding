"""Pilar 5c: Safe Real-Inventory Bridge (OrionInventory) over cGcPlayerState.

Provides a clean, unified API for reading, consuming, and granting real items/currencies
from the player's Exosuit, Ship, or Freighter (or a deterministic in-memory mock for
offline automated testing).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class InventoryItem:
    item_id: str
    amount: int
    max_amount: int
    slot_x: int = 0
    slot_y: int = 0


class OrionInventory:
    """Bridges mods to real cGcPlayerState inventories (or offline mock storage)."""

    def __init__(self, player_state: Any = None, mock_items: Optional[dict[str, int]] = None) -> None:
        self._ps = player_state
        self._mock: Optional[dict[str, int]] = dict(mock_items or {}) if (player_state is None) else None
        self._mock_currencies = {"units": 0, "nanites": 0, "quicksilver": 0}

    def bind_player_state(self, player_state: Any) -> None:
        self._ps = player_state
        if player_state is not None:
            self._mock = None

    # -- Currencies -----------------------------------------------------------
    def get_currencies(self) -> dict[str, int]:
        if self._ps is None:
            return dict(self._mock_currencies)
        return {
            "units": int(getattr(self._ps, "muUnits", 0)),
            "nanites": int(getattr(self._ps, "muNanites", 0)),
            "quicksilver": int(getattr(self._ps, "muSpecials", 0)),
        }

    def add_currency(self, kind: str, delta: int) -> int:
        k = kind.lower()
        if self._ps is None:
            self._mock_currencies[k] = max(0, self._mock_currencies.get(k, 0) + delta)
            return self._mock_currencies[k]
        attr = {"units": "muUnits", "nanites": "muNanites", "quicksilver": "muSpecials"}.get(k)
        if not attr:
            raise ValueError(f"Unknown currency: {kind}")
        cur = int(getattr(self._ps, attr, 0))
        new_val = max(0, cur + delta)
        setattr(self._ps, attr, new_val)
        return new_val

    # -- Container access -----------------------------------------------------
    def _get_live_slots(self, container: str = "Exosuit") -> list[Any]:
        if self._ps is None:
            return []
        try:
            invs = getattr(self._ps, "mInventories", None)
            if container == "Ship":
                invs = getattr(self._ps, "mShipInventories", None)
                idx = int(getattr(self._ps, "miPrimaryShip", 0))
                store = invs[idx] if invs else None
            else:
                store = invs[0] if invs else None
            if store is None:
                return []
            slots = getattr(store, "maSlots", None)
            return list(slots) if slots is not None else []
        except Exception:
            return []

    def list_items(self, container: str = "Exosuit") -> list[InventoryItem]:
        if self._mock is not None:
            return [
                InventoryItem(item_id=k, amount=v, max_amount=9999)
                for k, v in self._mock.items()
                if v > 0
            ]
        items: list[InventoryItem] = []
        for s in self._get_live_slots(container):
            try:
                raw_id = getattr(s, "mId", b"")
                item_id = raw_id.decode("utf-8", errors="ignore").strip("\x00") if isinstance(raw_id, (bytes, bytearray)) else str(raw_id).strip("\x00")
                amt = int(getattr(s, "miAmount", 0))
                max_amt = int(getattr(s, "miMaxAmount", 9999))
                if item_id and amt > 0:
                    items.append(InventoryItem(item_id=item_id, amount=amt, max_amount=max_amt))
            except Exception:
                continue
        return items

    def get_item_count(self, item_id: str, container: str = "Exosuit") -> int:
        target = item_id.upper()
        if self._mock is not None:
            return int(self._mock.get(target, 0))
        return sum(i.amount for i in self.list_items(container) if i.item_id.upper() == target)

    def has_resources(self, costs: dict[str, int], container: str = "Exosuit") -> bool:
        return all(self.get_item_count(k, container) >= v for k, v in costs.items())

    def consume_items(self, costs: dict[str, int], container: str = "Exosuit") -> bool:
        """Atomically verify and deduct required resources."""
        if not self.has_resources(costs, container):
            return False
        if self._mock is not None:
            for k, v in costs.items():
                key = k.upper()
                self._mock[key] = max(0, self._mock.get(key, 0) - v)
            return True
        for k, needed in costs.items():
            rem = needed
            target = k.upper()
            for s in self._get_live_slots(container):
                if rem <= 0:
                    break
                raw_id = getattr(s, "mId", b"")
                sid = raw_id.decode("utf-8", errors="ignore").strip("\x00") if isinstance(raw_id, (bytes, bytearray)) else str(raw_id).strip("\x00")
                if sid.upper() == target:
                    amt = int(getattr(s, "miAmount", 0))
                    take = min(amt, rem)
                    setattr(s, "miAmount", amt - take)
                    rem -= take
        return True

    def give_item(self, item_id: str, amount: int, container: str = "Exosuit") -> bool:
        if amount <= 0:
            return True
        target = item_id.upper()
        if self._mock is not None:
            self._mock[target] = self._mock.get(target, 0) + amount
            return True
        # Top up existing stack in live memory
        for s in self._get_live_slots(container):
            raw_id = getattr(s, "mId", b"")
            sid = raw_id.decode("utf-8", errors="ignore").strip("\x00") if isinstance(raw_id, (bytes, bytearray)) else str(raw_id).strip("\x00")
            if sid.upper() == target:
                amt = int(getattr(s, "miAmount", 0))
                max_amt = int(getattr(s, "miMaxAmount", 9999))
                room = max(0, max_amt - amt)
                if room > 0:
                    add = min(room, amount)
                    setattr(s, "miAmount", amt + add)
                    amount -= add
                    if amount <= 0:
                        return True
        return amount <= 0
