import pytest

from check_python_versions.cli import check_versions, find_sources
from check_python_versions.sources.cibuildwheel import (
    get_workflow_versions,
    select_versions,
)


@pytest.mark.parametrize(('build', 'skip', 'expected'), [
    (['cp310-*', 'cp311-*', 'cp311-win*'], 'cp310-*', ['3.11']),
    ('cp310-* pp310-* cp313t-*', 'p[p]*', ['3.10', '3.13']),
    ('cp310-win_amd64 cp310-manylinux_x86_64', '*-win_*', ['3.10']),
    ('cp310-win*', 'cp310-win_*', ['3.10']),
    ('cp310-win_*', 'cp3??-win*', None),
    ('cp310-win_amd64', '*-win_?md64', None),
    ('cp310-win*', '*-win*', None),
    ('cp310-*', '*', None),
    ('cp310-*', 'cp310-*', None),
    ('cp310-*', 'cp311-*', ['3.10']),
    ('pp310-*', '', ['PyPy3.10']),
    ('cp310-* cp3??-*', '', None),
    ('*-win*', 'cp39-*', None),
    ('', 'cp39-*', None),
    ([], [], None),
    ('cp11-*', '', None),
    ('cp310', '', None),
    ('cp{310,311}-*', '', None),
    ('cp310-*', '${{ matrix.skip }}', None),
    ('cp310-*', 42, None),
    ('cp310-*', [42], None),
])
def test_selector_versions(build, skip, expected):
    versions = select_versions(build, skip)
    assert (list(map(str, versions)) if versions else None) == expected


def test_toml_is_informational(tmp_path, capsys):
    project = tmp_path / 'pyproject.toml'
    project.write_text(
        '[project]\n'
        'classifiers = ["Programming Language :: Python :: 3.10"]\n'
        '[tool.cibuildwheel]\n'
        'build = ["cp310-*", "cp311-*"]\n'
        'skip = ["cp310-*"]\n'
    )
    assert check_versions(str(tmp_path))
    assert '- cibuildwheel says: 3.11' in capsys.readouterr().out
    assert [source.title for source in find_sources(
        str(tmp_path), supports_update=True
    )] == ['pyproject.toml']


def test_toml_only(tmp_path):
    (tmp_path / 'pyproject.toml').write_text(
        '[tool.cibuildwheel]\nbuild = "cp311-*"\n'
    )
    assert check_versions(str(tmp_path))


def test_requires_python_and_cibuildwheel(tmp_path):
    (tmp_path / 'pyproject.toml').write_text(
        '[project]\nrequires-python = ">=3.10"\n'
        '[tool.cibuildwheel]\nbuild = "cp311-*"\n'
    )
    assert check_versions(str(tmp_path))


def test_toml_platform_specific_selectors_are_ambiguous(tmp_path):
    (tmp_path / 'pyproject.toml').write_text(
        '[tool.cibuildwheel]\nbuild = "cp311-*"\n'
        '[tool.cibuildwheel.linux]\nskip = "*"\n'
    )
    assert find_sources(str(tmp_path)) == []


def test_workflow_selectors(tmp_path):
    workflows = tmp_path / '.github' / 'workflows'
    workflows.mkdir(parents=True)
    (workflows / 'wheels.yml').write_text('''
env:
  CIBW_BUILD: cp38-*
jobs:
  wheels:
    env:
      CIBW_BUILD: cp310-* cp311-*
    steps:
      - run: echo ignored
        env:
          CIBW_BUILD: cp39-*
      - uses: pypa/cibuildwheel@v3
      - uses: pypa/cibuildwheel@v3
        env:
          CIBW_BUILD: cp312-* cp313-*
          CIBW_SKIP: '*'
      - uses: pypa/cibuildwheel@v3
        with:
          package-dir: subproject
        env:
          CIBW_BUILD: cp314-*
      - uses: pypa/cibuildwheel@v3
        with:
          only: cp315-manylinux_x86_64
        env:
          CIBW_BUILD: cp315-*
      - uses: pypa/cibuildwheel@v3
        env:
          CIBW_SKIP_LINUX: '*'
      - uses: pypa/cibuildwheel@v3
        env:
          CIBW_BUILD: cp313-*
          CIBW_SKIP: ''
''')
    (tmp_path / 'pyproject.toml').write_text(
        '[tool.cibuildwheel]\nskip = ["cp311-*"]\n'
    )
    sources = find_sources(str(tmp_path))
    assert [source.title for source in sources] == ['- cibuildwheel workflow']
    assert list(map(str, sources[0].versions)) == ['3.10', '3.13']


@pytest.mark.parametrize('contents', [
    '',
    'jobs: {wheels: {steps: [{uses: "pypa/cibuildwheel@v3"}]}}',
])
def test_workflow_without_selectors(tmp_path, contents):
    workflow = tmp_path / 'wheels.yml'
    workflow.write_text(contents)
    assert get_workflow_versions(str(workflow)) is None


@pytest.mark.parametrize(('config', 'contents', 'reported'), [
    (None, None, True),
    ('pyproject.toml', '[tool.cibuildwheel.linux]\nskip = "*"\n', False),
    ('cibuildwheel.toml', 'skip = "*"\n', False),
])
def test_workflow_with_optional_project_config(tmp_path, config, contents,
                                               reported):
    workflows = tmp_path / '.github' / 'workflows'
    workflows.mkdir(parents=True)
    workflow = workflows / 'wheels.yml'
    workflow.write_text('''
jobs:
  wheels:
    steps:
      - uses: pypa/cibuildwheel@v3
        env:
          CIBW_BUILD: cp311-*
''')
    if config:
        (tmp_path / config).write_text(contents)
    versions = get_workflow_versions(str(workflow))
    assert (versions is not None) == reported
