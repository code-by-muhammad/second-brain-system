"""Links between the documents lead somewhere, and every release has its notes and its line in the changelog."""
from pathlib import Path
import re
import tomllib

import pytest

SOURCE=Path(__file__).resolve().parents[1]
DOCUMENTS=sorted([*SOURCE.glob('*.md'),*(SOURCE/'docs').glob('*.md')])


def anchors(path):
    headings=re.findall(r'(?m)^#{1,6} (.+?)\s*$',path.read_text(encoding='utf-8'))
    return {re.sub(r'[^\w\- ]','',re.sub(r'\[([^\]]*)\]\([^)]*\)',r'\1',heading).lower()).replace(' ','-') for heading in headings}


@pytest.mark.parametrize('path',DOCUMENTS,ids=lambda path:path.name)
def test_every_relative_link_leads_to_a_file_and_a_heading(path):
    text=re.sub(r'(?s)```.*?```|`[^`\n]*`','',path.read_text(encoding='utf-8'));broken=[]
    for target in re.findall(r'\]\(([^)\s]+)\)',text):
        if re.match(r'[a-z]+:',target):continue
        name,_,anchor=target.partition('#');file=(path.parent/name).resolve() if name else path
        if not file.is_file() or anchor and anchor not in anchors(file):broken.append(target)
    assert broken==[]


def test_the_version_of_this_checkout_has_notes_and_a_line_in_the_changelog():
    version='v'+tomllib.loads((SOURCE/'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    assert (SOURCE/'docs'/('RELEASE-'+version+'.md')).is_file()
    assert re.search(r'(?m)^## '+re.escape(version)+' ',(SOURCE/'CHANGELOG.md').read_text(encoding='utf-8'))
