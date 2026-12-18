import re
from pathlib import Path

import pytest
import yaml

from clean_runtimes import clean_conda_env, load_excludes


def write_yaml(tmp_path: Path, name: str, data: dict) -> Path:
    """Helper for writing YAML files in tests."""
    path = tmp_path / name
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, default_flow_style=False),
        encoding='utf-8',
    )
    return path

def make_excludes(tmp_path: Path, exact=None, regex=None):
    """Helper for creating an excludes file and loading it."""
    data = {}
    if exact is not None:
        data["exact"] = exact
    if regex is not None:
        data["regex"] = regex

    excludes_path = write_yaml(tmp_path, "excludes.yml", data)
    return load_excludes(excludes_path)

def make_env(tmp_path: Path, env: dict) -> Path:
    """Helper for writing conda environment file."""
    return write_yaml(tmp_path, "environment.yml", env)


@pytest.mark.parametrize(
    "dependency",
    [
        "azureml-synapse",
        "azureml-synapse==0.0.1",
        "azureml-synapse=0.0.1",
        "azureml-synapse=0.0.1=py310_0",
        "conda-forge::azureml-synapse=0.0.1",
        "azureml-synapse[extra]==0.0.1",
        "azureml_synapse==0.0.1",
        "AZUREML-SYNAPSE==0.0.1",
    ],
)
def test_exact_package_name_removes_versioned_dependencies(tmp_path, dependency):
    excludes = make_excludes(tmp_path, exact=["azureml-synapse"])
    env = {"dependencies": [dependency]}
    env_path = make_env(tmp_path, env)

    cleaned = clean_conda_env(env_path, excludes)

    assert cleaned["dependencies"] == []


def test_exact_package_name_does_not_remove_similar_package(tmp_path):
    excludes = make_excludes(tmp_path, exact=["azureml-synapse"])
    env = {"dependencies": ["azureml-synapse-tools==0.0.1"]}
    env_path = make_env(tmp_path, env)

    cleaned = clean_conda_env(env_path, excludes)

    assert cleaned["dependencies"] == ["azureml-synapse-tools==0.0.1"]


def test_exact_full_spec_still_matches_full_spec(tmp_path):
    excludes = make_excludes(tmp_path, exact=["foo==1.0"])
    env = {"dependencies": ["foo==1.0", "foo==2.0"]}
    env_path = make_env(tmp_path, env)

    cleaned = clean_conda_env(env_path, excludes)

    assert cleaned["dependencies"] == ["foo==2.0"]


def test_exact_package_name_applies_to_pip_list(tmp_path):
    excludes = make_excludes(tmp_path, exact=["azureml-synapse"])
    env = {
        "dependencies": [
            {
                "pip": [
                    "azureml-synapse==0.0.1",
                    "requests==2.31.0",
                ]
            }
        ]
    }
    env_path = make_env(tmp_path, env)

    cleaned = clean_conda_env(env_path, excludes)

    assert cleaned["dependencies"] == [{"pip": ["requests==2.31.0"]}]



