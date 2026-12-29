"""SM-2 spaced repetition (Wozniak, 1990)."""
from datetime import date, timedelta


def quality(correct: bool, duration_ms: int, length: int) -> int:
    """Correct answers score 3-5 by typing time; wrong answers score 1."""
    if not correct:
        return 1
    per_char = duration_ms / max(length, 1)
    return 5 if per_char < 700 else 4 if per_char < 1500 else 3


def sm2(ease: float, interval: float, reps: int, q: int, today: date) -> dict:
    if q < 3:
        reps, interval = 0, 0          # stays due today, so it returns within the same session
    else:
        interval = 1 if reps == 0 else 6 if reps == 1 else round(interval * ease)
        reps += 1
    ease = max(1.3, ease + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    return {"ease": round(ease, 3), "interval_days": interval, "repetitions": reps,
            "due_date": (today + timedelta(days=interval)).isoformat()}
