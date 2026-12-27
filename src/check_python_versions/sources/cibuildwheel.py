"""Extract explicitly selected Python versions from cibuildwheel options."""

import re
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import yaml
from tomlkit import load

from .base import Source
from .github import GHA_WORKFLOW_GLOB
from .pyproject import PYPROJECT_TOML, traverse
from ..utils import FileOrFilename, file_name, open_file
from ..versions import SortedVersionList, Version


BUILD_TAG = re.compile(r'(cp|pp)([23])([0-9]+)t?')
PLATFORMS = ('linux', 'macos', 'windows', 'android', 'ios', 'pyodide')
SCOPED_OPTIONS = (*PLATFORMS, 'overrides')
STANDALONE_CONFIGS = ('cibuildwheel.toml', '.cibuildwheel.toml')


def split_selectors(value: Any) -> list[str] | None:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return None
    if not all(isinstance(s, str) for s in value):
        return None
    if any('${{' in s or '{' in s or '}' in s for s in value):
        return None
    return [pattern for entry in value for pattern in entry.split()]


def select_versions(build: Any, skip: Any) -> SortedVersionList | None:
    builds = split_selectors(build)
    skips = split_selectors(skip)
    if builds is None or skips is None:
        return None

    versions = set()
    for pattern in builds:
        tag, separator, platform = pattern.partition('-')
        match = BUILD_TAG.fullmatch(tag)
        if not (match and separator and platform):
            # An open-ended interpreter selector needs a build catalog.
            return None
        if any(covers_build(skip_pattern, tag, platform)
               for skip_pattern in skips):
            continue
        impl, major, minor = match.groups()
        versions.add(Version('PyPy' if impl == 'pp' else '',
                             int(major), int(minor)))
    return sorted(versions) or None


def covers_build(skip: str, tag: str, platform: str) -> bool:
    """Identify skips that cover the entire build selector."""
    if skip in ('*', tag + '-' + platform):
        return True
    if not any(char in platform for char in '*?['):
        return fnmatchcase(f'{tag}-{platform}', skip)
    if fnmatchcase(tag, skip) and skip.endswith('*'):
        return True
    skip_tag, _, skip_platform = skip.partition('-')
    if not fnmatchcase(tag, skip_tag):
        return False
    if skip_platform == platform:
        return True
    prefix = skip_platform.removesuffix('*')
    return (
        skip_platform.endswith('*')
        and not any(char in prefix for char in '*?[')
        and platform.startswith(prefix)
    )


def read_options(filename: FileOrFilename) -> dict[str, Any]:
    with open_file(filename) as fp:
        options = traverse(load(fp), 'tool.cibuildwheel')
    return options if isinstance(options, dict) else {}


def get_toml_versions(filename: FileOrFilename) -> SortedVersionList | None:
    options = read_options(filename)
    if any(key in options for key in SCOPED_OPTIONS):
        return None
    return select_versions(options.get('build', ''), options.get('skip', ''))


def get_workflow_versions(
    filename: FileOrFilename,
) -> SortedVersionList | None:
    with open_file(filename) as fp:
        workflow = yaml.safe_load(fp)
    if not isinstance(workflow, dict):
        return None

    versions: set[Version] = set()
    for job in workflow.get('jobs', {}).values():
        for step in job.get('steps', ()):
            action = step.get('uses', '')
            if not action.startswith('pypa/cibuildwheel@'):
                continue
            inputs = step.get('with') or {}
            package = inputs.get('package') or inputs.get('package-dir') or '.'
            if (package != '.' or inputs.get('config-file')
                    or inputs.get('only')):
                continue
            env = {
                **(workflow.get('env') or {}),
                **(job.get('env') or {}),
                **(step.get('env') or {}),
            }
            if 'CIBW_BUILD' not in env:
                continue
            if any(f'CIBW_{key}_{platform.upper()}' in env
                   for key in ('BUILD', 'SKIP') for platform in PLATFORMS):
                continue
            skip = env.get('CIBW_SKIP', '')
            if 'CIBW_SKIP' not in env:
                directory = Path(file_name(filename)).parent.parent.parent
                if any((directory / config).is_file()
                       for config in STANDALONE_CONFIGS):
                    continue
                project = directory / PYPROJECT_TOML
                if project.is_file():
                    options = read_options(str(project))
                    if any(key in options for key in SCOPED_OPTIONS):
                        continue
                    skip = options.get('skip', '')
            versions.update(select_versions(env['CIBW_BUILD'], skip) or ())
    return sorted(versions) or None


CibuildwheelToml = Source(
    title='- cibuildwheel',
    filename=PYPROJECT_TOML,
    extract=get_toml_versions,
    check_pypy_consistency=False,
    has_upper_bound=True,
    informational=True,
)

CibuildwheelWorkflow = Source(
    title='- cibuildwheel workflow',
    filename=GHA_WORKFLOW_GLOB,
    extract=get_workflow_versions,
    check_pypy_consistency=False,
    has_upper_bound=True,
    informational=True,
)
