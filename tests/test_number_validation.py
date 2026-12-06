import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from number_validation import same_numbers
import story_subtitles
from test_auto_quest import Response
from unittest.mock import patch
import json


class NumberTests(unittest.TestCase):
    def test_next_objective_story_does_not_invent_digit_one(self):
        source = 'クエスト「サルの生態調査」の次の目標はリスボンの調教師です。'
        answer = '任务《猴子的生态调查》的下一个目标是里斯本的驯兽师。'
        response = Response({'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({'full': answer, 'lines': [answer]})}}]})
        with patch('urllib.request.urlopen', return_value=response):
            self.assertEqual(story_subtitles.translate(source, 'test'), (answer, [answer]))

    def test_equivalent_chat_numbers(self):
        self.assertTrue(same_numbers('あと5分w', '还有五分钟哈哈'))
        self.assertTrue(same_numbers('あと５分', '还有5分钟'))
        self.assertTrue(same_numbers('15日以内', '十五天以内'))
        self.assertTrue(same_numbers('次の目標はリスボンの調教師です。', '下一个目标是里斯本的驯兽师。'))
        self.assertTrue(same_numbers('あと5分', '下一个任务还有五分钟'))
        self.assertFalse(same_numbers('次の目標です', '下1个目标'))

    def test_changed_missing_repeated_and_name_digits(self):
        for target in ('还有六分钟', '还有一会儿', '5分钟和5分钟'):
            self.assertFalse(same_numbers('あと5分', target))
        self.assertFalse(same_numbers('player01 あと5分', 'player1 还有5分钟'))
        self.assertTrue(same_numbers('一郎 あと5分', '一郎还有5分钟'))

    def test_story_translation_accepts_equivalent_but_rejects_changed(self):
        for n, valid in [('五', True), ('六', False)]:
            obj = {'full': '还有'+n+'分钟', 'lines': ['还有'+n+'分钟']}
            response = Response({'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(obj)}}]})
            with patch('urllib.request.urlopen', return_value=response):
                if valid:
                    self.assertEqual(story_subtitles.translate('あと5分w', 'test')[0], '还有五分钟')
                else:
                    with self.assertRaises(ValueError): story_subtitles.translate('あと5分w', 'test')
