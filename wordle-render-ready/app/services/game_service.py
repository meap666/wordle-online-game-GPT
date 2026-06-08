from collections import Counter
from app.core.constants import GameConfig
from app.core.exceptions import Result


def normalize_guess(guess_word: str) -> str:
    return str(guess_word or "").strip().upper()


def check_wordle_guess(target_word: str, guess_word: str) -> Result:
    """Wordle 判定：green=字母位置正確，yellow=字母存在但位置錯，gray=不存在。"""
    target = normalize_guess(target_word)
    guess = normalize_guess(guess_word)

    if len(guess) != GameConfig.WORD_LENGTH:
        return Result.failure(GameConfig.MSG_INVALID_LENGTH)
    if not guess.isalpha():
        return Result.failure("單字只能包含英文字母")
    if guess not in GameConfig.VALID_WORDS:
        return Result.failure(GameConfig.MSG_INVALID_WORD)
    if len(target) != GameConfig.WORD_LENGTH:
        return Result.failure("題目資料錯誤，請重新開始遊戲")

    details = [{"letter": char, "status": "gray"} for char in guess]
    remaining = Counter()

    for i, char in enumerate(guess):
        if char == target[i]:
            details[i]["status"] = "green"
        else:
            remaining[target[i]] += 1

    for i, char in enumerate(guess):
        if details[i]["status"] == "green":
            continue
        if remaining[char] > 0:
            details[i]["status"] = "yellow"
            remaining[char] -= 1

    is_correct = guess == target
    return Result.success({
        "guess": guess,
        "is_correct": is_correct,
        "details": details,
        "message": GameConfig.MSG_CORRECT if is_correct else GameConfig.MSG_WRONG,
    })
