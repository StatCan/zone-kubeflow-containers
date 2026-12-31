"""
Convert Microsoft environment definition files into Zone compatible environment definitions.

Microsoft provides conda environment definitions for all of it's runtimes. There are some platform specific packages
within these files that need to be removed in order to make them Zone compatible. This script reads in the Microsoft
source files and cleans out anything incompatible with the Zone.

Fabric runtimes are published at https://github.com/microsoft/synapse-spark-runtime/tree/main/Fabric.
"""
import argparse
import re
from pathlib import Path
from urllib.request import urlretrieve

import yaml


RUNTIME_URLS = {
    # Runtime 1.3 needs to be manually managed due to some artifactory quirks.
    # "1.3": "https://github.com/microsoft/synapse-spark-runtime/raw/refs/heads/main/Fabric/Runtime%201.3%20(Spark%203.5)/Fabric-Python311-CPU.yml",
    "2.0": "https://github.com/microsoft/synapse-spark-runtime/raw/refs/heads/main/Fabric/Runtime%202.0%20(Spark%204.1)/Fabric-Python313-CPU.yml",
}
EXCLUDES_FILE = Path("./excludes.yml")
CLEANED_ENV_DIR = Path("./envs")
_PACKAGE_NAME_PREFIX_RE = re.compile(f"^[A-Za-z0-9][A-Za-z0-9._-]*")
_BARE_PACKAGE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_NAME_NORMALIZE_RE = re.compile(r"[-_.]+")


def _extract_package_name(value):
    """
    Extract a package name from a conda or pip dependency string.

    Examples:
        azureml-synapse==0.0.1 -> azureml-synapse
    """
    if not isinstance(value, str):
        return None

    value = value.strip()
    if not value:
        return None

    # Remove inline comments.
    if " #" in value:
        value = value.split(" #", 1)[0].strip()

    # VCS URLs sometimes contain the package name in the egg fragment.
    if "#egg=" in value:
        egg_name = value.split("#egg=", 1)[1].split("&", 1)[0].strip()
        return egg_name or None

    # Direct URL references.
    if "://" in value:
        # package @ https://...
        if "@" in value:
            before_at = value.split("@", 1)[0].strip()

            # Avoid treating URL authority @ signs as PEP 508 direct refs.
            if "://" not in before_at:
                match = _PACKAGE_NAME_PREFIX_RE.match(before_at)
                if match:
                    return match.group(0)

        # Bare URL with no extractable package name.
        return None

    # Conda channel prefix:
    #  conda-forge::package=1.0
    if "::" in value:
        value = value.split("::", 1)[1].strip()

    match = _PACKAGE_NAME_PREFIX_RE.match(value)
    if not match:
        return None

    return match.group(0)

def _normalize_package_name(name):
    """
    Normalize a package name for comparison.

    This is close to PEP 503 normalization:
      - lowercase
      - treat -, _, and . as equivalent
    """
    if not name:
        return None

    return _NAME_NORMALIZE_RE.sub("-", name).casefold()


def parse_args():
    """Parse command line arguments"""

    parser = argparse.ArgumentParser(description="Zone environment from Fabric runtimes.")
    parser.add_argument("--local", "-l", action="store_true")
    parser.add_argument("--src", "-s", type=Path, default=Path("./ms_runtimes"))

    return parser.parse_args()


def download_runtime(url: str, dest: Path) -> None:
    """Download a runtime definition to a local directory."""
    print(f"Downloading {url}")
    urlretrieve(url, dest)


def load_excludes(excludes_path):
    """
    Load exact and regex exclude definitions from a YAML file.

    Expected YAML format:
        exact:
          - azureml-synapse
          - foo==1.0
        regex:
          - ^bad-
          - evil==2\..*

    Returns:
        A tuple:
            exact:
                set used for exact matching
            regex:
                compiled regex with OR logic, or None if no regex entries exist
    """
    excludes_path = Path(excludes_path)
    data = yaml.safe_load(excludes_path.read_text(encoding="utf-8")) or {}

    exact_items = data.get("exact") or []
    if not isinstance(exact_items, list):
        exact_items = [exact_items]

    exact = set()

    for item in exact_items:
        if item is None:
            continue

        text = str(item).strip()
        if not text:
            continue

        # Bare package names are treated as package-name matches.
        #
        # Example:
        #   azureml-synapse
        #
        # matches:
        #   azureml-synapse==0.0.1
        #   azureml-synapse=0.0.1
        #   conda-forge::azureml-synapse=0.0.1
        if _BARE_PACKAGE_NAME_RE.match(text):
            normalized = _normalize_package_name(text)
            if normalized:
                exact.add(normalized)

        # Non-bare entries are treated as full exact dependency strings.
        #
        # Example:
        #   foo==1.0
        #
        # matches:
        #   foo==1.0
        #
        # but not:
        #   foo==2.0
        else:
            exact.add(text.casefold())

    regex_items = data.get("regex") or []
    if not isinstance(regex_items, list):
        regex_items = [regex_items]

    patterns = [
        str(pattern)
        for pattern in regex_items
        if pattern is not None and str(pattern)
    ]

    if patterns:
        combined_pattern = "|".join(f"(?:{pattern})" for pattern in patterns)
        compiled_regex = re.compile(combined_pattern)
    else:
        compiled_regex = None

    return exact, compiled_regex