class TestLoadExcludes:
    def test_empty_file_returns_empty_excludes(self, tmp_path):
        path = tmp_path / "excludes.yml"
        path.write_text("", encoding='utf-8')

        exact, regex = load_excludes(path)

        assert exact == set()
        assert regex is None

    def test_null_file_returns_empty_excludes(self, tmp_path):
        path = tmp_path / "excludes.yml"
        path.write_text("null", encoding='utf-8')

        exact, regex = load_excludes(path)

        assert exact == set()
        assert regex is None

    def test_missing_sections_returns_empty_excludes(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"other": "value"})

        exact, regex = load_excludes(path)

        assert exact == set()
        assert regex is None

    def test_null_sections_are_treated_as_empty(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"exact": None, "regex": None})

        exact, regex = load_excludes(path)

        assert exact == set()
        assert regex is None

    def test_empty_exact_and_regex_sections(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"exact": [], "regex": []})

        exact, regex = load_excludes(path)

        assert exact == set()
        assert regex is None

    def test_exact_section_returns_set(self, tmp_path):
        path = write_yaml(
            tmp_path,
            "excludes.yml",
            {"exact": ["foo", "bar==1.0", "foo"]},
        )

        exact, regex = load_excludes(path)

        assert isinstance(exact, set)
        assert exact == {"foo", "bar==1.0"}
        assert regex is None

    def test_exact_section_ignores_null_items(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"exact": [None, "foo"]})

        exact, _ = load_excludes(path)

        assert exact == {"foo"}

    def test_exact_section_converts_non_string_items_to_string(self, tmp_path):
        # Dots in names get converted to -
        path = write_yaml(tmp_path, "excludes.yml", {"exact": [0, 1, 2.0]})

        exact, _ = load_excludes(path)

        assert exact == {"0", "1", "2-0"}

    def test_exact_section_accepts_scalar_value(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"exact": "foo"})

        exact, _ = load_excludes(path)

        assert exact == {"foo"}

    def test_regex_section_returns_compiled_regex(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"regex": ["^foo-"]})

        exact, regex = load_excludes(path)

        assert exact == set()
        assert isinstance(regex, re.Pattern)
        assert regex.search("foo-1.0")
        assert not regex.search("bar")

    def test_regex_section_uses_or_logic(self, tmp_path):
        path = write_yaml(
            tmp_path,
            "excludes.yml",
            {"regex": ["^alpha-", "beta$", "^gamma$"]},
        )

        _, regex = load_excludes(path)

        assert regex.search("alpha-1.0")
        assert regex.search("x-beta")
        assert regex.search("gamma")
        assert not regex.search("delta")

    def test_regex_section_preserves_internal_alternation(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"regex": ["foo|bar", "baz"]})

        _, regex = load_excludes(path)

        assert regex.search("foo")
        assert regex.search("bar")
        assert regex.search("baz")
        assert not regex.search("qux")

    def test_regex_section_ignores_empty_and_null_patterns(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"regex": [None, ""]})

        _, regex = load_excludes(path)

        assert regex is None

    def test_regex_section_accepts_scalar_value(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"regex": "foo"})

        _, regex = load_excludes(path)

        assert regex.search("foo")
        assert not regex.search("bar")

    def test_regex_section_supports_escaped_literal_dot(self, tmp_path):
        path = write_yaml(tmp_path, "excludes.yml", {"regex": [r"foo==1\.0"]})

        _, regex = load_excludes(path)

        assert regex.search("foo==1.0")
        assert not regex.search("foo==1X0")

    def test_load_excludes_returns_both_exact_and_regex(self, tmp_path):
        path = write_yaml(
            tmp_path,
            "excludes.yml",
            {
                "exact": ["foo"],
                "regex": ["^bar-"],
            },
        )

        exact, regex = load_excludes(path)

        assert exact == {"foo"}
        assert isinstance(regex, re.Pattern)
        assert regex.search("bar-1.0")


