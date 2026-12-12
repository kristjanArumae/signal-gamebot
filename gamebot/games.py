"""Parsers for daily-game share messages.

Each game turns a pasted share message into a Result. To add a game, subclass
Game, implement parse(), and append an instance to GAMES.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Result:
    game: str
    puzzle: str  # stable id for the day's puzzle, e.g. "2026-10-05" or "1234"
    puzzle_label: str  # human-friendly, e.g. "October 5" or "#1234"
    score: int  # raw score used for ranking
    display: str  # how the score is shown on the leaderboard


class Game:
    key: str
    name: str
    emoji: str
    url: str
    higher_is_better: bool
    scale: int = 1  # stored score / scale = real score
    days_per_puzzle: int = 1  # 7 for a weekly game
    records: bool = True  # !lb best: off for few-guess games, where the top score is a many-way tie

    def parse(self, text: str, today: date) -> Result | None:
        raise NotImplementedError

    def puzzle_day(self, puzzle: str) -> date | None:
        """The day a puzzle starts, for games whose schedule is known; None to infer it from posts."""
        return None

    def detail(self, raw: str) -> str:
        """The play behind a score (rounds, grid) from the original share, for !lb best."""
        return ""


_MONTHS = {
    name.lower(): i
    for i in range(1, 13)
    for name in (calendar.month_name[i], calendar.month_abbr[i])
}


def _infer_date(month: int, day: int, today: date) -> date | None:
    """Share messages omit the year; pick the candidate closest to today."""
    candidates = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            pass
    if not candidates:
        return None
    return min(candidates, key=lambda d: abs((d - today).days))


class MapTap(Game):
    key = "maptap"
    name = "MapTap"
    emoji = "🗺️"
    url = "https://maptap.gg"
    higher_is_better = True

    _header = re.compile(r"maptap\.gg\s+([A-Za-z]+)\.?\s+(\d{1,2})\b", re.I)
    _final = re.compile(r"Final score:\s*([\d,]+)", re.I)

    def parse(self, text: str, today: date) -> Result | None:
        header = self._header.search(text)
        final = self._final.search(text)
        if not header or not final:
            return None
        month = _MONTHS.get(header.group(1).lower())
        if not month:
            return None
        day = _infer_date(month, int(header.group(2)), today)
        if not day:
            return None
        score = int(final.group(1).replace(",", ""))
        return Result(
            game=self.key,
            puzzle=day.isoformat(),
            puzzle_label=f"{calendar.month_name[day.month]} {day.day}",
            score=score,
            display=str(score),
        )


    def detail(self, raw: str) -> str:
        header, final = self._header.search(raw), self._final.search(raw)
        return " ".join(raw[header.end():final.start()].split()) if header and final else ""


class Framed(Game):
    """Framed #1234 / 🎥 🟥 🟥 🟩 ⬛ ⬛ ⬛ — score is guesses used, 7 = failed."""

    key = "framed"
    name = "Framed"
    emoji = "🎬"
    url = "https://framed.wtf"
    higher_is_better = False
    records = False

    _header = re.compile(r"^\s*Framed\s+#\s*([\d,]+)\s*$", re.M)
    _squares = re.compile(r"[🟥🟩⬛🟨]")
    FAIL = 7

    def parse(self, text: str, today: date) -> Result | None:
        header = self._header.search(text)
        if not header:
            return None
        rest = text[header.end():]
        grid = next((line for line in rest.splitlines() if "🎥" in line), None)
        if grid is None:
            return None
        squares = self._squares.findall(grid)
        if not squares:
            return None
        number = header.group(1).replace(",", "")
        if "🟩" in squares:
            score = squares.index("🟩") + 1
            display = f"{score}/6"
        else:
            score = self.FAIL
            display = "X/6"
        return Result(
            game=self.key,
            puzzle=number,
            puzzle_label=f"#{number}",
            score=score,
            display=display,
        )


class TimeGuessr(Game):
    """TimeGuessr #1224 — 41,295/50,000 (five rounds follow)."""

    key = "timeguessr"
    name = "TimeGuessr"
    emoji = "🌍"
    url = "https://timeguessr.com/play?mode=daily"
    higher_is_better = True

    _header = re.compile(r"TimeGuessr\s+#\s*([\d,]+)\s*[—–-]\s*([\d,]+)\s*/\s*([\d,]+)", re.I)

    def parse(self, text: str, today: date) -> Result | None:
        m = self._header.search(text)
        if not m:
            return None
        number = m.group(1).replace(",", "")
        score = int(m.group(2).replace(",", ""))
        return Result(self.key, number, f"#{number}", score, f"{m.group(2)}/{m.group(3)}")

    def detail(self, raw: str) -> str:
        return " · ".join(re.findall(r"🏆\s*([\d,]+)", raw))  # each round's points


class ColorDaily(Game):
    """Color Daily — Oct 7 / [Day 2] / 43.82/50 🟨🟨🟨🟧🟩 (dialed.gg).

    Keyed by the date in the header, which every share has ("Day N" is sometimes missing).
    Scores have two decimals, so they're stored in hundredths to keep 43.82 vs 43.80 distinct.
    """

    key = "color"
    name = "Color Daily"
    emoji = "🎨"
    url = "https://dialed.gg/color"
    higher_is_better = True
    scale = 100

    _header = re.compile(r"Color Daily\s*[—–-]\s*([A-Za-z]+)\.?\s+(\d{1,2})\b", re.I)
    _score = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2})?)\s*/\s*50\b", re.M)

    def parse(self, text: str, today: date) -> Result | None:
        header = self._header.search(text)
        score = self._score.search(text)
        if not header or not score:
            return None
        month = _MONTHS.get(header.group(1).lower())
        day = month and _infer_date(month, int(header.group(2)), today)
        if not day:
            return None
        value = score.group(1)
        return Result(
            game=self.key,
            puzzle=day.isoformat(),
            puzzle_label=f"{calendar.month_name[day.month]} {day.day}",
            score=round(float(value) * 100),
            display=f"{float(value):.2f}/50",
        )

    def detail(self, raw: str) -> str:
        score = self._score.search(raw)
        line = raw[score.end():].split("\n", 1)[0] if score else ""
        return "".join(re.findall(r"[🟥🟧🟨🟩🟦🟪⬛⬜]", line))


