"""Private clone subprocess. The parent supplies a clean environment and resource limits."""

import sys
from git import Repo

if __name__ == "__main__":
    Repo.clone_from(
        sys.argv[1],
        sys.argv[2],
        bare=True,
        depth=1,
        single_branch=True,
        no_tags=True,
        quiet=True,
    ).close()
