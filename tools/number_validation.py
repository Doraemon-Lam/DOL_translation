"""Conservative number comparison for Japanese/Chinese game text."""
import re
import unicodedata

DIGITS = dict(zip('零〇一二三四五六七八九两', (0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 2)))
UNITS = {'十': 10, '百': 100, '千': 1000}
COUNT = re.compile(r'[零〇一二三四五六七八九两十百千]+(?=\s*(?:分钟|小時|小时|秒|分|天|日|個|个|回|次|人|枚|艘|隻|只|件|级|級|年|月|%))')


def chinese_integer(text):
    if not any(c in UNITS for c in text):
        return int(''.join(str(DIGITS[c]) for c in text))
    total, digit = 0, None
    for c in text:
        if c in DIGITS: digit = DIGITS[c]
        else:
            total += (1 if digit is None else digit) * UNITS[c]
            digit = None
    return total + (digit or 0)


def numbers(text, allowed_chinese=None):
    text = unicodedata.normalize('NFKC', text)
    def convert(match):
        value = str(chinese_integer(match.group()))
        return value if allowed_chinese is None or value in allowed_chinese else match.group()
    text = COUNT.sub(convert, text)
    return sorted(re.findall(r'\d+', text))


def same_numbers(source, target):
    expected = numbers(source)
    # Chinese idioms such as 下一個/一个目标 are normal prose, not newly
    # introduced Arabic numbers. Convert only values present in the source;
    # changed or omitted quantities still fail to match the expected multiset.
    return expected == numbers(target, set(expected))