def clean_conda_env(env_path, excludes):
    """
    Load a conda environment YAML file and remove excluded dependencies.

    This checks:
      - top-level string dependencies
      - string items inside a "pip:" sublist

    If the pip sublist becomes empty after cleaning, the "pip:" entry is
    removed entirely.

    Args:
        env_path:
            Path to the conda environment YAML file.
        excludes:
            Tuple returned by load_excludes():
                (exact_set, compiled_regex_or_None)

    Returns:
        dict:
            The cleaned environment definition, ready to be written back
            to disk as YAML.
    """
    exact, compiled_regex = excludes

    env_path = Path(env_path)
    env = yaml.safe_load(env_path.read_text(encoding="utf-8")) or {}

    if not isinstance(env, dict):
        raise ValueError(
            f"Expected a YAML mapping in {env_path}, "
            f"got {type(env).__name__}"
        )

    def is_excluded(value):
        """
        Return True if the dependency value should be removed.

        Only string dependency entries are tested.
        """
        if not isinstance(value, str):
            return False

        value = value.strip()
        if not value:
            return False

        # Package-name based exact matching.
        name = _extract_package_name(value)
        if name is not None:
            normalized_name = _normalize_package_name(name)
            if normalized_name in exact:
                return True

        # Full dependency string exact matching.
        if " #" in value:
            value = value.split(" #", 1)[0].strip()

        if value.casefold() in exact:
            return True

        # Regex matching still applies to the full dependency string.
        return bool(compiled_regex and compiled_regex.search(value))

    def clean_items(items):
        """
        Clean a list of dependency items.

        Handles:
          - strings
          - dicts containing a "pip" list
        """
        if not isinstance(items, list):
            return items

        cleaned = []

        for item in items:
            # Normal conda dependency entry, e.g. "python=3.11"
            if isinstance(item, str):
                # MS maintains an internal patch of pyspark. We need to clean the version string.
                if item.startswith("pyspark=="):
                    version_parts = item.split(".")
                    item = f"{version_parts[0]}.{version_parts[1]}.{version_parts[2]}"

                if not is_excluded(item):
                    cleaned.append(item)

            # Pip entry, e.g.:
            #   - pip:
            #       - requests
            #       - numpy
            elif isinstance(item, dict):
                if "pip" in item:
                    item = dict(item)
                    pip_value = item.get("pip")

                    if isinstance(pip_value, list):
                        item["pip"] = clean_items(pip_value)

                        # If nothing remains in the pip list, drop the pip
                        # entry completely.
                        if not item["pip"]:
                            item.pop("pip")

                    # Handle a malformed/empty "pip:" key with no value.
                    elif pip_value is None:
                        item.pop("pip")

                # Keep the dict only if it still has meaningful content.
                if item:
                    cleaned.append(item)

            else:
                # Leave unknown dependency formats untouched.
                cleaned.append(item)

        return cleaned

    if isinstance(env.get("dependencies"), list):
        env["dependencies"] = clean_items(env["dependencies"])

    return env


def main():
    args = parse_args()
    LOCAL_CACHE = args.src

    # When not working on the local cache, download the latest files.
    if not args.local:
        LOCAL_CACHE.mkdir(exist_ok=True)
        for version, url in RUNTIME_URLS.items():
            dest_file = LOCAL_CACHE / f"runtime_{version}.yml"
            download_runtime(url, dest_file)

    excludes = load_excludes(EXCLUDES_FILE)

    # Iterate through each runtime, cleaning them up.
    for runtime_file in LOCAL_CACHE.glob("*.yml"):
        cleaned_env = clean_conda_env(runtime_file, excludes)

        if "channels" in cleaned_env.keys():
            del cleaned_env["channels"]

        cleaned_file = CLEANED_ENV_DIR / runtime_file.name
        print(f"Saving cleaned file to {cleaned_file}")
        with cleaned_file.open("w") as cf:
            yaml.dump(cleaned_env, cf)


if __name__ == "__main__":
    main()
