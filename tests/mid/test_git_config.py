"""
Tests for ZONE-699 Git credential configuration.

Verifies that the notebook image prepares the requested
Git credential helper in the first-boot home directory.
"""

import pytest


@pytest.mark.integration
def test_git_credential_helper(container):
    """Verify that the image configures credential.helper=store."""

    container.run()

    result = container.container.exec_run(
        [
            "sh",
            "-c",
            'git config --file "${HOME_TMP}/.gitconfig" --get-all credential.helper',
        ]
    )

    output = result.output.decode("utf-8").strip()

    assert result.exit_code == 0, (
        f"Failed to read Git credential configuration: {output}"
    )

    assert output == "store", (
        f"Expected credential.helper=store, got: {output}"
    )
