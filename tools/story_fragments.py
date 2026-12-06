"""Match actual render fragments only to color-filtered observed story text."""
from collections import deque
import json
import re


def compact(text):
    return text.replace('\r', '').replace('\n', '').lstrip('：:')


class StoryFragments:
    def __init__(self, path):
        self.path = path
        self.offset = max(0, path.stat().st_size - 262144) if path.exists() else 0
        self.contexts = deque(maxlen=100)
        self.fragments = deque(maxlen=512)
        self.emitted = set()

    def observe(self, text):
        if text not in self.contexts: self.contexts.append(text)

    def poll(self):
        if self.path.exists():
            if self.path.stat().st_size < self.offset: self.offset = 0
            with self.path.open('rb') as f:
                f.seek(self.offset)
                while True:
                    start = f.tell(); line = f.readline()
                    if not line.endswith(b'\n'): f.seek(start); break
                    try: text = json.loads(line.decode('utf-8')).get('text', '')
                    except (ValueError, UnicodeError, AttributeError): continue
                    if isinstance(text, str) and text not in self.fragments:
                        self.fragments.append(text)
                self.offset = f.tell()
        matches = []
        for fragment in self.fragments:
            key = compact(fragment)
            if (fragment in self.emitted or len(key) < 4
                or not re.search(r'[\u3041-\u3096\u30a1-\u30fa]', key)): continue
            for context in reversed(self.contexts):
                whole = compact(context)
                if key != whole and key in whole:
                    matches.append((fragment, context)); self.emitted.add(fragment); break
        return matches
