"""Internship terms ("Summer 2027") as a fixed set of choices, and the window the app keeps.

The window is every term that starts after today, however far ahead. A term that has started, and
anything the list calls "N/A", is outside it. The window shrinks by itself as terms begin.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum


class Season(Enum):
    WINTER = ("Winter", 1)
    SPRING = ("Spring", 3)
    SUMMER = ("Summer", 6)
    FALL = ("Fall", 9)

    @property
    def label(self) -> str:
        return self.value[0]

    @property
    def month(self) -> int:  # the month it starts, the same table the rules use
        return self.value[1]


@dataclass(frozen=True)
class Term:
    year: int
    season: Season

    @property
    def starts(self) -> date:
        return date(self.year, self.season.month, 1)

    def __str__(self) -> str:
        return f"{self.season.label} {self.year}"

    @classmethod
    def parse(cls, text: str) -> "Term | None":
        """ "Summer 2027" as a Term. None for anything else, like "N/A"."""
        parts = text.split()
        if len(parts) != 2 or not parts[1].isdigit() or len(parts[1]) != 4:
            return None
        for season in Season:
            if season.label.lower() == parts[0].lower():
                return cls(int(parts[1]), season)
        return None

    def upcoming(self, now: datetime) -> bool:
        """Does it start after today?"""
        today = now.date()
        return today < self.starts