class TestCleanCondaEnv:
    def test_returns_dict(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=[], regex=[])
        env_path = make_env(tmp_path, {"name": "test", "dependencies": ["foo"]})

        cleaned = clean_conda_env(env_path, excludes)

        assert isinstance(cleaned, dict)

    def test_no_excludes_leaves_environment_unchanged(self, tmp_path):
        env = {
            "name": "test",
            "dependencies": ["foo", {"pip": ["bar"]}],
        }
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, (set(), None))

        assert cleaned == env

    def test_removes_exact_top_level_dependencies(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo", "bar"])
        env = {"dependencies": ["foo", "baz", "bar", "qux"]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == ["baz", "qux"]

    def test_exact_match_is_not_substring_match(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"])
        env = {"dependencies": ["foobar", "foo"]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == ["foobar"]

    def test_removes_regex_matched_top_level_dependencies(self, tmp_path):
        excludes = make_excludes(tmp_path, regex=["^bad-"])
        env = {"dependencies": ["bad-1", "bad-2", "good"]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == ["good"]

    def test_regex_match_uses_search_semantics(self, tmp_path):
        excludes = make_excludes(tmp_path, regex=["foo"])
        env = {"dependencies": ["foo", "foo==1.0", "bar-foo"]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == []

    def test_anchored_regex_requires_full_match(self, tmp_path):
        excludes = make_excludes(tmp_path, regex=["^foo$"])
        env = {"dependencies": ["foo", "foo==1.0"]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == ["foo==1.0"]

    def test_exact_and_regex_are_both_applied_to_top_level_dependencies(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"], regex=["^bad-"])
        env = {"dependencies": ["foo", "bad-1", "good"]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == ["good"]

    def test_removes_exact_dependencies_from_pip_list(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"])
        env = {"dependencies": ["python", {"pip": ["foo", "bar"]}]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == ["python", {"pip": ["bar"]}]

    def test_removes_regex_dependencies_from_pip_list(self, tmp_path):
        excludes = make_excludes(tmp_path, regex=["^bad-"])
        env = {"dependencies": ["python", {"pip": ["bad-1", "good"]}]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == ["python", {"pip": ["good"]}]

    def test_exact_and_regex_are_both_applied_to_pip_list(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"], regex=["^bad-"])
        env = {"dependencies": [{"pip": ["foo", "bad-1", "good"]}]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == [{"pip": ["good"]}]

    def test_removes_pip_entry_if_all_pip_dependencies_are_excluded(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo", "bar"])
        env = {"dependencies": ["python", {"pip": ["foo", "bar"]}]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == ["python"]

    def test_removes_pip_entry_if_pip_list_is_empty(self, tmp_path):
        env = {"dependencies": [{"pip": []}]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, (set(), None))

        assert cleaned["dependencies"] == []

    def test_removes_pip_entry_when_pip_value_is_null(self, tmp_path):
        env = {"dependencies": [{"pip": None}]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, (set(), None))

        assert cleaned["dependencies"] == []

    def test_preserves_other_keys_in_pip_mapping(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"])
        env = {"dependencies": [{"pip": ["foo", "bar"], "note": "keep me"}]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == [{"pip": ["bar"], "note": "keep me"}]

    def test_cleans_multiple_pip_entries(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"])
        env = {
            "dependencies": [
                {"pip": ["foo", "bar"]},
                {"pip": ["foo", "baz"]},
            ]
        }
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == [
            {"pip": ["bar"]},
            {"pip": ["baz"]},
        ]

    def test_preserves_non_string_dependency_entries(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"])
        env = {"dependencies": ["foo", {"unknown": "value"}, 123]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == [{"unknown": "value"}, 123]

    def test_preserves_mappings_without_pip_key(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"])
        env = {"dependencies": [{"conda": ["foo"]}, "bar"]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        # This locks in the current behavior: only "pip" sublists are cleaned.
        assert cleaned["dependencies"] == [{"conda": ["foo"]}, "bar"]

    def test_dependency_order_is_preserved(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"])
        env = {"dependencies": ["zeta", "foo", "alpha", "beta"]}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned["dependencies"] == ["zeta", "alpha", "beta"]

    def test_missing_dependencies_key_is_not_added(self, tmp_path):
        env = {"name": "test"}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, (set(), None))

        assert cleaned == {"name": "test"}
        assert "dependencies" not in cleaned

    def test_null_dependencies_are_left_unchanged(self, tmp_path):
        env = {"dependencies": None}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, (set(), None))

        assert cleaned == {"dependencies": None}

    def test_non_list_dependencies_are_left_unchanged(self, tmp_path):
        env = {"dependencies": "not-a-list"}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, (set(), None))

        assert cleaned == {"dependencies": "not-a-list"}

    def test_empty_dependencies_remain_empty(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"])
        env = {"dependencies": []}
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        assert cleaned == {"dependencies": []}

    def test_cleaned_environment_can_be_written_to_disk(self, tmp_path):
        excludes = make_excludes(tmp_path, exact=["foo"], regex=["^bad-"])
        env = {
            "name": "test",
            "dependencies": [
                "foo",
                "bad-1",
                "good",
                {"pip": ["foo", "bad-2", "requests"]},
            ],
        }
        env_path = make_env(tmp_path, env)

        cleaned = clean_conda_env(env_path, excludes)

        out_path = tmp_path / "cleaned_environment.yaml"
        out_path.write_text(
            yaml.safe_dump(cleaned, sort_keys=False, default_flow_style=False),
            encoding="utf-8",
        )

        reloaded = yaml.safe_load(out_path.read_text(encoding="utf-8"))

        assert reloaded == cleaned
        assert reloaded["dependencies"] == ["good", {"pip": ["requests"]}]

    def test_non_mapping_environment_file_raises_value_error(self, tmp_path):
        env_path = tmp_path / "environment.yaml"
        env_path.write_text("- foo\n- bar\n", encoding="utf-8")

        with pytest.raises(ValueError):
            clean_conda_env(env_path, (set(), None))

