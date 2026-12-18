"""Window policy for unattended local Desk commands."""
import subprocess

# A pythonw parent has no console for a child to inherit. Even with redirected
# output, Windows otherwise creates a new visible terminal for az.cmd and git.
# Explicit interactive sign-in has its own CREATE_NEW_CONSOLE policy.
BACKGROUND_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