class Episode(Game):
    """Episode #215 / 📺 🟥 🟩 ⬛ … (10 squares) — weekly, from the Framed makers. Score is guesses
    used, 11 = failed. A new puzzle starts every Monday: #1 was 2022-09-05 (from episode.wtf's code)."""

    key = "episode"
    name = "Episode"
    emoji = "📺"
    url = "https://episode.wtf"
    higher_is_better = False
    days_per_puzzle = 7
    records = False

    _header = re.compile(r"^\s*Episode\s+#\s*([\d,]+)\s*$", re.M)
    _squares = re.compile(r"[🟥🟩⬛🟨]")
    FIRST = date(2022, 9, 5)
    GUESSES = 10
    FAIL = 11

    def parse(self, text: str, today: date) -> Result | None:
        header = self._header.search(text)
        if not header:
            return None
        grid = next((line for line in text[header.end():].splitlines() if "📺" in line), None)
        squares = self._squares.findall(grid or "")
        if not squares:
            return None
        number = header.group(1).replace(",", "")
        if "🟩" in squares:
            score = squares.index("🟩") + 1
            display = f"{score}/{self.GUESSES}"
        else:
            score, display = self.FAIL, f"X/{self.GUESSES}"
        return Result(self.key, number, f"#{number}", score, display)

    def puzzle_day(self, puzzle: str) -> date | None:
        return self.FIRST + timedelta(weeks=int(puzzle) - 1) if puzzle.isdigit() else None


class Plotwords(Game):
    """Plotwords #1554 / Clues used: 3/10 — fewer clues is better. The clue count varies by puzzle."""

    key = "plotwords"
    name = "Plotwords"
    emoji = "📝"
    url = "https://plotwords.com/daily"
    higher_is_better = False
    records = False

    _header = re.compile(r"^\s*Plotwords\s+#\s*([\d,]+)\s*$", re.M | re.I)
    _clues = re.compile(r"Clues used:\s*(\d+)\s*/\s*(\d+)", re.I)

    def parse(self, text: str, today: date) -> Result | None:
        header = self._header.search(text)
        clues = header and self._clues.search(text, header.end())
        if not clues:
            return None
        number = header.group(1).replace(",", "")
        used, total = clues.groups()
        return Result(self.key, number, f"#{number}", int(used), f"{used}/{total}")


class Krillion(Game):
    """Krillion #133 🦐 / 225 / 🐟🐟🫧🐟🫧🏮🐟 — seven prompts, rarer answers score more (max 700).
    Searched, not anchored: people paste it with stray characters in front, or twice."""

    key = "krillion"
    name = "Krillion"
    emoji = "🦐"
    url = "https://krillion.io"
    higher_is_better = True

    _share = re.compile(r"Krillion\s+#\s*([\d,]+)[^\n]*\n\s*([\d,]+)\s*$", re.M | re.I)

    def parse(self, text: str, today: date) -> Result | None:
        m = self._share.search(text)
        if not m:
            return None
        number, score = m.group(1).replace(",", ""), int(m.group(2).replace(",", ""))
        return Result(self.key, number, f"#{number}", score, str(score))

    def detail(self, raw: str) -> str:
        m = self._share.search(raw)
        grid = m and re.match(r"\s*([^\sA-Za-z0-9]+)", raw[m.end():])
        return grid.group(1) if grid else ""


class Noillirk(Game):
    """Noillirk 🎈 The Daily Climb · No. 68 · 7,363m / 🟦🟥🟩… — Krillion's sibling; higher climb wins.

    From 10,000m up the game switches to whole kilometres ("11 km"); those are stored as metres
    (11000) so they rank above any metre score, and shown the way the game shows them.
    """

    key = "noillirk"
    name = "Noillirk"
    emoji = "🎈"
    url = "https://playdaily.org/noillirk"
    higher_is_better = True

    _share = re.compile(r"Noillirk\b[^\n]*?No\.\s*([\d,]+)\s*·\s*([\d,.]+)\s*(km|m)\b", re.I)

    def parse(self, text: str, today: date) -> Result | None:
        m = self._share.search(text)
        if not m:
            return None
        number, amount, unit = m.group(1).replace(",", ""), float(m.group(2).replace(",", "")), m.group(3).lower()
        if unit == "km":
            return Result(self.key, number, f"#{number}", round(amount * 1000), f"{amount:g} km")
        return Result(self.key, number, f"#{number}", round(amount), f"{round(amount):,}m")

    def detail(self, raw: str) -> str:
        m = self._share.search(raw)
        grid = m and re.search(r"[🟥🟧🟨🟩🟦🟪⬛⬜]+", raw[m.end():])
        return grid.group(0) if grid else ""


GAMES: list[Game] = [MapTap(), Framed(), TimeGuessr(), ColorDaily(), Episode(), Plotwords(), Krillion(), Noillirk()]
GAMES_BY_KEY = {g.key: g for g in GAMES}


def parse_any(text: str, today: date) -> Result | None:
    for game in GAMES:
        result = game.parse(text, today)
        if result:
            return result
    return None
