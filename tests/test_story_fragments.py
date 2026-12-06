import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from story_fragments import StoryFragments


class FragmentTests(unittest.TestCase):
    def test_wrapped_line_not_present_as_break_in_html(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'missing.jsonl'
            fragment = '会えば、新たな力に目覚めるでしょう！'
            p.write_text(json.dumps({'text': fragment}) + '\n', encoding='utf8')
            reader = StoryFragments(p)
            self.assertEqual(reader.poll(), [])
            full = 'フィレンツェのある人物に' + fragment
            reader.observe(full)
            self.assertEqual(reader.poll(), [(fragment, full)])
            self.assertEqual(reader.poll(), [])

    def test_unrelated_text_and_partial_record_not_translated(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'missing.jsonl'; p.touch()
            reader = StoryFragments(p); reader.observe('次の街に行きましょう')
            record = json.dumps({'text': '次の街に'}) + '\n'
            p.write_text(record[:-2], encoding='utf8')
            self.assertEqual(reader.poll(), [])
            with p.open('a', encoding='utf8') as f: f.write(record[-2:])
            self.assertEqual(reader.poll(), [('次の街に', '次の街に行きましょう')])
            with p.open('a', encoding='utf8') as f: f.write(json.dumps({'text': '知らない人の発言'}) + '\n')
            self.assertEqual(reader.poll(), [])
