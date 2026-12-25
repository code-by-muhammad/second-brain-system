"""The kept search test: what it counts, and that a question without an expected note is refused."""
import asyncio
import json
from types import SimpleNamespace

import pytest

import brain_eval


def test_it_reports_the_place_of_the_expected_note_and_the_time(tmp_path):
    answers = {'one': ['a/right.md', 'a/other.md'], 'two': ['x.md', 'y.md', 'z.md', 'a/right-too.md'], 'three': ['x.md']}
    asked = []

    async def ask(tool, arguments):
        asked.append((tool, arguments['english_query']))
        return {'results': [{'path': path} for path in answers[arguments['query']]]}

    questions = tmp_path / 'questions.json'
    questions.write_text(json.dumps([{'group': 'new', 'query': 'one', 'english_query': 'uno', 'expect': ['a/right']},
                                     {'group': 'new', 'query': 'two', 'expect': ['b/', 'a/right']},
                                     {'group': 'old', 'query': 'three', 'expect': ['a/right']}]), encoding='utf-8')
    report = asyncio.run(brain_eval.measure(ask, brain_eval.load(questions)))
    assert [row['rank'] for row in report['answers']] == [1, 4, None]
    assert (report['questions'], report['found'], report['in_top_3']) == (3, 2, 1)
    assert report['groups'] == {'new': {'questions': 2, 'found': 2, 'in_top_3': 1}, 'old': {'questions': 1, 'found': 0, 'in_top_3': 0}}
    assert set(report['seconds']) == {'median', 'p95', 'slowest'} and asked[0] == ('brain_search', 'uno')


def test_the_median_of_an_even_number_lies_between_the_two_in_the_middle(monkeypatch):
    async def ask(tool, arguments):
        return {'results': []}

    monkeypatch.setattr(brain_eval, 'time', SimpleNamespace(monotonic=iter([0, 1, 2, 11]).__next__))
    report = asyncio.run(brain_eval.measure(ask, [{'query': 'one', 'expect': ['a']}, {'query': 'two', 'expect': ['b']}]))
    assert report['seconds'] == {'median': 5, 'p95': 9, 'slowest': 9}
    monkeypatch.setattr(brain_eval, 'time', SimpleNamespace(monotonic=iter([moment for n in range(1, 21) for moment in (0, n)]).__next__))
    assert asyncio.run(brain_eval.measure(ask, [{'query': 'one', 'expect': ['a']}] * 20))['seconds'] == {'median': 10.5, 'p95': 19, 'slowest': 20}


@pytest.mark.parametrize('rows', [[], [{'query': 'one', 'expect': []}], [{'query': ' ', 'expect': ['a']}], [{'query': 'one', 'expect': ['']}],
                                  [{'query': 'one', 'expect': ['a'], 'group': ['new']}], [{'query': 'one', 'expect': ['a'], 'english_query': None}]])
def test_a_list_that_can_not_fail_is_refused(tmp_path, rows):
    questions = tmp_path / 'questions.json'
    questions.write_text(json.dumps(rows), encoding='utf-8')
    with pytest.raises(ValueError):
        brain_eval.load(questions)
